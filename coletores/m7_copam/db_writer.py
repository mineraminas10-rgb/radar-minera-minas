"""
Módulo 7 — escrita no Supabase via service_role key. Mesmo padrão do M8/M9A, com uma diferença: este
arquivo só INSERE. Não há update de evento, documento, evidência ou marco já gravado, nem exclusão.
A única linha atualizada é a da própria execução, ao terminar.

Não grava event_scores nem checklist_editorial e não chama IA.

Variáveis de ambiente: SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY (nunca no código nem na linha de comando).
"""
import os
import re
import sys
from datetime import datetime, timezone
from typing import List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))

import dados_pessoais
import escopo
import regra_execucao

import discovery

MODULO = "M7_copam_cmi"
VERSAO_COLETOR = "m7-copam-v0.1"
TAMANHO_TRECHO = 2000
PAGINA = 1000


def get_client():
    from supabase import create_client  # só quem fala com o banco precisa do pacote

    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])


def buscar_fonte(sb, empresa_id: Optional[str] = None, carteira_id: Optional[str] = None) -> dict:
    """{'id', 'empresa_id', 'carteira_id'}; falha se a empresa ou a carteira não estiverem definidas (escopo.py)."""
    return escopo.resolver_escopo(
        sb, discovery.URL_BASE, empresa_id=empresa_id or os.environ.get("RADAR_EMPRESA_ID"),
        carteira_id=carteira_id or os.environ.get("RADAR_CARTEIRA_ID"), rotulo="M7")


def listar_eventos(sb, empresa_id: str) -> List[dict]:
    """Eventos M7 já gravados desta empresa (só leitura)."""
    if not empresa_id:
        raise RuntimeError("listar_eventos exige empresa_id (isolamento por empresa).")
    saida: List[dict] = []
    while True:
        r = (sb.table("events").select("id, id_evento, processo, municipio, data_evento, status_editorial, created_at").eq("empresa_id", empresa_id)
             .eq("modulo", MODULO).order("id_evento").range(len(saida), len(saida) + PAGINA - 1).execute())
        saida.extend(r.data or [])
        if len(r.data or []) < PAGINA:
            return saida


def criar_execucao(sb, id_execucao: str, ambiente: str, empresa_id: str, carteira_id: str) -> str:
    if not empresa_id or not carteira_id:
        raise RuntimeError("Execução sem empresa_id/carteira_id: o escopo da coleta precisa estar definido.")
    r = sb.table("execucoes").insert({
        "id_execucao": id_execucao, "inicio": datetime.now(timezone.utc).isoformat(), "ambiente": ambiente,
        "versao_coletor": VERSAO_COLETOR, "versao_score": {}, "status_final": "parcial",
        "empresa_id": empresa_id, "carteira_id": carteira_id, **regra_execucao.campos_da_execucao(),
    }).execute()
    return r.data[0]["id"]


def finalizar_execucao(sb, execucao_id: str, totais: dict, status_final: str) -> None:
    sb.table("execucoes").update({
        "fim": datetime.now(timezone.utc).isoformat(), "totais": regra_execucao.totais(totais), "status_final": status_final,
    }).eq("id", execucao_id).execute()


def registrar_log_coleta(sb, execucao_id: str, source_id: str, contagens: dict, empresa_id: str) -> None:
    sb.table("log_coleta").insert({
        "execucao_id": execucao_id, "source_id": source_id, "empresa_id": empresa_id, **contagens}).execute()


def criar_evento(sb, id_evento: str, campos: dict, execucao_id: str, empresa_id: str, carteira_id: str,
                 fonte_id: str) -> str:
    """fonte_id é a fonte cadastrada em sources; sem ela o card do Radar não mostra "Fonte oficial"."""
    r = sb.table("events").insert({
        "id_evento": id_evento, "modulo": MODULO, "execucao_criacao_id": execucao_id,
        "empresa_id": empresa_id, "carteira_id": carteira_id, "fonte_id": fonte_id, **campos,
        **regra_execucao.campos_da_regra()}).execute()
    regra_execucao.vincular_carteiras(sb, r.data[0]["id"])
    return r.data[0]["id"]


def garantir_documento(sb, url: str, hash_documento: str, tipo: str, empresa_id: str, event_id: str):
    """(id, criado). Documento já gravado fica como está, inclusive o evento a que pertence.
    O banco recusa documento sem evento e aceita cada PDF uma vez só por empresa. Por isso pauta e decisão,
    que valem para a reunião inteira, ficam no primeiro evento e se ligam aos demais pelas evidências."""
    r = (sb.table("documentos").select("id").eq("empresa_id", empresa_id).eq("url", url)
         .eq("hash_documento", hash_documento).limit(1).execute())
    if r.data:
        return r.data[0]["id"], False
    r = sb.table("documentos").insert({
        "event_id": event_id, "url": url, "hash_documento": hash_documento, "tipo": tipo, "orgao": "COPAM",
        "status": "processado", "versao": 1, "empresa_id": empresa_id}).execute()
    return r.data[0]["id"], True


def garantir_evidencia(sb, event_id: str, documento_id: str, campo: str, trecho: str, empresa_id: str):
    """(id, criada). Mesmo evento + documento + campo + trecho não entra duas vezes."""
    trecho = dados_pessoais.sem_cpf(trecho)[:TAMANHO_TRECHO]
    r = (sb.table("evidencias").select("id, trecho_literal").eq("event_id", event_id)
         .eq("documento_id", documento_id).eq("campo_sustentado", campo).execute())
    for x in r.data or []:
        if x.get("trecho_literal") == trecho:
            return x["id"], False
    r = sb.table("evidencias").insert({
        "event_id": event_id, "documento_id": documento_id, "trecho_literal": trecho, "campo_sustentado": campo,
        "tipo_afirmacao": "fato", "metodo_extracao": "nativo", "confianca": None, "empresa_id": empresa_id,
    }).execute()
    return r.data[0]["id"], True


def _chave_marco(trecho: Optional[str]):
    m = re.match(r"Item (\d+\.\d+) .*view-externo\?id=(\d+)$", trecho or "", re.DOTALL)
    return m.groups() if m else None


def reunioes_do_evento(sb, event_id: str):
    """({(item, id da reunião)}, data do último marco) que a linha do tempo do evento já registra."""
    r = sb.table("timeline_processual").select("id, trecho_literal, data_marco").eq("event_id", event_id).execute()
    linhas = r.data or []
    return ({c for x in linhas if (c := _chave_marco(x.get("trecho_literal")))},
            max((str(x["data_marco"])[:10] for x in linhas if x.get("data_marco")), default=None))


def garantir_marco_pauta(sb, event_id: str, data: str, numero: str, titulo_reuniao: str, url_view: str,
                         evidencia_id: Optional[str], empresa_id: str) -> bool:
    """Um marco por item e reunião. `documento` é o tipo do vocabulário fechado que descreve a pauta sem
    afirmar resultado: `julgamento` ou `decisao` diriam mais do que a pauta prova."""
    trecho = f"Item {numero} da pauta da {titulo_reuniao}: {url_view}"
    r = sb.table("timeline_processual").select("id, trecho_literal").eq("event_id", event_id).execute()
    if any(_chave_marco(x.get("trecho_literal")) == _chave_marco(trecho) for x in r.data or []):
        return False
    sb.table("timeline_processual").insert({
        "event_id": event_id, "tipo_marco": "documento", "data_marco": data, "trecho_literal": trecho,
        "evidencia_id": evidencia_id, "confianca": None, "empresa_id": empresa_id}).execute()
    return True
