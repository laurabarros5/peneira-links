"""Escolhe o extrator pelo domínio e nunca deixa a extração derrubar o item:
se não der para ler o conteúdo, segue só com a URL e a nota (e um aviso)."""
from __future__ import annotations

from urllib.parse import urlsplit

from app.classify.schemas import ConteudoExtraido
from app.extract.social import ExtracaoErro, extrair_social
from app.extract.web import extrair_web

_SOCIAL = {
    "instagram.com": "instagram",
    "tiktok.com": "tiktok",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "vimeo.com": "vimeo",
}


def detectar_plataforma(url: str) -> str:
    host = urlsplit(url if "://" in url else "https://" + url).netloc.lower().split(":")[0]
    for dominio, nome in _SOCIAL.items():
        if host == dominio or host.endswith("." + dominio):
            return nome
    return "web"


def extrair(url: str, nota: str | None = None) -> tuple[ConteudoExtraido, list[str]]:
    plataforma = detectar_plataforma(url)
    try:
        if plataforma == "web":
            return extrair_web(url, nota), []
        return extrair_social(url, plataforma, nota), []
    except ExtracaoErro as e:
        aviso = f"Não consegui ler o conteúdo ({e}). Classificado só com a URL e a nota."
        return ConteudoExtraido(url=url, plataforma=plataforma, nota=nota), [aviso]
