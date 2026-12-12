"""Consulta da ficha da proposição no portal da ALMG, só para conferência do dossiê.

Modos:
  indisponivel  não consulta nada (simula a ficha fora do ar; o dossiê sai só do Diário)
  online        GET na página pública da proposição (uma requisição por proposição, sem custo)
  arquivo       lê uma cópia salva da página (HTML) de uma pasta local

A ficha nunca cria nem apaga ato: só marca o dossiê como conferido ou não.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone
from typing import Dict, Optional

from reconhecimento import Proposicao

URL_FICHA = "https://www.almg.gov.br/projetos-de-lei/{tipo}/{numero}/{ano}"
TIMEOUT_S = 20


def url(p: Proposicao) -> str:
    return URL_FICHA.format(tipo=p.tipo, numero=p.numero, ano=p.ano)


def _avaliar(html: str, p: Proposicao) -> str:
    n = f"{p.numero:,}".replace(",", ".")
    if f"{n}/{p.ano}" in html or f"{p.numero}/{p.ano}" in html:
        return "conferido"
    return "ficha_sem_a_proposicao"


def consultar(p: Proposicao, modo: str, pasta_arquivo: Optional[str] = None) -> Dict:
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    base = {"modo": modo, "url": url(p), "consultado_em": agora}
    if modo == "indisponivel":
        return {**base, "status": "indisponivel", "motivo": "simulado (--ficha indisponivel)"}
    if modo == "arquivo":
        caminho = os.path.join(pasta_arquivo or ".", f"{p.id}.html")
        if not os.path.exists(caminho):
            return {**base, "status": "indisponivel", "motivo": f"arquivo ausente: {caminho}"}
        with open(caminho, "rb") as f:
            bruto = f.read()
        html = bruto.decode("utf-8", errors="replace")
        return {**base, "arquivo": caminho, "sha256": hashlib.sha256(bruto).hexdigest(), "status": _avaliar(html, p)}
    if modo == "online":
        import requests
        try:
            r = requests.get(url(p), timeout=TIMEOUT_S, headers={"User-Agent": "radar-coletor-m11"})
        except requests.RequestException as e:
            return {**base, "status": "indisponivel", "motivo": f"erro de rede: {type(e).__name__}"}
        if r.status_code != 200:
            return {**base, "status": "indisponivel", "motivo": f"HTTP {r.status_code}"}
        return {**base, "http": 200, "sha256": hashlib.sha256(r.content).hexdigest(), "status": _avaliar(r.text, p)}
    raise ValueError(f"modo de ficha desconhecido: {modo}")
