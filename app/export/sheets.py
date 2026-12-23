"""Etapa 3: envia um item aprovado para a aba certa da planilha.

A linha é montada pelo CABEÇALHO real da aba (linha 1): cada célula do cabeçalho
é procurada em `taxonomia.yaml` (coluna -> campo). Colunas extras da planilha ficam
vazias; a ordem das colunas pode mudar na planilha sem mexer no código.

Os valores vão como texto puro (RAW): um texto raspado que comece com "=" nunca
vira fórmula.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import gspread

from app import config

log = logging.getLogger(__name__)

_CAMPOS_DE_LINK = ("url_post", "link_principal")


class ExportacaoErro(Exception):
    pass


@lru_cache(maxsize=1)
def _planilha() -> gspread.Spreadsheet:
    gc = gspread.service_account(filename=str(config.GOOGLE_SERVICE_ACCOUNT_FILE))
    return gc.open_by_key(config.GOOGLE_SHEET_ID)


def _aba(nome: str) -> gspread.Worksheet:
    try:
        return _planilha().worksheet(nome)
    except gspread.WorksheetNotFound:
        raise ExportacaoErro(f"A aba '{nome}' não existe na planilha") from None


def ler_acervo() -> dict:
    """Lê todas as abas da taxonomia (somente leitura) em 2 chamadas à API.

    Retorna {categoria: {"aba", "gid", "linhas": [{"linha", "campos", "extras"}]}}.
    `campos` usa os nomes internos (taxonomia.yaml); `extras` são colunas da planilha
    que não estão na taxonomia (aparecem no card, sem perder nada).
    """
    cats = config.taxonomia()
    try:
        sh = _planilha()
        resp = sh.values_batch_get([f"'{c['aba']}'" for c in cats.values()])
        gids = {ws.title: ws.id for ws in sh.worksheets()}
    except gspread.exceptions.APIError as e:
        raise ExportacaoErro(f"Google Sheets recusou a leitura: {e}") from None
    except (OSError, ValueError) as e:
        raise ExportacaoErro(f"Não consegui acessar a planilha: {e}") from None

    saida = {}
    for (nome, cat), faixa in zip(cats.items(), resp.get("valueRanges", [])):
        valores = faixa.get("values", [])
        cab = [h.strip() for h in valores[0]] if valores else []
        col2campo = {c["coluna"].strip(): c["campo"] for c in cat["colunas"]}
        linhas = []
        for i, row in enumerate(valores[1:], start=2):
            row = [str(v) for v in row] + [""] * (len(cab) - len(row))
            if not any(v.strip() for v in row):
                continue  # linha vazia (apagada na planilha)
            por_coluna = dict(zip(cab, row))
            linhas.append({
                "linha": i,
                "campos": {col2campo[h]: v.strip() for h, v in por_coluna.items() if h in col2campo},
                "extras": {h: v.strip() for h, v in por_coluna.items() if h and h not in col2campo and v.strip()},
            })
        saida[nome] = {"aba": cat["aba"], "gid": gids.get(cat["aba"]), "linhas": linhas}
    return saida


def montar_linha(categoria: str, campos: dict[str, str], cabecalho: list[str]) -> list[str]:
    colunas = {c["coluna"].strip(): c["campo"] for c in config.taxonomia()[categoria]["colunas"]}
    return [str(campos.get(colunas.get(h.strip(), ""), "") or "") for h in cabecalho]


def _coluna_de_link(categoria: str, cabecalho: list[str]) -> int | None:
    """Índice (1-based) da coluna que guarda o link do item, para checar duplicata."""
    for c in config.taxonomia()[categoria]["colunas"]:
        if c["campo"] in _CAMPOS_DE_LINK and c["coluna"] in cabecalho:
            return cabecalho.index(c["coluna"]) + 1
    return None


def exportar(categoria: str, campos: dict[str, str], simular: bool = False) -> dict:
    """Acrescenta a linha no fim da aba. Retorna {"aba", "linha", "valores", "ja_existia"}.

    Se o link já estiver na aba, não duplica (devolve ja_existia=True).
    `simular=True` só monta a linha, sem gravar.
    """
    nome_aba = config.taxonomia()[categoria]["aba"]
    try:
        ws = _aba(nome_aba)
        cabecalho = [h.strip() for h in ws.row_values(1)]
        if not cabecalho:
            raise ExportacaoErro(f"A aba '{nome_aba}' está sem cabeçalho na linha 1")
        valores = montar_linha(categoria, campos, cabecalho)

        col = _coluna_de_link(categoria, cabecalho)
        if col:
            link = valores[col - 1].strip().rstrip("/")
            existentes = {v.strip().rstrip("/") for v in ws.col_values(col)[1:]}
            if link and link in existentes:
                return {"aba": nome_aba, "linha": None, "valores": valores, "ja_existia": True}

        if simular:
            return {"aba": nome_aba, "linha": None, "valores": valores, "ja_existia": False}

        resp = ws.append_row(valores, value_input_option="RAW", insert_data_option="INSERT_ROWS",
                             table_range="A1")
    except gspread.exceptions.APIError as e:
        raise ExportacaoErro(f"Google Sheets recusou: {e}") from None
    except (OSError, ValueError) as e:  # credencial ausente/ inválida, rede
        raise ExportacaoErro(f"Não consegui acessar a planilha: {e}") from None

    intervalo = (resp or {}).get("updates", {}).get("updatedRange", "")
    linha = intervalo.rsplit("!", 1)[-1].lstrip("A").split(":")[0] if intervalo else None
    log.info("Exportado para '%s' %s", nome_aba, intervalo)
    return {"aba": nome_aba, "linha": int(linha) if linha and linha.isdigit() else None,
            "valores": valores, "ja_existia": False}
