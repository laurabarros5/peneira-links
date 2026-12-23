"""Configuração central: variáveis do .env e a taxonomia (abas, colunas, tags)."""
import os
import re
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Em algumas redes o IPv6 é anunciado mas não funciona, e cada conexão trava ~20 s antes de
# cair para o IPv4. FORCAR_IPV4=1 faz o `requests` usar só IPv4.
if os.getenv("FORCAR_IPV4", "0").strip() not in ("0", "false", ""):
    import socket

    import urllib3.util.connection as _u3conn

    _u3conn.allowed_gai_family = lambda: socket.AF_INET

# --- Telegram ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_ALLOWED_CHAT_ID = int(os.getenv("TELEGRAM_ALLOWED_CHAT_ID", "0") or 0)
NOTE_WINDOW_SECONDS = int(os.getenv("NOTE_WINDOW_SECONDS", "180"))
# 1 = o bot responde no chat ("✅ salvo", "⚠️ já estava salvo", "📝 nota anexada"); 0 = silencioso
TELEGRAM_CONFIRMAR = os.getenv("TELEGRAM_CONFIRMAR", "1").strip() not in ("0", "false", "nao", "não", "")

# --- Gemini (classificador + busca Google) ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
# "ddgs" = busca gratuita via DuckDuckGo | "google" = Grounding with Google Search (exige faturamento)
BUSCA_WEB = os.getenv("BUSCA_WEB", "ddgs").strip().lower()

# --- Google Sheets ---
GOOGLE_SERVICE_ACCOUNT_FILE = ROOT / os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "credentials/service_account.json")
GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")

# --- yt-dlp ---
_cookies = os.getenv("YTDLP_COOKIES_FILE", "").strip()
YTDLP_COOKIES_FILE = (ROOT / _cookies) if _cookies else None

# --- Interface / dados ---
UI_PORT = int(os.getenv("UI_PORT", "8765"))
DB_PATH = ROOT / "data" / "links.db"


# --- Taxonomia ---
# PERSONALIZE as categorias, abas, colunas e tags em config/taxonomia.yaml ou, melhor,
# em uma cópia chamada config/taxonomia.local.yaml (tem prioridade e fica fora do Git).
TAXONOMIA_PADRAO = ROOT / "config" / "taxonomia.yaml"
TAXONOMIA_LOCAL = ROOT / "config" / "taxonomia.local.yaml"

# Campos que o programa sabe preencher. Qualquer outro nome em `campo` é um campo
# personalizado: a IA o preenche conforme a `instrucao` da coluna.
CAMPOS_PADRAO = frozenset({
    "url_post", "link_principal", "fonte_original", "links_relacionados", "titulo_resumo",
    "descricao_pt", "descricao_en", "data_publicacao", "nome_evento", "data_evento", "deadline", "tags",
})
CAMPOS_EVENTO = frozenset({"nome_evento", "data_evento", "deadline"})


class TaxonomiaErro(Exception):
    """taxonomia.yaml com algo faltando ou repetido."""


def arquivo_taxonomia() -> Path:
    return TAXONOMIA_LOCAL if TAXONOMIA_LOCAL.exists() else TAXONOMIA_PADRAO


@lru_cache(maxsize=1)
def _dados_taxonomia() -> dict:
    arq = arquivo_taxonomia()
    try:
        dados = yaml.safe_load(arq.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise TaxonomiaErro(f"{arq.name}: o YAML está mal formatado: {e}") from None
    cats = dados.get("categorias")
    if not isinstance(cats, dict) or not cats:
        raise TaxonomiaErro(f"{arq.name}: defina pelo menos uma categoria em `categorias`")
    abas = set()
    for nome, cat in cats.items():
        onde = f"{arq.name}, categoria '{nome}'"
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(nome)):
            raise TaxonomiaErro(f"{onde}: use só minúsculas, números e _ no identificador, sem acento")
        for chave in ("aba", "descricao", "colunas"):
            if not isinstance(cat, dict) or not cat.get(chave):
                raise TaxonomiaErro(f"{onde}: falta `{chave}`")
        if any(not isinstance(c, dict) or not c.get("coluna") or not c.get("campo") for c in cat["colunas"]):
            raise TaxonomiaErro(f"{onde}: toda coluna precisa de `coluna` e `campo`")
        if cat["aba"] in abas:
            raise TaxonomiaErro(f"{onde}: a aba '{cat['aba']}' está repetida")
        if cat.get("cor") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(cat["cor"])):
            raise TaxonomiaErro(f"{onde}: `cor` precisa ser \"#rrggbb\", entre aspas")
        abas.add(cat["aba"])
        cat["tags"] = [str(t) for t in cat.get("tags") or []]
    return dados


def taxonomia() -> dict:
    """Categorias configuradas: {identificador: {aba, descricao, colunas, tags, ...}}."""
    return _dados_taxonomia()["categorias"]


def perfil() -> str:
    """Quem usa o programa, para dar contexto à IA."""
    return _dados_taxonomia().get("perfil") or "uma pessoa que pesquisa e produz conteúdo"


def campos_da(categoria: str) -> set[str]:
    return {c["campo"] for c in taxonomia()[categoria]["colunas"]}
