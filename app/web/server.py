"""Etapa 3: interface local de triagem (http://127.0.0.1:8765).

API JSON usada por static/app.js. Só atende em 127.0.0.1, e só aceita requisições
cujo Host seja localhost/127.0.0.1 (protege contra sites que tentem usar o navegador
para mexer na fila).
"""
from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import config, db, miniaturas
from app.export.sheets import ExportacaoErro, exportar, ler_acervo

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Peneira Links", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_HOSTS_OK = {"127.0.0.1", "localhost"}


@app.middleware("http")
async def _so_localhost(request: Request, call_next):
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    if host not in _HOSTS_OK:
        return JSONResponse({"detail": "acesso permitido só via localhost"}, status_code=403)
    return await call_next(request)


def _conn():
    conn = db.conectar()
    try:
        yield conn
    finally:
        conn.close()


# ------------------------------------------------------------------ modelos

class Edicao(BaseModel):
    categoria: str
    campos: dict[str, str]
    nota: str | None = None


class Reprocesso(BaseModel):
    nota: str | None = None


class Adicao(BaseModel):
    texto: str
    nota: str | None = None


_MAX_LINHAS = 1000


class Vazio(BaseModel):
    """Corpo JSON obrigatório nas ações: um formulário de outro site não consegue enviá-lo."""
    confirmar: bool = True


# ------------------------------------------------------------------ helpers

def _validar(ed: Edicao) -> dict[str, str]:
    cats = config.taxonomia()
    if ed.categoria not in cats:
        raise HTTPException(400, f"categoria inválida: {ed.categoria}")
    cat = cats[ed.categoria]
    permitidas = list(cat["tags"])
    tags = [t.strip() for t in ed.campos.get("tags", "").split(",") if t.strip()]
    tags = [t for t in permitidas if t in tags]  # mantém a ordem da taxonomia
    if cat.get("max_tags"):
        tags = tags[: cat["max_tags"]]
    campos = {k: (v or "").strip() for k, v in ed.campos.items()}
    campos["tags"] = ", ".join(tags)
    return campos


def _item_json(r) -> dict:
    resultado = json.loads(r["resultado_json"]) if r["resultado_json"] else {}
    extraido = json.loads(r["extraido_json"]) if r["extraido_json"] else {}
    return {
        "id": r["id"],
        "status": r["status"],
        "url": r["url"],
        "nota": r["nota"] or "",
        "recebido_em": r["recebido_em"],
        "exportado_em": r["exportado_em"],
        "erro": r["erro"],
        "categoria": r["categoria"],
        "campos": json.loads(r["campos_json"]) if r["campos_json"] else {},
        "avisos": resultado.get("avisos", []),
        "motivo": (resultado.get("classificacao") or {}).get("motivo_categoria"),
        "pesquisa": resultado.get("pesquisa", ""),
        "extraido": {k: extraido.get(k) for k in ("plataforma", "autor", "titulo", "texto",
                                                   "data_publicacao", "imagem_url")},
        "miniatura": f"/api/miniatura/{r['id']}" if miniaturas.caminho(r["id"]) else extraido.get("imagem_url"),
    }


def _obter_ou_404(conn, item_id: int):
    r = db.obter(conn, item_id)
    if not r:
        raise HTTPException(404, "item não encontrado")
    return r


# ------------------------------------------------------------------ rotas

@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/acervo")
def pagina_acervo():
    return FileResponse(STATIC / "acervo.html")


@app.get("/api/miniatura/{item_id}")
def api_miniatura(item_id: int, conn=Depends(_conn)):
    p = miniaturas.caminho(item_id)
    if p is None:  # ainda não guardada: tenta agora (o link original pode ter expirado)
        r = _obter_ou_404(conn, item_id)
        url = json.loads(r["extraido_json"]).get("imagem_url") if r["extraido_json"] else None
        p = miniaturas.salvar(item_id, url)
    if p is None:
        raise HTTPException(404, "sem miniatura")
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


def _indice_por_link(conn) -> dict[str, int]:
    """Link normalizado -> id do item, para achar a miniatura de cada linha da planilha."""
    indice: dict[str, int] = {}
    for r in conn.execute("SELECT id, url, campos_json FROM items WHERE campos_json IS NOT NULL ORDER BY id"):
        campos = json.loads(r["campos_json"])
        for u in (r["url"], campos.get("url_post"), campos.get("link_principal")):
            if u:
                indice[db.normalizar_url(u)] = r["id"]
    return indice


@app.get("/api/acervo")
def api_acervo(conn=Depends(_conn)):
    """Conteúdo ATUAL da planilha (fonte da verdade). O banco local só empresta as miniaturas."""
    try:
        acervo = ler_acervo()
    except ExportacaoErro as e:
        raise HTTPException(502, str(e)) from None
    indice = _indice_por_link(conn)
    base = f"https://docs.google.com/spreadsheets/d/{config.GOOGLE_SHEET_ID}/edit"
    for cat in acervo.values():
        for linha in cat["linhas"]:
            c = linha["campos"]
            item_id = next((indice[n] for u in (c.get("url_post"), c.get("link_principal"))
                            if u and (n := db.normalizar_url(u)) in indice), None)
            tem_img = item_id is not None and miniaturas.caminho(item_id) is not None
            linha["miniatura"] = f"/api/miniatura/{item_id}" if tem_img else None
            linha["planilha_url"] = f"{base}#gid={cat['gid']}&range=A{linha['linha']}"
    return {"categorias": acervo, "lido_em": db.agora()}


@app.get("/api/config")
def api_config():
    return {
        nome: {"aba": c["aba"], "nome": c.get("nome") or c["aba"], "cor": c.get("cor"),
               "colunas": c["colunas"], "tags": c["tags"], "max_tags": c.get("max_tags")}
        for nome, c in config.taxonomia().items()
    }


@app.get("/api/contagem")
def api_contagem(conn=Depends(_conn)):
    return db.contar_por_status(conn)


@app.get("/api/itens")
def api_itens(status: str = "para_avaliacao", limite: int = 200, conn=Depends(_conn)):
    if status not in db.STATUS:
        raise HTTPException(400, "status inválido")
    rows = conn.execute(
        "SELECT * FROM items WHERE status = ? ORDER BY recebido_em DESC, id DESC LIMIT ?", (status, limite)
    ).fetchall()
    return [_item_json(r) for r in rows]


@app.put("/api/itens/{item_id}")
def api_salvar(item_id: int, ed: Edicao, conn=Depends(_conn)):
    r = _obter_ou_404(conn, item_id)
    if r["status"] != "para_avaliacao":
        raise HTTPException(409, "só itens em avaliação podem ser editados")
    db.salvar_edicao(conn, item_id, ed.categoria, json.dumps(_validar(ed), ensure_ascii=False), ed.nota)
    return {"ok": True}


@app.post("/api/itens/{item_id}/aprovar")
def api_aprovar(item_id: int, ed: Edicao, conn=Depends(_conn)):
    r = _obter_ou_404(conn, item_id)
    if r["status"] != "para_avaliacao":
        raise HTTPException(409, f"o item está '{r['status']}', não 'para avaliação'")
    campos = _validar(ed)
    db.salvar_edicao(conn, item_id, ed.categoria, json.dumps(campos, ensure_ascii=False), ed.nota)
    try:
        res = exportar(ed.categoria, campos)
    except ExportacaoErro as e:
        raise HTTPException(502, str(e)) from None
    db.mudar_status(conn, item_id, "aprovado", exportado=True)
    return {"ok": True, "aba": res["aba"], "linha": res["linha"], "ja_existia": res["ja_existia"]}


@app.post("/api/itens/{item_id}/descartar")
def api_descartar(item_id: int, _: Vazio, conn=Depends(_conn)):
    _obter_ou_404(conn, item_id)
    db.mudar_status(conn, item_id, "descartado")
    return {"ok": True}


@app.post("/api/itens/{item_id}/restaurar")
def api_restaurar(item_id: int, _: Vazio, conn=Depends(_conn)):
    """Descartado -> volta para avaliação (não desfaz envio para a planilha)."""
    r = _obter_ou_404(conn, item_id)
    if r["status"] != "descartado":
        raise HTTPException(409, "só itens descartados podem ser restaurados")
    db.mudar_status(conn, item_id, "para_avaliacao" if r["campos_json"] else "novo")
    return {"ok": True}


@app.post("/api/itens/{item_id}/reprocessar")
def api_reprocessar(item_id: int, body: Reprocesso, conn=Depends(_conn)):
    """Volta para a fila para extrair e classificar de novo (com a nota editada)."""
    r = _obter_ou_404(conn, item_id)
    if r["status"] == "aprovado":
        raise HTTPException(409, "item já enviado para a planilha")
    conn.execute("UPDATE items SET nota = ? WHERE id = ?", ((body.nota or "").strip() or None, item_id))
    # recebido_em antigo => o worker pega na próxima rodada, sem esperar a janela de nota
    db.mudar_status(conn, item_id, "novo")
    return {"ok": True}


@app.post("/api/adicionar")
def api_adicionar(body: Adicao, conn=Depends(_conn)):
    """Links colados na interface (planilhas antigas, cadernos…). Cada linha pode ter
    vários links; o texto da linha que não é link vira a nota deles."""
    from app.capture.telegram_poller import extrair_links, resolver_link_curto

    linhas = [l for l in body.texto.splitlines() if l.strip()]
    if len(linhas) > _MAX_LINHAS:
        raise HTTPException(400, f"Cole no máximo {_MAX_LINHAS} linhas por vez.")
    nota_geral = (body.nota or "").strip() or None
    adicionados, repetidos, sem_link = [], [], 0
    for linha in linhas:
        urls, resto = extrair_links({"text": linha.replace("\t", " ")})
        if not urls:
            sem_link += 1
            continue
        nota = re.sub(r"\s*[|•;]+\s*", " ", resto)                    # separadores de planilha/lista
        anterior = None
        while anterior != nota:  # "- e nota", "e - nota"…: tira conectores do começo até estabilizar
            anterior = nota
            nota = re.sub(r"^(?:e|and|[-–—,])(?:\s+|$)", "", nota.strip(), flags=re.I)
        nota = nota.strip(" -–—,") or nota_geral
        for url in urls:
            item_id, criado, status = db.inserir_item(conn, resolver_link_curto(url), nota, None, None, db.agora())
            (adicionados if criado else repetidos).append({"id": item_id, "status": status})
    conn.commit()
    return {"adicionados": adicionados, "repetidos": repetidos, "linhas_sem_link": sem_link}


# ------------------------------------------------------------------ atualizar (captura + worker)

_estado = {"rodando": False, "etapa": "", "resultado": None, "erro": None}
_trava = threading.Lock()


def _rodar_atualizacao():
    from app import worker
    from app.capture.telegram_poller import capturar_uma_vez

    conn = db.conectar()
    try:
        _estado["etapa"] = "Capturando links do Telegram…"
        capturados = capturar_uma_vez(conn)
        total = db.contar_por_status(conn).get("novo", 0)
        _estado["etapa"] = f"Lendo e classificando {total} link(s) (pode levar alguns minutos)…"
        ok, falhas = worker.processar_pendentes(conn)
        _estado["resultado"] = {"capturados": capturados, "classificados": ok, "erros": falhas,
                                "cota_esgotada": worker.ultima_rodada_cota_esgotada,
                                "na_fila": db.contar_por_status(conn).get("novo", 0)}
    except Exception as e:  # noqa: BLE001
        log.exception("Falha na atualização")
        _estado["erro"] = str(e)
    finally:
        conn.close()
        _estado["rodando"] = False
        _estado["etapa"] = ""


@app.post("/api/atualizar")
def api_atualizar(_: Vazio):
    with _trava:
        if _estado["rodando"]:
            return _estado
        _estado.update(rodando=True, etapa="Iniciando…", resultado=None, erro=None)
    threading.Thread(target=_rodar_atualizacao, daemon=True).start()
    return _estado


@app.get("/api/atualizar")
def api_atualizar_status():
    return _estado
