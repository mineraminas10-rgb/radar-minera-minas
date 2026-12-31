"""Conferência do bloco `modulos.M9A.encaminhamento.cessao_pequena`.

O critério tira da lista a apurar a cessão burocrática de área pequena, ainda em pesquisa e sem empresa grande. Não muda
nota; quem o aplica é signals.cessao_pequena, do M9A.
"""
from __future__ import annotations

from typing import List

CAMINHO = "modulos.M9A.encaminhamento.cessao_pequena"
CAMPOS = {"ativo", "fases_do_processo", "area_maxima_ha", "texto"}
FASES_DO_PROCESSO = ("requerimento_pesquisa", "autorizacao_pesquisa")


def erros(cfg) -> List[str]:
    if not isinstance(cfg, dict) or set(cfg) != CAMPOS:
        return [f"{CAMINHO}: precisa ter exatamente {sorted(CAMPOS)}"]
    saida = [] if isinstance(cfg["ativo"], bool) else [f"{CAMINHO}.ativo: verdadeiro ou falso"]
    fases = cfg["fases_do_processo"]
    if not isinstance(fases, list) or not fases or any(f not in FASES_DO_PROCESSO for f in fases):
        saida.append(f"{CAMINHO}.fases_do_processo: só {list(FASES_DO_PROCESSO)}")
    area = cfg["area_maxima_ha"]
    if isinstance(area, bool) or not isinstance(area, (int, float)) or not 0 < area <= 2000:
        saida.append(f"{CAMINHO}.area_maxima_ha: número maior que 0 e até 2000")
    return saida + ([] if isinstance(cfg["texto"], str) and cfg["texto"].strip() else [f"{CAMINHO}.texto: texto que a editora lê"])
