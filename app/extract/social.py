"""Instagram / TikTok / YouTube / Vimeo via yt-dlp, só metadados (nada é baixado).

`ignore_no_formats_error` faz o yt-dlp devolver legenda, autor e data mesmo em posts
de imagem/carrossel do Instagram (que não têm vídeo).
"""
from __future__ import annotations

import logging

import yt_dlp

from app import config
from app.classify.schemas import ConteudoExtraido

log = logging.getLogger(__name__)


class ExtracaoErro(Exception):
    pass


class _LogSilencioso:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): log.debug("yt-dlp: %s", msg)


def _opcoes() -> dict:
    opts = {
        "skip_download": True,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "ignore_no_formats_error": True,
        "socket_timeout": 20,
        "logger": _LogSilencioso(),
    }
    if config.YTDLP_COOKIES_FILE and config.YTDLP_COOKIES_FILE.exists():
        opts["cookiefile"] = str(config.YTDLP_COOKIES_FILE)
    return opts


def _data(yyyymmdd: str | None) -> str | None:
    if yyyymmdd and len(yyyymmdd) == 8 and yyyymmdd.isdigit():
        return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:]}"
    return None


def extrair_social(url: str, plataforma: str, nota: str | None = None) -> ConteudoExtraido:
    try:
        with yt_dlp.YoutubeDL(_opcoes()) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as e:
        raise ExtracaoErro(str(e).replace("ERROR: ", "")[:300]) from None
    if not info:
        raise ExtracaoErro("yt-dlp não devolveu metadados")

    # carrossel do Instagram vem como "playlist": a legenda está no topo ou na 1ª entrada
    entrada = (info.get("entries") or [None])[0] or {}
    descricao = info.get("description") or entrada.get("description") or ""
    titulo = info.get("title") or entrada.get("title")
    if titulo and titulo.lower().startswith(("post by ", "video by ")):
        titulo = None  # título genérico do Instagram não ajuda

    extras = []
    if info.get("tags"):
        extras.append("Tags do autor: " + ", ".join(info["tags"][:20]))
    if info.get("chapters"):
        extras.append("Capítulos: " + "; ".join(c.get("title", "") for c in info["chapters"][:20]))
    texto = "\n\n".join(p for p in [descricao.strip(), *extras] if p)

    return ConteudoExtraido(
        url=url,
        plataforma=plataforma,
        titulo=titulo,
        texto=texto or None,
        autor=info.get("uploader") or info.get("channel") or info.get("uploader_id") or entrada.get("uploader"),
        data_publicacao=_data(info.get("upload_date") or entrada.get("upload_date")),
        nota=nota,
        imagem_url=info.get("thumbnail") or entrada.get("thumbnail"),
    )
