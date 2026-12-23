"""Classificador com Gemini (Google AI Studio) + busca web.

Etapa de PESQUISA, conforme `BUSCA_WEB` no .env:
  - "ddgs" (padrão, gratuito): o Gemini lê o post e devolve um `PlanoPesquisa`
    (menções + consultas); o próprio programa busca no DuckDuckGo (`busca.py`)
    e junta as URLs escritas na legenda.
  - "google": Grounding with Google Search (`tools=[google_search]`). Só funciona
    com faturamento ativo no Google Cloud (no plano gratuito a cota é zero).

Etapa de CLASSIFICAÇÃO: `response_schema=Classificacao` (Pydantic), sem ferramentas,
recebendo o conteúdo + nota + resultados da pesquisa.

Uso:
    from app.classify.classifier import classificar
    resultado = classificar(ConteudoExtraido(url=..., texto=..., nota=...))
"""
from __future__ import annotations

import logging
import re
import time
import unicodedata
from urllib.parse import urlparse

import requests
from google import genai
from google.genai import errors, types

from app import config
from app.classify import busca, prompts
from app.db import normalizar_url
from app.classify.schemas import (
    Categoria,
    Classificacao,
    ConteudoExtraido,
    DadosEvento,
    PlanoPesquisa,
    ResultadoClassificacao,
)

log = logging.getLogger(__name__)

_client: genai.Client | None = None
_MAX_TENTATIVAS = 4
_REDIRECT_HOST = "vertexaisearch.cloud.google.com"


class ClassificacaoErro(Exception):
    """Falha definitiva ao classificar (o worker marca o item como `erro`)."""


class CotaEsgotada(ClassificacaoErro):
    """Limite do Gemini atingido mesmo após esperar: o worker para e o item volta para a fila."""


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        if not config.GEMINI_API_KEY:
            raise ClassificacaoErro("GEMINI_API_KEY não configurada no .env")
        _client = genai.Client(api_key=config.GEMINI_API_KEY)
    return _client


def _gerar(contents, cfg: types.GenerateContentConfig) -> types.GenerateContentResponse:
    """generate_content com nova tentativa para limite de cota (429) e erros 5xx."""
    for tentativa in range(1, _MAX_TENTATIVAS + 1):
        try:
            return _get_client().models.generate_content(
                model=config.GEMINI_MODEL, contents=contents, config=cfg
            )
        except errors.APIError as e:
            retentavel = e.code == 429 or (e.code or 0) >= 500
            if e.code == 429 and tentativa == _MAX_TENTATIVAS:
                raise CotaEsgotada(f"Limite do Gemini atingido: {e.message}") from e
            if not retentavel or tentativa == _MAX_TENTATIVAS:
                raise ClassificacaoErro(f"Gemini {e.code} {e.status}: {e.message}") from e
            espera = 15 * tentativa
            log.warning("Gemini %s, nova tentativa em %ss (%s/%s)", e.code, espera, tentativa, _MAX_TENTATIVAS)
            time.sleep(espera)
    raise AssertionError("inalcançável")


# ---------------------------------------------------------------- pesquisa

def _resolver_redirect(url: str) -> str:
    """O grounding devolve links de redirecionamento do Google; seguimos para a URL real."""
    if _REDIRECT_HOST not in url:
        return url
    try:
        r = requests.head(url, allow_redirects=False, timeout=10)
        return r.headers.get("Location", url)
    except requests.RequestException:
        return url


def _fontes_do_grounding(resp: types.GenerateContentResponse) -> list[dict]:
    fontes, vistos = [], set()
    for cand in resp.candidates or []:
        meta = cand.grounding_metadata
        for chunk in (meta.grounding_chunks or []) if meta else []:
            if not chunk.web or not chunk.web.uri:
                continue
            url = _resolver_redirect(chunk.web.uri)
            if url not in vistos:
                vistos.add(url)
                fontes.append({"titulo": chunk.web.title or chunk.web.domain or "", "url": url})
    return fontes


def _parse(resp: types.GenerateContentResponse, modelo: type):
    if isinstance(resp.parsed, modelo):
        return resp.parsed
    try:
        return modelo.model_validate_json(resp.text or "")
    except ValueError as e:
        raise ClassificacaoErro(f"Resposta fora do schema {modelo.__name__}: {(resp.text or '')[:300]}") from e


def _pesquisar_google(conteudo: ConteudoExtraido) -> tuple[str, list[dict]]:
    cfg = types.GenerateContentConfig(
        system_instruction=prompts.PESQUISA_SYSTEM,
        tools=[types.Tool(google_search=types.GoogleSearch())],
        temperature=0.2,
    )
    resp = _gerar(prompts.prompt_pesquisa(conteudo), cfg)
    return resp.text or "", _fontes_do_grounding(resp)


def _pesquisar_ddgs(conteudo: ConteudoExtraido) -> tuple[str, list[dict]]:
    cfg = types.GenerateContentConfig(
        system_instruction=prompts.PLANO_SYSTEM,
        response_mime_type="application/json",
        response_schema=PlanoPesquisa,
        temperature=0.2,
    )
    plano: PlanoPesquisa = _parse(_gerar(prompts.prompt_plano(conteudo), cfg), PlanoPesquisa)
    resultados = busca.buscar(plano.consultas[:3])

    fontes = [{"titulo": "(link escrito na legenda)", "url": u} for u in busca.urls_no_texto(conteudo.texto)]
    fontes += [{"titulo": r["titulo"], "url": r["url"]} for r in resultados]
    texto = (
        f"Menções identificadas: {', '.join(plano.mencoes) or '(nenhuma)'}\n"
        f"Consultas feitas: {', '.join(plano.consultas[:3]) or '(nenhuma)'}\n"
        f"Resultados:\n{busca.formatar(resultados)}"
    )
    return texto, fontes


def pesquisar(conteudo: ConteudoExtraido) -> tuple[str, list[dict]]:
    if config.BUSCA_WEB == "google":
        return _pesquisar_google(conteudo)
    return _pesquisar_ddgs(conteudo)


# ---------------------------------------------------------------- classificação

def _sem_acento(s: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(ch) != "Mn")


def _categoria_pela_nota(nota: str | None) -> Categoria | None:
    """Categoria cujas `palavras_na_nota` (taxonomia.yaml) aparecem na nota, se houver."""
    n = _sem_acento(nota or "")
    for nome, cat in config.taxonomia().items():
        for expressao in cat.get("palavras_na_nota") or []:
            if re.search(r"\b" + re.escape(_sem_acento(str(expressao))), n):
                return Categoria(nome)
    return None


def _eh_video(c: ConteudoExtraido) -> bool:
    host = urlparse(c.url).netloc.lower()
    return c.plataforma in {"youtube", "tiktok"} or any(
        h in host for h in ("youtube.com", "youtu.be", "tiktok.com", "vimeo.com")
    ) or "/reel" in c.url


def _normalizar(cl: Classificacao, c: ConteudoExtraido) -> Classificacao:
    """Aplica as regras que não podem depender do modelo."""
    cl.categoria = _categoria_pela_nota(c.nota) or cl.categoria
    cat = config.taxonomia()[cl.categoria.value]
    campos = config.campos_da(cl.categoria.value)
    permitidas = {_sem_acento(t): t for t in cat["tags"]}
    tags: list[str] = []
    for t in cl.tags:
        canon = permitidas.get(_sem_acento(t.strip()))
        if canon and canon not in tags:
            tags.append(canon)
    if not tags and cat.get("tag_se_vazio"):
        reserva = cat["tag_se_vazio"].get("video" if _eh_video(c) else "outros")
        tags = [reserva] if reserva in cat["tags"] else []
    if cat.get("max_tags"):
        tags = tags[: cat["max_tags"]]
    cl.tags = tags

    if "descricao_en" not in campos:
        cl.descricao_en = None
    if "titulo_resumo" not in campos:
        cl.titulo_resumo = None
    if not campos & config.CAMPOS_EVENTO:
        cl.evento = None
    if not cl.data_publicacao:
        cl.data_publicacao = c.data_publicacao
    return cl


_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PeneiraLinks/1.0"}


def _url_abre(url: str) -> bool:
    """True se a URL existe. 401/403/405/429 contam como 'existe' (sites que bloqueiam robôs)."""
    try:
        r = requests.get(url, headers=_HEADERS, timeout=10, allow_redirects=True, stream=True)
        r.close()
        return r.status_code < 400 or r.status_code in (401, 403, 405, 429)
    except requests.RequestException:
        return False


def _verificar_urls(cl: Classificacao, fontes: list[dict], url_post: str) -> list[str]:
    """URLs que não vieram da pesquisa (ou seja, da memória do modelo) só ficam se abrirem.
    O próprio post nunca é fonte nem link relacionado."""
    conhecidas = {f["url"].rstrip("/") for f in fontes}
    post = normalizar_url(url_post)
    avisos: list[str] = []

    def ok(u: str | None) -> bool:
        if not u or normalizar_url(u) == post:
            return False
        if u.rstrip("/") in conhecidas:
            return True
        if _url_abre(u):
            avisos.append(f"Link não veio da busca, mas abre (confira): {u}")
            return True
        avisos.append(f"Link removido (não abre): {u}")
        return False

    if not ok(cl.fonte_original):
        cl.fonte_original = None
    cl.links_relacionados = [u for u in cl.links_relacionados if ok(u)][:3]
    if cl.evento and not ok(cl.evento.link_inscricao):
        cl.evento.link_inscricao = None
    return avisos


def _completar_evento(cl: Classificacao) -> list[str]:
    """Eventos sem data/prazo: lê a página oficial e pede só os campos do evento (1 chamada extra)."""
    ev = cl.evento or DadosEvento(nome_evento=None, data_evento=None, deadline=None,
                                  local_formato=None, link_inscricao=None)
    cl.evento = ev
    datas = config.campos_da(cl.categoria.value) & {"data_evento", "deadline"}

    def faltando() -> bool:
        return any(not getattr(ev, d) for d in datas)

    pagina_url = ev.link_inscricao or cl.fonte_original
    if not faltando() or not pagina_url:
        return []

    from app.extract.web import texto_da_pagina  # import local: evita ciclo extract <-> classify

    pagina = texto_da_pagina(pagina_url)
    if not pagina:
        return [f"Não consegui ler a página do evento para completar datas: {pagina_url}"]
    cfg = types.GenerateContentConfig(
        system_instruction=prompts.EVENTO_SYSTEM,
        response_mime_type="application/json",
        response_schema=DadosEvento,
        temperature=0.1,
    )
    novo: DadosEvento = _parse(_gerar(prompts.prompt_evento(pagina, pagina_url, ev.model_dump()), cfg), DadosEvento)
    for campo, valor in novo.model_dump().items():
        if valor and not getattr(ev, campo):
            setattr(ev, campo, valor)
    if faltando():
        return ["Datas do evento incompletas mesmo após ler a página oficial. Confira no edital."]
    return []


def _montar_campos(cl: Classificacao, c: ConteudoExtraido) -> dict[str, str]:
    """Campo interno -> texto da célula (os nomes batem com `campo` em taxonomia.yaml)."""
    links = list(cl.links_relacionados)
    ev = cl.evento
    if ev and ev.link_inscricao:
        links.insert(0, ev.link_inscricao)
    links = [u for i, u in enumerate(links) if u and u not in links[:i] and u not in (c.url, cl.fonte_original)]

    # campos personalizados da taxonomia; os desconhecidos que o modelo inventar são ignorados
    livres = config.campos_da(cl.categoria.value) - config.CAMPOS_PADRAO
    personalizados = {p.campo: p.valor.strip() for p in cl.personalizados if p.campo in livres}

    url_limpa = normalizar_url(c.url)  # sem rastreadores (?igsh=, ?utm_...)
    return {
        **personalizados,
        "url_post": url_limpa,
        "link_principal": cl.fonte_original or url_limpa,
        "descricao_pt": cl.descricao_pt
        + (f"\nLocal/formato: {ev.local_formato}" if ev and ev.local_formato else ""),
        "descricao_en": cl.descricao_en or "",
        "titulo_resumo": cl.titulo_resumo or "",
        "tags": ", ".join(cl.tags),
        "fonte_original": cl.fonte_original or "",
        "links_relacionados": "\n".join(links),
        "data_publicacao": cl.data_publicacao or "",
        "nome_evento": (ev.nome_evento if ev else "") or "",
        "data_evento": (ev.data_evento if ev else "") or "",
        "deadline": (ev.deadline if ev else "") or "",
    }


_MAX_IMAGEM = 5_000_000


def _baixar_imagem(url: str | None) -> types.Part | None:
    """Miniatura do post como parte de imagem para o Gemini. None se não der."""
    if not url:
        return None
    try:
        r = requests.get(url, headers=_HEADERS, timeout=20, stream=True)
        tipo = r.headers.get("Content-Type", "").split(";")[0].strip()
        dados = r.raw.read(_MAX_IMAGEM + 1, decode_content=True)
        r.close()
    except requests.RequestException as e:
        log.info("Não baixei a miniatura %s: %s", url, e)
        return None
    if r.status_code >= 400 or not tipo.startswith("image/") or len(dados) > _MAX_IMAGEM:
        return None
    return types.Part.from_bytes(data=dados, mime_type=tipo)


def classificar(conteudo: ConteudoExtraido) -> ResultadoClassificacao:
    pesquisa, fontes = pesquisar(conteudo)

    cfg = types.GenerateContentConfig(
        system_instruction=prompts.CLASSIFICACAO_SYSTEM,
        response_mime_type="application/json",
        response_schema=Classificacao,
        temperature=0.2,
    )
    imagem = _baixar_imagem(conteudo.imagem_url)
    texto = prompts.prompt_classificacao(conteudo, pesquisa, fontes, com_imagem=imagem is not None)
    resp = _gerar([texto, imagem] if imagem else texto, cfg)

    cl = _normalizar(_parse(resp, Classificacao), conteudo)
    avisos = _verificar_urls(cl, fontes, conteudo.url)
    if len(re.sub(r"#\w+", "", conteudo.texto or "").strip()) < 40:
        avisos.append("O post tem pouco ou nenhum texto; o resumo se baseia na nota e na busca. Confira.")
    if conteudo.imagem_url and imagem is None:
        avisos.append("Não consegui baixar a miniatura; a descrição não considera o visual.")
    if config.campos_da(cl.categoria.value) & config.CAMPOS_EVENTO:
        avisos += _completar_evento(cl)
    houve_consulta = "Consultas feitas: (nenhuma)" not in pesquisa
    if config.BUSCA_WEB == "ddgs" and houve_consulta and "(a busca não retornou resultados)" in pesquisa:
        avisos.append("A busca web não retornou resultados (DuckDuckGo pode ter limitado). Confira a fonte.")
    return ResultadoClassificacao(
        classificacao=cl,
        pesquisa=pesquisa,
        fontes_pesquisa=fontes,
        campos=_montar_campos(cl, conteudo),
        avisos=avisos,
    )
