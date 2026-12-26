"""A regra em execução, vista de dentro de um coletor.

O orquestrador (coletor.py rodar-regras) chama cada módulo em um processo separado e diz, por variáveis de
ambiente, em nome de qual regra cadastrada (regras_evento) a coleta roda:

    RADAR_REGRA_ID, RADAR_REGRA_VERSAO     linha de regras_evento que está valendo
    RADAR_REGRAS_MANIFESTO                 identificador do conjunto de regras da rodada (execucoes.config_manifest_id)
    RADAR_REGRAS_ADICIONAIS                JSON [{"id", "versao", "carteira_id"}]: outras regras que usam a MESMA
                                           captura; os eventos entram também nas carteiras delas
    RADAR_PRESERVAR_EXISTENTES=1           evento que já existe não é tocado: nem campo, nem nota, nem evidência

Sem essas variáveis (rodada diária atual) todas as funções devolvem vazio e a gravação é a de sempre.
Só escreve em carteira_membros, e só quando há regra adicional.
"""
from __future__ import annotations

import json
import os
from typing import List, Optional

VAR_ID = "RADAR_REGRA_ID"
VAR_VERSAO = "RADAR_REGRA_VERSAO"
VAR_MANIFESTO = "RADAR_REGRAS_MANIFESTO"
VAR_ADICIONAIS = "RADAR_REGRAS_ADICIONAIS"
VAR_PRESERVAR = "RADAR_PRESERVAR_EXISTENTES"


def regra_atual() -> Optional[dict]:
    """{'id', 'versao'} da regra em execução, ou None quando a rodada não veio do orquestrador de regras."""
    id_ = (os.environ.get(VAR_ID) or "").strip()
    if not id_:
        return None
    versao = (os.environ.get(VAR_VERSAO) or "").strip()
    if not versao.isdigit():
        raise RuntimeError(f"{VAR_ID} definida sem {VAR_VERSAO} numérica: a rastreabilidade ficaria incompleta.")
    return {"id": id_, "versao": int(versao)}


def regras_adicionais() -> List[dict]:
    texto = (os.environ.get(VAR_ADICIONAIS) or "").strip()
    return json.loads(texto) if texto else []


def campos_da_regra() -> dict:
    """Colunas regra_evento_id/regra_evento_versao de events e event_scores."""
    r = regra_atual()
    return {"regra_evento_id": r["id"], "regra_evento_versao": r["versao"]} if r else {}


def campos_da_execucao() -> dict:
    """Coluna config_manifest_id de execucoes: qual conjunto de regras valia nesta rodada."""
    m = (os.environ.get(VAR_MANIFESTO) or "").strip()
    return {"config_manifest_id": m} if m else {}


def totais(dados: Optional[dict]) -> Optional[dict]:
    """Acrescenta a regra aplicada aos totais da execução (execucoes.totais)."""
    r = regra_atual()
    if not r:
        return dados
    return {**(dados or {}), "regra": r, "regras_adicionais": regras_adicionais()}


def preservar_existentes() -> bool:
    """Decisão de 26/12/2026: o que já rodou fica como está. O orquestrador de regras liga isto por padrão."""
    return (os.environ.get(VAR_PRESERVAR) or "").strip() == "1"


def deve_preservar(sb, empresa_id: str, id_evento: str) -> bool:
    """O evento já existe nesta empresa e a rodada não pode mexer nele."""
    if not preservar_existentes():
        return False
    if not empresa_id:
        raise RuntimeError("deve_preservar exige empresa_id (isolamento por empresa).")
    r = sb.table("events").select("id").eq("empresa_id", empresa_id).eq("id_evento", id_evento).limit(1).execute()
    return bool(r.data)


def vincular_carteiras(sb, event_id: str, regras: Optional[List[dict]] = None) -> int:
    """Um evento, várias carteiras: além da carteira principal (events.carteira_id), entra nas carteiras das
    outras regras que usam a mesma captura. Não recoloca o que uma pessoa retirou. Devolve quantos vínculos criou."""
    criados = 0
    for r in regras_adicionais() if regras is None else regras:
        ja = (sb.table("carteira_membros").select("carteira_id").eq("carteira_id", r["carteira_id"])
              .eq("event_id", event_id).limit(1).execute())
        if ja.data:
            continue
        sb.table("carteira_membros").insert(
            {"carteira_id": r["carteira_id"], "event_id": event_id, "origem": "regra"}).execute()
        criados += 1
    return criados
