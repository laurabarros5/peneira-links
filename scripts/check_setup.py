"""Verifica se Telegram, Gemini e Google Sheets estão configurados.

Uso (na raiz do projeto, com o venv ativo):
    python scripts/check_setup.py
"""
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402  (também aplica FORCAR_IPV4)

ok = True


def report(name: str, success: bool, detail: str = "") -> None:
    global ok
    ok &= success
    print(f"[{'OK' if success else 'FALHOU'}] {name}" + (f" — {detail}" if detail else ""))


# --- Telegram ---
token = os.getenv("TELEGRAM_BOT_TOKEN", "")
try:
    me = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=15).json()
    report("Telegram: token", me.get("ok", False), "@" + me["result"]["username"] if me.get("ok") else str(me))
    upd = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15).json()
    chats = {u["message"]["chat"]["id"] for u in upd.get("result", []) if "message" in u}
    allowed = os.getenv("TELEGRAM_ALLOWED_CHAT_ID", "")
    if chats:
        print(f"      chat_ids vistos nas mensagens recentes: {sorted(chats)}")
    report("Telegram: TELEGRAM_ALLOWED_CHAT_ID", allowed.lstrip("-").isdigit() and allowed != "000000000",
           "mande um 'oi' ao bot e rode de novo para ver seu chat_id" if not chats else "")
except Exception as e:  # noqa: BLE001
    report("Telegram", False, repr(e))

# --- Gemini (Google AI Studio) ---
try:
    from google import genai

    key = os.getenv("GEMINI_API_KEY", "")
    if not key or key.startswith("cole-aqui"):
        raise RuntimeError("GEMINI_API_KEY não preenchida no .env")
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    gclient = genai.Client(api_key=key)  # manter a referência: o SDK fecha clientes soltos
    info = gclient.models.get(model=model)  # não consome cota de geração
    report("Gemini: API key e modelo", True, info.name)
except Exception as e:  # noqa: BLE001
    report("Gemini", False, repr(e))

# --- Google Sheets ---
try:
    import gspread

    sa_file = ROOT / os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "credentials/service_account.json")
    gc = gspread.service_account(filename=str(sa_file))
    sh = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID", ""))
    existing = {ws.title for ws in sh.worksheets()}
    report("Sheets: acesso à planilha", True, sh.title)
    cats = config.taxonomia()
    print(f"      taxonomia em uso: config/{config.arquivo_taxonomia().name}")
    for cat in cats.values():
        aba = cat["aba"]
        if aba not in existing:
            report(f"Sheets: aba '{aba}'", False, f"não existe na planilha; rode scripts/criar_abas.py. Existentes: {sorted(existing)}")
            continue
        header = [h.strip() for h in sh.worksheet(aba).row_values(1)]
        missing = [c["coluna"] for c in cat["colunas"] if c["coluna"] not in header]
        report(f"Sheets: aba '{aba}' e colunas", not missing,
               f"faltando na linha 1: {missing} | encontradas: {header}" if missing else "")
except Exception as e:  # noqa: BLE001
    report("Google Sheets", False, repr(e) + " (a planilha foi compartilhada com o e-mail da service account?)")

sys.exit(0 if ok else 1)
