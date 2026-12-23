"""Cópia local das miniaturas (data/miniaturas/<id>.<ext>).

Os links de imagem do Instagram/TikTok expiram em poucos dias; guardando uma cópia
quando o item é classificado, o acervo continua mostrando a imagem.
"""
from __future__ import annotations

import logging
from pathlib import Path

import requests

from app import config

log = logging.getLogger(__name__)

PASTA = config.ROOT / "data" / "miniaturas"
_EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
_MAX = 5_000_000
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PeneiraLinks/1.0"}


def caminho(item_id: int) -> Path | None:
    for ext in _EXT.values():
        p = PASTA / f"{item_id}.{ext}"
        if p.exists():
            return p
    return None


def salvar(item_id: int, url: str | None) -> Path | None:
    """Baixa e guarda a miniatura. Devolve o caminho, ou None se não der (link expirado etc.)."""
    if existente := caminho(item_id):
        return existente
    if not url:
        return None
    try:
        r = requests.get(url, headers=_HEADERS, timeout=20, stream=True)
        tipo = r.headers.get("Content-Type", "").split(";")[0].strip()
        dados = r.raw.read(_MAX + 1, decode_content=True)
        r.close()
    except requests.RequestException as e:
        log.info("Miniatura #%s não baixada: %s", item_id, e)
        return None
    if r.status_code >= 400 or tipo not in _EXT or len(dados) > _MAX:
        return None
    PASTA.mkdir(parents=True, exist_ok=True)
    destino = PASTA / f"{item_id}.{_EXT[tipo]}"
    destino.write_bytes(dados)
    return destino
