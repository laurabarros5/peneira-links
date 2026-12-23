"""Fila de itens em SQLite (data/links.db).

Estados: novo -> processando -> para_avaliacao -> aprovado | descartado
                         \\-> erro (reprocessável)

`url_norm` (URL normalizada) tem índice único: é o que impede duplicatas.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app import config

STATUS = ("novo", "processando", "para_avaliacao", "aprovado", "descartado", "erro")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    url             TEXT NOT NULL,              -- como recebida (link curto já resolvido)
    url_norm        TEXT NOT NULL UNIQUE,       -- chave de deduplicação
    nota            TEXT,
    status          TEXT NOT NULL DEFAULT 'novo',
    chat_id         INTEGER,
    message_id      INTEGER,
    recebido_em     TEXT NOT NULL,              -- data da mensagem no Telegram (UTC, ISO)
    nota_em         TEXT,
    atualizado_em   TEXT NOT NULL,
    tentativas      INTEGER NOT NULL DEFAULT 0,
    erro            TEXT,
    -- preenchidos pelas Etapas 2 e 3:
    plataforma      TEXT,
    extraido_json   TEXT,
    resultado_json  TEXT,
    categoria       TEXT,
    campos_json     TEXT,
    exportado_em    TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_status ON items(status);
CREATE TABLE IF NOT EXISTS meta (chave TEXT PRIMARY KEY, valor TEXT);
"""


# ------------------------------------------------------------------ tempo

def agora() -> str:
    return iso(datetime.now(timezone.utc))


def iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def de_unix(ts: int) -> str:
    return iso(datetime.fromtimestamp(ts, timezone.utc))


# ------------------------------------------------------------------ conexão

def conectar(caminho=None) -> sqlite3.Connection:
    caminho = caminho or config.DB_PATH
    conn = sqlite3.connect(caminho, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # captura, worker e interface ao mesmo tempo
    conn.executescript(_SCHEMA)
    return conn


def get_meta(conn, chave: str, padrao: str | None = None) -> str | None:
    row = conn.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
    return row["valor"] if row else padrao


def set_meta(conn, chave: str, valor: str) -> None:
    conn.execute(
        "INSERT INTO meta (chave, valor) VALUES (?, ?) ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
        (chave, valor),
    )


# ------------------------------------------------------------------ normalização de URL

_TRACKING = {
    "fbclid", "gclid", "dclid", "msclkid", "igsh", "igshid", "mc_cid", "mc_eid",
    "_hsenc", "_hsmi", "mkt_tok", "ref_src", "ref_url", "si", "share_id", "utm_id",
}
_SOCIAL_SEM_QUERY = ("instagram.com", "tiktok.com", "threads.net", "threads.com")
_IG_POST = re.compile(r"/(p|reel|reels|tv)/([A-Za-z0-9_-]+)")


def _host_base(host: str) -> str:
    host = host.lower().split(":")[0]
    for pre in ("www.", "m.", "mobile."):
        if host.startswith(pre):
            host = host[len(pre):]
    return host


def normalizar_url(url: str) -> str:
    """Forma canônica para deduplicar: sem rastreadores, sem www/m., sem barra final, sem #fragmento."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    p = urlsplit(url)
    host = _host_base(p.netloc)
    path = re.sub(r"/{2,}", "/", p.path)
    query = parse_qsl(p.query, keep_blank_values=False)

    if host == "youtu.be":
        vid = path.strip("/").split("/")[0]
        host, path, query = "youtube.com", "/watch", [("v", vid)]
    elif host in ("youtube.com", "music.youtube.com"):
        m = re.match(r"/(shorts|live|embed)/([A-Za-z0-9_-]+)", path)
        if m:
            path, query = "/watch", [("v", m.group(2))]
        elif path == "/watch":
            query = [(k, v) for k, v in query if k == "v"]
        else:
            query = [(k, v) for k, v in query if k in ("list",)]
    elif any(host == d or host.endswith("." + d) for d in _SOCIAL_SEM_QUERY):
        query = []
        if host.endswith("instagram.com"):
            m = _IG_POST.search(path)
            if m:  # /usuario/reel/ID/ e /reels/ID -> /reel/ID
                tipo = "reel" if m.group(1) == "reels" else m.group(1)
                path = f"/{tipo}/{m.group(2)}"
    else:
        query = [(k, v) for k, v in query if not k.lower().startswith("utm_") and k.lower() not in _TRACKING]

    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit(("https", host, path or "/", urlencode(sorted(query)), ""))


# ------------------------------------------------------------------ itens

def inserir_item(conn, url: str, nota: str | None, chat_id: int | None, message_id: int | None,
                 recebido_em: str) -> tuple[int, bool, str]:
    """Insere se a URL for nova. Retorna (id, criado, status_atual).
    chat_id None = adicionado à mão pela interface."""
    norm = normalizar_url(url)
    row = conn.execute("SELECT id, status FROM items WHERE url_norm = ?", (norm,)).fetchone()
    if row:  # checar antes evita "gastar" um id com INSERT OR IGNORE
        return row["id"], False, row["status"]
    cur = conn.execute(
        """INSERT INTO items (url, url_norm, nota, nota_em, chat_id, message_id, recebido_em, atualizado_em)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (url, norm, nota or None, recebido_em if nota else None, chat_id, message_id, recebido_em, agora()),
    )
    return cur.lastrowid, True, "novo"


def anexar_nota_ao_item(conn, item_id: int, texto: str, quando: str) -> bool:
    """Acrescenta a nota. Se o item já tinha sido classificado (ou deu erro), volta para `novo`
    para ser reclassificado com a nota. Retorna True se ele voltou para a fila."""
    row = conn.execute("SELECT nota, status FROM items WHERE id = ?", (item_id,)).fetchone()
    nota = f"{row['nota']}\n{texto}" if row["nota"] else texto
    status = "novo" if row["status"] in ("para_avaliacao", "erro") else row["status"]
    conn.execute(
        "UPDATE items SET nota = ?, nota_em = ?, status = ?, atualizado_em = ? WHERE id = ?",
        (nota, quando, status, agora(), item_id),
    )
    return status != row["status"]


def item_recente_para_nota(conn, chat_id: int, quando: str, janela_s: int) -> int | None:
    """Último link do chat recebido até `janela_s` segundos antes de `quando`."""
    limite = iso(datetime.strptime(quando, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                 - timedelta(seconds=janela_s))
    row = conn.execute(
        """SELECT id FROM items WHERE chat_id = ? AND recebido_em BETWEEN ? AND ?
           ORDER BY recebido_em DESC, id DESC LIMIT 1""",
        (chat_id, limite, quando),
    ).fetchone()
    return row["id"] if row else None


def reabrir_travados(conn) -> int:
    """Itens que ficaram em `processando` (worker interrompido) voltam para `novo`."""
    n = conn.execute("UPDATE items SET status = 'novo', atualizado_em = ? WHERE status = 'processando'",
                     (agora(),)).rowcount
    conn.commit()
    return n


def reabrir_erros(conn) -> int:
    n = conn.execute("UPDATE items SET status = 'novo', atualizado_em = ? WHERE status = 'erro'", (agora(),)).rowcount
    conn.commit()
    return n


def pegar_proximo(conn, janela_s: int) -> sqlite3.Row | None:
    """Reserva o item `novo` mais antigo cuja janela de nota já fechou.
    Itens adicionados à mão (chat_id NULL) não esperam: não há nota do Telegram a caminho."""
    limite = iso(datetime.now(timezone.utc) - timedelta(seconds=janela_s))
    row = conn.execute(
        """SELECT * FROM items WHERE status = 'novo' AND (recebido_em <= ? OR chat_id IS NULL)
           ORDER BY recebido_em, id LIMIT 1""",
        (limite,),
    ).fetchone()
    if not row:
        return None
    ok = conn.execute(
        "UPDATE items SET status = 'processando', atualizado_em = ? WHERE id = ? AND status = 'novo'",
        (agora(), row["id"]),
    ).rowcount
    conn.commit()
    return row if ok else None


def salvar_resultado(conn, item_id: int, plataforma: str, extraido_json: str, resultado_json: str,
                     categoria: str, campos_json: str) -> None:
    conn.execute(
        """UPDATE items SET status = 'para_avaliacao', plataforma = ?, extraido_json = ?, resultado_json = ?,
               categoria = ?, campos_json = ?, erro = NULL, atualizado_em = ?
           WHERE id = ? AND status = 'processando'""",
        (plataforma, extraido_json, resultado_json, categoria, campos_json, agora(), item_id),
    )
    conn.commit()


def marcar_erro(conn, item_id: int, mensagem: str) -> None:
    conn.execute(
        """UPDATE items SET status = 'erro', erro = ?, tentativas = tentativas + 1, atualizado_em = ?
           WHERE id = ?""",
        (mensagem[:1000], agora(), item_id),
    )
    conn.commit()


def obter(conn, item_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()


def salvar_edicao(conn, item_id: int, categoria: str, campos_json: str, nota: str | None) -> None:
    """Edições feitas na triagem (rascunho, antes de aprovar)."""
    conn.execute(
        "UPDATE items SET categoria = ?, campos_json = ?, nota = ?, atualizado_em = ? WHERE id = ?",
        (categoria, campos_json, nota or None, agora(), item_id),
    )
    conn.commit()


def mudar_status(conn, item_id: int, status: str, exportado: bool = False) -> None:
    assert status in STATUS
    conn.execute(
        "UPDATE items SET status = ?, atualizado_em = ?, exportado_em = COALESCE(?, exportado_em) WHERE id = ?",
        (status, agora(), agora() if exportado else None, item_id),
    )
    conn.commit()


def contar_por_status(conn) -> dict[str, int]:
    rows = conn.execute("SELECT status, COUNT(*) AS n FROM items GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def listar(conn, status: str | None = None, limite: int = 20) -> list[sqlite3.Row]:
    if status:
        return conn.execute(
            "SELECT * FROM items WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limite)
        ).fetchall()
    return conn.execute("SELECT * FROM items ORDER BY id DESC LIMIT ?", (limite,)).fetchall()
