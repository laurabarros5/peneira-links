"""Etapa 2: pega itens `novo` da fila, extrai o conteúdo, classifica e deixa `para_avaliacao`.

Um item só é processado depois que a janela de nota (NOTE_WINDOW_SECONDS) fechou,
para a nota chegar antes da classificação.
"""
from __future__ import annotations

import json
import logging
import time

from app import config, db, miniaturas
from app.classify.classifier import ClassificacaoErro, CotaEsgotada, classificar
from app.extract.router import extrair

log = logging.getLogger(__name__)

PAUSA_ENTRE_ITENS = 5  # segundos; poupa a cota do Gemini e o DuckDuckGo


def processar_item(conn, row) -> bool:
    """Processa um item já reservado (status `processando`). True se deu certo."""
    item_id, url = row["id"], row["url"]
    log.info("#%s %s", item_id, url)
    try:
        conteudo, avisos = extrair(url, row["nota"])
        resultado = classificar(conteudo)
        resultado.avisos = avisos + resultado.avisos
    except CotaEsgotada:
        conn.execute("UPDATE items SET status = 'novo' WHERE id = ?", (item_id,))
        conn.commit()
        raise
    except ClassificacaoErro as e:
        log.warning("#%s erro na classificação: %s", item_id, e)
        db.marcar_erro(conn, item_id, str(e))
        return False
    except Exception as e:  # noqa: BLE001 - um item com problema não pode parar a fila
        log.exception("#%s erro inesperado", item_id)
        db.marcar_erro(conn, item_id, f"{type(e).__name__}: {e}")
        return False

    db.salvar_resultado(
        conn, item_id,
        plataforma=conteudo.plataforma,
        extraido_json=conteudo.model_dump_json(),
        resultado_json=resultado.model_dump_json(),
        categoria=resultado.classificacao.categoria.value,
        campos_json=json.dumps(resultado.campos, ensure_ascii=False),
    )
    miniaturas.salvar(item_id, conteudo.imagem_url)  # cópia local para o acervo (o link expira)
    aba = config.taxonomia()[resultado.classificacao.categoria.value]["aba"]
    log.info("#%s -> %s | tags: %s%s", item_id, aba, resultado.campos.get("tags") or "-",
             f" | {len(resultado.avisos)} aviso(s)" if resultado.avisos else "")
    return True


ultima_rodada_cota_esgotada = False


def processar_pendentes(conn=None, limite: int | None = None) -> tuple[int, int]:
    """Processa o que estiver pronto e sai. Retorna (sucessos, erros).
    Se a cota do Gemini acabar, para e deixa o resto em `novo` (ver `ultima_rodada_cota_esgotada`)."""
    global ultima_rodada_cota_esgotada
    ultima_rodada_cota_esgotada = False
    conn = conn or db.conectar()
    if n := db.reabrir_travados(conn):
        log.info("%s item(ns) que tinham ficado travados voltaram para a fila", n)
    ok = falhas = 0
    while limite is None or ok + falhas < limite:
        row = db.pegar_proximo(conn, config.NOTE_WINDOW_SECONDS)
        if row is None:
            break
        if ok + falhas:
            time.sleep(PAUSA_ENTRE_ITENS)
        try:
            sucesso = processar_item(conn, row)
        except CotaEsgotada as e:
            ultima_rodada_cota_esgotada = True
            restantes = db.contar_por_status(conn).get("novo", 0)
            log.warning("%s Parando; %s item(ns) seguem na fila para a próxima vez.", e, restantes)
            break
        if sucesso:
            ok += 1
        else:
            falhas += 1
    return ok, falhas


def processar_em_loop(conn=None, intervalo: int = 60) -> None:
    conn = conn or db.conectar()
    log.info("Worker rodando: verifica a fila a cada %ss (Ctrl+C para parar)", intervalo)
    while True:
        ok, falhas = processar_pendentes(conn)
        if ok or falhas:
            log.info("Rodada: %s classificado(s), %s erro(s)", ok, falhas)
        time.sleep(intervalo)
