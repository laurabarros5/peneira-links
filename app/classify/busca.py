"""Busca web gratuita via DuckDuckGo (biblioteca `ddgs`, sem chave de API).

A `ddgs` não é um serviço oficial: em uso intenso o DuckDuckGo pode limitar as
requisições por alguns minutos. Aqui cada falha é tratada como "sem resultados"
(nunca derruba a classificação), e há uma pausa curta entre consultas.
"""
from __future__ import annotations

import logging
import re
import time

from ddgs import DDGS
from ddgs.exceptions import DDGSException

log = logging.getLogger(__name__)

_PAUSA_ENTRE_CONSULTAS = 3    # segundos
_ESPERA_NOVA_TENTATIVA = 20   # segundos; rajadas de busca causam bloqueio temporário ("No results found")
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
# Domínios que nunca são "fonte original"
_IGNORAR = ("instagram.com", "tiktok.com", "facebook.com", "linktr.ee", "duckduckgo.com")


def urls_no_texto(texto: str | None) -> list[str]:
    """URLs escritas na própria legenda/descrição."""
    vistos: list[str] = []
    for u in _URL_RE.findall(texto or ""):
        u = u.rstrip(".,;:!?")
        if u not in vistos:
            vistos.append(u)
    return vistos


def _consultar(q: str, n: int) -> list[dict]:
    """Uma consulta, com 1 nova tentativa após pausa. Falha => lista vazia."""
    for tentativa in (1, 2):
        try:
            return DDGS().text(q, max_results=n) or []
        except DDGSException as e:  # inclui RatelimitException, TimeoutException e "No results found"
            if tentativa == 2:
                log.warning("Busca falhou para %r: %s", q, e)
                return []
            time.sleep(_ESPERA_NOVA_TENTATIVA)
    return []


def buscar(consultas: list[str], por_consulta: int = 5) -> list[dict]:
    """Roda cada consulta no DuckDuckGo. Retorna [{"titulo", "url", "trecho", "consulta"}], sem duplicatas."""
    resultados: list[dict] = []
    vistos: set[str] = set()
    for i, q in enumerate(c.strip() for c in consultas if c and c.strip()):
        if i:
            time.sleep(_PAUSA_ENTRE_CONSULTAS)
        achados = _consultar(q, por_consulta)
        for r in achados or []:
            url = r.get("href") or ""
            if not url or url in vistos or any(d in url for d in _IGNORAR):
                continue
            vistos.add(url)
            resultados.append({
                "titulo": r.get("title") or "",
                "url": url,
                "trecho": (r.get("body") or "")[:300],
                "consulta": q,
            })
    return resultados


def formatar(resultados: list[dict]) -> str:
    """Texto legível para o prompt de classificação e para conferência na triagem."""
    if not resultados:
        return "(a busca não retornou resultados)"
    linhas = []
    for r in resultados:
        linhas.append(f"- [{r['consulta']}] {r['titulo']}\n  {r['url']}\n  {r['trecho']}")
    return "\n".join(linhas)
