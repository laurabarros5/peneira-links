"""Sites e artigos: trafilatura (texto principal) + BeautifulSoup (title, meta e og:tags).

Páginas montadas por JavaScript costumam vir quase vazias para o trafilatura;
nesse caso a meta description / og:description segura as pontas.
"""
from __future__ import annotations

import json
import logging
import re
from urllib.parse import urljoin

import requests
import trafilatura
from bs4 import BeautifulSoup

from app.classify.schemas import ConteudoExtraido
from app.extract.social import ExtracaoErro

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PeneiraLinks/1.0",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}
LIMITE_TEXTO = 8000   # caracteres enviados ao classificador
_MAX_BYTES = 5_000_000


def baixar_html(url: str) -> tuple[str, str]:
    """Retorna (html, url_final). Levanta ExtracaoErro se não for uma página HTML acessível."""
    try:
        try:
            r = requests.get(url, headers=_HEADERS, timeout=20, allow_redirects=True, stream=True)
        except (requests.ConnectionError, requests.Timeout):  # falhas de rede costumam ser passageiras
            r = requests.get(url, headers=_HEADERS, timeout=30, allow_redirects=True, stream=True)
        tipo = r.headers.get("Content-Type", "")
        if r.status_code >= 400:
            raise ExtracaoErro(f"HTTP {r.status_code} ao abrir a página")
        if "html" not in tipo and "xml" not in tipo:
            raise ExtracaoErro(f"não é uma página HTML ({tipo.split(';')[0] or 'tipo desconhecido'})")
        conteudo = r.raw.read(_MAX_BYTES, decode_content=True)
        r.close()
    except requests.RequestException as e:
        raise ExtracaoErro(f"não consegui abrir a página: {type(e).__name__}") from None
    return conteudo.decode(r.encoding or r.apparent_encoding or "utf-8", errors="replace"), r.url


def _metas(html: str) -> dict:
    s = BeautifulSoup(html, "lxml")
    m = {}
    for tag in s.find_all("meta"):
        chave = (tag.get("property") or tag.get("name") or "").lower()
        if chave in ("og:title", "og:description", "description", "og:site_name", "author", "og:image",
                     "article:published_time", "twitter:title", "twitter:description") and tag.get("content"):
            m.setdefault(chave, tag["content"].strip())
    if s.title and s.title.string:
        m["title"] = s.title.string.strip()
    return m


def extrair_web(url: str, nota: str | None = None) -> ConteudoExtraido:
    html, url_final = baixar_html(url)
    meta = _metas(html)
    try:
        dados = json.loads(trafilatura.extract(html, url=url_final, output_format="json", with_metadata=True,
                                               include_comments=False) or "{}")
    except Exception as e:  # noqa: BLE001 - o trafilatura falha em HTML muito quebrado
        log.debug("trafilatura falhou em %s: %s", url, e)
        dados = {}

    descricao = meta.get("og:description") or meta.get("description") or meta.get("twitter:description") or ""
    corpo = (dados.get("text") or "").strip()
    if len(corpo) < 200:  # página por JavaScript ("loading...") ou só um título
        corpo = ""
    texto = "\n\n".join(p for p in [descricao, corpo] if p)

    data = dados.get("date") or meta.get("article:published_time") or ""
    m = re.match(r"\d{4}-\d{2}-\d{2}", data)

    return ConteudoExtraido(
        url=url,
        plataforma="web",
        titulo=dados.get("title") or meta.get("og:title") or meta.get("twitter:title") or meta.get("title"),
        texto=texto[:LIMITE_TEXTO] or None,
        autor=dados.get("author") or meta.get("author") or dados.get("sitename") or meta.get("og:site_name"),
        data_publicacao=m.group(0) if m else None,
        nota=nota,
        imagem_url=urljoin(url_final, meta["og:image"]) if meta.get("og:image") else None,
    )


def texto_da_pagina(url: str, limite: int = LIMITE_TEXTO) -> str | None:
    """Texto principal de uma página (usado para ler datas de editais). None se falhar."""
    try:
        html, url_final = baixar_html(url)
    except ExtracaoErro as e:
        log.info("Não li %s: %s", url, e)
        return None
    texto = trafilatura.extract(html, url=url_final, include_comments=False, include_tables=True, favor_recall=True)
    if not texto or len(texto) < 200:
        texto = BeautifulSoup(html, "lxml").get_text(" ", strip=True)
    return texto[:limite] if texto else None
