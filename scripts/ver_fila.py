"""Mostra a fila no terminal.

Uso:
    .venv\\Scripts\\python.exe scripts\\ver_fila.py                  # últimos 20 itens
    .venv\\Scripts\\python.exe scripts\\ver_fila.py novo             # só um status
    .venv\\Scripts\\python.exe scripts\\ver_fila.py --detalhe        # itens "para avaliação", coluna por coluna
    .venv\\Scripts\\python.exe scripts\\ver_fila.py --detalhe erro   # detalhe de outro status
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from app import config, db  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
detalhe = "--detalhe" in sys.argv
status = args[0] if args else ("para_avaliacao" if detalhe else None)

conn = db.conectar()
print("Totais:", db.contar_por_status(conn) or "fila vazia")

for r in db.listar(conn, status):
    nota = f"  📝 {r['nota']}" if r["nota"] else ""
    print(f"\n#{r['id']:<4} {r['status']:<15} {r['recebido_em']}  {r['url']}{nota}")
    if not detalhe:
        continue
    if r["erro"]:
        print(f"   ❌ {r['erro']}")
    if r["categoria"] and r["campos_json"]:
        cat = config.taxonomia()[r["categoria"]]
        campos = json.loads(r["campos_json"])
        print(f"   → aba: {cat['aba']}")
        for c in cat["colunas"]:
            valor = (campos.get(c["campo"]) or "").replace("\n", " | ")
            print(f"   [{c['coluna']}] {valor}")
        for aviso in json.loads(r["resultado_json"]).get("avisos", []):
            print(f"   ⚠️ {aviso}")
