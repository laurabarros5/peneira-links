"""Abre a interface de triagem em http://127.0.0.1:8765 (Ctrl+C para fechar).

Uso (na pasta do projeto):
    .venv\\Scripts\\python.exe scripts\\run_ui.py
    .venv\\Scripts\\python.exe scripts\\run_ui.py --sem-navegador
"""
import argparse
import logging
import sys
import threading
import warnings
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore", category=Warning, module="urllib3")

import uvicorn  # noqa: E402

from app import config  # noqa: E402
from app.web.server import app  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-navegador", action="store_true", help="não abre o navegador automaticamente")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for ruidoso in ("httpx", "httpx2", "google_genai", "primp", "ddgs", "trafilatura"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    url = f"http://127.0.0.1:{config.UI_PORT}"
    print(f"\nTriagem aberta em {url}  (Ctrl+C para fechar)\n")
    if not args.sem_navegador:
        threading.Timer(1.5, webbrowser.open, args=[url]).start()
    uvicorn.run(app, host="127.0.0.1", port=config.UI_PORT, log_level="warning")


if __name__ == "__main__":
    main()
