"""Processa a fila: extrai o conteúdo dos links e classifica (Etapa 2).

Uso (na pasta do projeto):
    .venv\\Scripts\\python.exe scripts\\run_worker.py            # processa o que estiver pronto e sai
    .venv\\Scripts\\python.exe scripts\\run_worker.py --loop     # fica rodando (Ctrl+C para parar)
    .venv\\Scripts\\python.exe scripts\\run_worker.py --erros    # recoloca os itens com erro na fila antes
    .venv\\Scripts\\python.exe scripts\\run_worker.py --limite 3 # processa no máximo 3 itens
"""
import argparse
import logging
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore", category=Warning, module="urllib3")

from app import db, worker  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description="Extrai e classifica os itens da fila.")
    ap.add_argument("--loop", action="store_true", help="fica rodando e verifica a fila a cada minuto")
    ap.add_argument("--erros", action="store_true", help="tenta de novo os itens com erro")
    ap.add_argument("--limite", type=int, default=None, help="máximo de itens nesta execução")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for ruidoso in ("httpx", "httpx2", "google_genai", "primp", "ddgs", "trafilatura"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    conn = db.conectar()
    if args.erros and (n := db.reabrir_erros(conn)):
        print(f"{n} item(ns) com erro voltaram para a fila.")
    try:
        if args.loop:
            worker.processar_em_loop(conn)
        else:
            ok, falhas = worker.processar_pendentes(conn, args.limite)
            print(f"\nClassificados: {ok} | Erros: {falhas}")
            print("Totais:", db.contar_por_status(conn))
    except KeyboardInterrupt:
        print("\nParado. Itens em andamento voltam para a fila na próxima execução.")


if __name__ == "__main__":
    main()
