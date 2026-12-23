"""Etapa 1: lê mensagens novas do bot (getUpdates) e põe os links na fila.

Regras:
- Só aceita mensagens do chat TELEGRAM_ALLOWED_CHAT_ID.
- Cada URL da mensagem vira um item (links curtos do TikTok, bit.ly etc. são resolvidos).
- Texto que vem JUNTO com o link vira a nota dele.
- Mensagem só de texto (sem link) vira nota do último link enviado até
  NOTE_WINDOW_SECONDS antes (pela hora da mensagem no Telegram, não pela hora da captura).
- URL repetida não entra de novo (a nota nova, se houver, é anexada ao item existente).
- O `offset` do getUpdates fica salvo no banco: cada mensagem é processada uma vez só.

Atenção: o Telegram guarda mensagens não lidas por apenas 24 horas.
"""
from __future__ import annotations

import logging
import re
import time

import requests

from app import config, db

log = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{token}/{metodo}"
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)
_CURTOS = ("vm.tiktok.com", "vt.tiktok.com", "bit.ly", "t.co", "tinyurl.com", "lnkd.in", "pin.it", "shorturl.at")
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PeneiraLinks/1.0"}


def _dicas_de_nota() -> str:
    """Uma linha para cada categoria que pode ser pedida pela nota (`palavras_na_nota`)."""
    return "".join(f"• Escreva \"{c['palavras_na_nota'][0]}\" na nota para mandar direto para \"{c['aba']}\".\n"
                   for c in config.taxonomia().values() if c.get("palavras_na_nota"))


AJUDA = (
    "Oi! Me mande links (compartilhe direto do Instagram, TikTok, YouTube ou navegador).\n"
    "• Para anotar algo, mande um texto logo depois do link "
    f"(até {config.NOTE_WINDOW_SECONDS // 60} min) ou junto na mesma mensagem.\n"
    + _dicas_de_nota() +
    "• /fila mostra quantos itens há em cada etapa."
)


# ------------------------------------------------------------------ API do Telegram

_sessao = requests.Session()  # reaproveita a conexão HTTPS entre chamadas


def _sem_token(texto: str) -> str:
    return texto.replace(config.TELEGRAM_BOT_TOKEN, "<TOKEN>") if config.TELEGRAM_BOT_TOKEN else texto


def _chamar(metodo: str, http_timeout: int = 20, **params):
    try:
        r = _sessao.post(API.format(token=config.TELEGRAM_BOT_TOKEN, metodo=metodo), json=params, timeout=http_timeout)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        # a mensagem original contém a URL com o token
        raise RuntimeError(f"Telegram {metodo}: {_sem_token(str(e))}") from None
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {metodo}: {data.get('error_code')} {data.get('description')}")
    return data["result"]


def responder(chat_id: int, texto: str, reply_to: int | None = None) -> None:
    if not config.TELEGRAM_CONFIRMAR:
        return
    try:
        params = {"chat_id": chat_id, "text": texto, "disable_notification": True,
                  "link_preview_options": {"is_disabled": True}}
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        _chamar("sendMessage", **params)
    except Exception as e:  # noqa: BLE001 - resposta é cortesia, nunca derruba a captura
        log.warning("Não consegui responder no Telegram: %s", e)


# ------------------------------------------------------------------ links

def resolver_link_curto(url: str) -> str:
    host = db._host_base(re.sub(r"^https?://", "", url, flags=re.I).split("/")[0])
    if host not in _CURTOS:
        return url
    try:
        r = requests.get(url, headers=_HEADERS, timeout=15, allow_redirects=True, stream=True)
        r.close()
        return r.url or url
    except requests.RequestException as e:
        log.warning("Não resolvi o link curto %s: %s", url, e)
        return url


def extrair_links(msg: dict) -> tuple[list[str], str]:
    """Retorna (urls, texto_sem_urls)."""
    texto = msg.get("text") or msg.get("caption") or ""
    urls = [u.rstrip(".,;:!?)]}") for u in _URL_RE.findall(texto)]
    for ent in (msg.get("entities") or []) + (msg.get("caption_entities") or []):
        if ent.get("type") == "text_link" and ent.get("url"):
            urls.append(ent["url"])
    vistos: list[str] = []
    for u in urls:
        if not re.match(r"^https?://", u, re.I):
            u = "https://" + u  # "www.site.com" sem protocolo
        if u not in vistos:
            vistos.append(u)
    resto = _URL_RE.sub(" ", texto)
    resto = re.sub(r"[ \t]+", " ", resto).strip()
    return vistos, resto


# ------------------------------------------------------------------ processamento

def _resumo_fila(conn) -> str:
    c = db.contar_por_status(conn)
    nomes = {"novo": "aguardando processamento", "processando": "processando", "para_avaliacao": "para avaliação",
             "aprovado": "aprovados", "descartado": "descartados", "erro": "com erro"}
    linhas = [f"• {nomes[s]}: {c[s]}" for s in db.STATUS if c.get(s)]
    return "📋 Fila:\n" + ("\n".join(linhas) if linhas else "vazia")


def processar_mensagem(conn, msg: dict) -> str | None:
    """Grava o que a mensagem trouxer. Retorna o texto de resposta (ou None)."""
    chat_id = msg["chat"]["id"]
    if chat_id != config.TELEGRAM_ALLOWED_CHAT_ID:
        log.info("Ignorando mensagem do chat %s (não autorizado)", chat_id)
        return None

    quando = db.de_unix(msg["date"])
    urls, resto = extrair_links(msg)

    if not urls:
        if resto.startswith("/"):
            cmd = resto.split()[0].split("@")[0].lower()
            if cmd == "/fila":
                return _resumo_fila(conn)
            return AJUDA
        if not resto:
            return None  # foto/figurinha sem texto
        item_id = db.item_recente_para_nota(conn, chat_id, quando, config.NOTE_WINDOW_SECONDS)
        if item_id is None:
            return (f"⚠️ Não achei nenhum link enviado nos últimos {config.NOTE_WINDOW_SECONDS // 60} min "
                    "para anexar esta nota. Mande o link de novo junto com o texto.")
        voltou = db.anexar_nota_ao_item(conn, item_id, resto, quando)
        extra = " (ele vai ser reclassificado com ela)" if voltou else ""
        return f"📝 Nota anexada ao item #{item_id}{extra}."

    respostas = []
    for url in urls:
        url = resolver_link_curto(url)
        item_id, criado, status = db.inserir_item(conn, url, resto, chat_id, msg["message_id"], quando)
        if criado:
            respostas.append(f"✅ #{item_id} na fila" + (" (com nota)" if resto else ""))
        else:
            if resto:
                db.anexar_nota_ao_item(conn, item_id, resto, quando)
            respostas.append(f"🔁 #{item_id} já estava salvo (status: {status.replace('_', ' ')})"
                             + (", nota anexada" if resto else ""))
    return "\n".join(respostas)


def _processar_lote(conn, updates: list[dict]) -> int:
    n = 0
    for upd in updates:
        msg = upd.get("message")
        resposta = None
        if msg:
            resposta = processar_mensagem(conn, msg)
            n += 1
        db.set_meta(conn, "telegram_offset", str(upd["update_id"] + 1))
        conn.commit()  # grava item + offset juntos
        if resposta and msg:
            responder(msg["chat"]["id"], resposta, msg["message_id"])
    return n


def _get_updates(offset: int, timeout: int) -> list[dict]:
    """`timeout` = segundos de long polling no servidor do Telegram (0 = responde na hora)."""
    return _chamar("getUpdates", http_timeout=timeout + 15,
                   offset=offset, timeout=timeout, allowed_updates=["message"], limit=100)


def capturar_uma_vez(conn=None) -> int:
    """Lê tudo o que estiver pendente e sai. Retorna o nº de mensagens processadas."""
    conn = conn or db.conectar()
    total = 0
    while True:
        updates = _get_updates(int(db.get_meta(conn, "telegram_offset", "0")), 0)
        if not updates:
            return total
        total += _processar_lote(conn, updates)


def capturar_em_loop(conn=None) -> None:
    """Fica escutando (long polling). Ctrl+C para parar."""
    conn = conn or db.conectar()
    espera = 5
    log.info("Escutando o Telegram... (Ctrl+C para parar)")
    while True:
        try:
            updates = _get_updates(int(db.get_meta(conn, "telegram_offset", "0")), 50)
            if updates:
                n = _processar_lote(conn, updates)
                log.info("%s mensagem(ns) processada(s)", n)
            espera = 5
        except RuntimeError as e:
            log.warning("Falha ao falar com o Telegram (%s). Nova tentativa em %ss.", e, espera)
            time.sleep(espera)
            espera = min(espera * 2, 300)
