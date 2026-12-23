"""Cria na planilha as abas da taxonomia que ainda não existem, já com o cabeçalho.

Não altera abas que já têm conteúdo: se faltar alguma coluna nelas, só avisa.

Uso (na raiz do projeto):
    python scripts/criar_abas.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

from app import config  # noqa: E402
from app.export.sheets import _planilha  # noqa: E402


def main() -> None:
    sh = _planilha()
    existentes = {ws.title: ws for ws in sh.worksheets()}
    print(f"Planilha: {sh.title} | taxonomia: config/{config.arquivo_taxonomia().name}")
    for cat in config.taxonomia().values():
        cabecalho = [c["coluna"] for c in cat["colunas"]]
        ws = existentes.get(cat["aba"])
        if ws is None:
            ws = sh.add_worksheet(title=cat["aba"], rows=200, cols=max(len(cabecalho), 10))
            atual = []
        else:
            atual = ws.get_all_values()
        if not any(cel.strip() for linha in atual for cel in linha):
            ws.update(values=[cabecalho], range_name="A1", value_input_option="RAW")
            ws.freeze(rows=1)
            print(f"[CRIADA] {cat['aba']}")
            continue
        faltam = [c for c in cabecalho if c not in [h.strip() for h in atual[0]]]
        print(f"[OK] {cat['aba']}" if not faltam
              else f"[ATENÇÃO] {cat['aba']}: acrescente na linha 1 as colunas {faltam}")


if __name__ == "__main__":
    main()
