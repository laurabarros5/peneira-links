"""Captura os links enviados ao bot do Telegram e coloca na fila.

Uso (na pasta do projeto):
    .venv\\Scripts\\python.exe scripts\\run_capture.py          # lê o que está pendente e sai
    .venv\\Scripts\\python.exe scripts\\run_capture.py --loop   # fica escutando (Ctrl+C para parar)
"""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from app import db  # noqa: E402
from app.capture import telegram_poller  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Captura links do Telegram para a fila.")
    ap.add_argument("--loop", action="store_true", help="fica escutando continuamente")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    conn = db.conectar()
    try:
        if args.loop:
            telegram_poller.capturar_em_loop(conn)
        else:
            n = telegram_poller.capturar_uma_vez(conn)
            print(f"{n} mensagem(ns) processada(s).")
            print(telegram_poller._resumo_fila(conn))
    except KeyboardInterrupt:
        print("\nParado.")


if __name__ == "__main__":
    main()
