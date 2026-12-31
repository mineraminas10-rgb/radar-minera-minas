"""Fato novo sobre assunto que o Radar já conhece: acrescenta, nunca sobrescreve.

A rodada por regras preserva o que já existe (regra_execucao.preservar_existentes). Preservar não é ignorar: quando
a fonte traz um ato posterior ao último que o evento registra, o ato entra como documento, evidência e marco da linha
do tempo do MESMO evento, e a execução guarda a novidade em totais.novidades para o editor. Título, nota, status,
carteira, revisão e pré-release do evento não são tocados.

Só é novidade material o que tem prova literal, ainda não está no evento e não é anterior ao último fato conhecido
(ou é posterior à criação do evento, que por isso não poderia conhecê-lo).
Ato antigo que faltava no histórico não é gravado: sai em `anteriores`, porque histórico não se reprocessa.
Não acessa rede e não usa IA.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import List, Optional

from dados_pessoais import sem_cpf

CAMPO = "novidade_material"
CAMPO_TIPO = "descricao_tipo_evento"
MAX_TRECHO = 2000
PAGINA = 1000


@dataclass
class Fato:
    """Um ato lido na fonte sobre um evento que já existe."""
    tipo: str                              # ato, decisao, comunicado_atualizado, pauta...
    trecho: str                            # recorte literal
    data: Optional[str] = None             # AAAA-MM-DD do ato
    url: Optional[str] = None
    hash_documento: Optional[str] = None
    tipo_marco: str = "documento"          # vocabulário fechado de timeline_processual
    orgao: Optional[str] = None
    tipo_oficial: Optional[str] = None     # nome do ato no dicionário da fonte; separa atos com o mesmo texto e a mesma data
    identidade: Optional[str] = None       # quando a fonte prova que é outro documento (hash); dispensa comparar o texto
    processo: Optional[str] = None         # número do processo do ato; num caso com vários, diz a qual deles o andamento pertence


def _normal(texto: Optional[str]) -> str:
    return re.sub(r"\s+", " ", texto or "").strip().casefold()


def impressao(event_id: str, fato: Fato) -> str:
    return hashlib.sha256("|".join([event_id, fato.tipo, fato.data or "", fato.identidade or _normal(fato.trecho)]).encode("utf-8")).hexdigest()


def evento_existente(sb, empresa_id: str, id_evento: str) -> Optional[dict]:
    if not empresa_id:
        raise RuntimeError("evento_existente exige empresa_id (isolamento por empresa).")
    r = (sb.table("events").select("id, id_evento, data_evento, status_editorial, carteira_id, regra_evento_id, hash_versao, created_at")
         .eq("empresa_id", empresa_id).eq("id_evento", id_evento).limit(1).execute())
    return r.data[0] if r.data else None


def _linhas(sb, tabela: str, colunas: str, event_id: str) -> List[dict]:
    """Todas as linhas do evento (o PostgREST corta em 1.000 sem avisar)."""
    saida: List[dict] = []
    while True:
        lote = (sb.table(tabela).select(colunas).eq("event_id", event_id).order("id")
                .range(len(saida), len(saida) + PAGINA - 1).execute().data) or []
        saida += lote
        if len(lote) < PAGINA:
            return saida


def conhecido(sb, evento: dict) -> dict:
    """O que o evento já registra: trechos, impressões de novidade e a data do último fato."""
    ev = _linhas(sb, "evidencias", "id, trecho_literal, hash_evidencia, campo_sustentado", evento["id"])
    tl = _linhas(sb, "timeline_processual", "id, trecho_literal, data_marco, evidencia_id", evento["id"])
    com_marco = {t.get("evidencia_id") for t in tl}
    datas = [str(d)[:10] for d in [evento.get("data_evento")] + [t.get("data_marco") for t in tl] if d]
    # o mesmo texto ("relatório anual entregue") em outra data é outro ato: o marco compara texto e data
    trechos = {(_normal(sem_cpf(t["trecho_literal"])), str(t.get("data_marco") or "")[:10] or None) for t in tl if t.get("trecho_literal")}
    trechos |= {(_normal(sem_cpf(x["trecho_literal"])), None) for x in ev if x.get("trecho_literal") and x["id"] not in com_marco}
    return {"trechos": trechos,
            "tipos": {_normal(x["trecho_literal"]) for x in ev if x.get("campo_sustentado") == CAMPO_TIPO and x.get("trecho_literal")},
            "impressoes": {x["hash_evidencia"] for x in ev if x.get("campo_sustentado") == CAMPO and x.get("hash_evidencia")},
            "ultima_data": max(datas, default=None), "criado_em": str(evento.get("created_at") or "")[:10] or None}


def _ja_registrado(fato: Fato, trechos: set) -> bool:
    """Os coletores cortam o trecho em tamanhos diferentes: o recorte guardado pode ser o começo do que foi lido agora."""
    if fato.identidade:
        return False
    t = _normal(sem_cpf(fato.trecho))
    return any((d is None or fato.data is None or d == fato.data)
               and (t == c or (len(c) >= 80 and t.startswith(c)) or (len(t) >= 80 and c.startswith(t))) for c, d in trechos)


def separar(fatos: List[Fato], sabido: dict, event_id: str) -> dict:
    """{'novos', 'repetidos', 'anteriores', 'sem_prova'}. Não grava."""
    saida = {"novos": [], "repetidos": [], "anteriores": [], "sem_prova": []}
    vistos = set()
    for f in fatos:
        marca = impressao(event_id, f)
        if not _normal(f.trecho):
            saida["sem_prova"].append(f)
        elif marca in vistos or marca in sabido["impressoes"] or _ja_registrado(f, sabido["trechos"]):
            saida["repetidos"].append(f)
        elif (not f.identidade and sabido["ultima_data"] and f.data and f.data < sabido["ultima_data"]
              and not (sabido["criado_em"] and f.data >= sabido["criado_em"])):
            saida["anteriores"].append(f)
        else:
            vistos.add(marca)
            saida["novos"].append(f)
    return saida


def _outro_tipo(fato: Fato, sabido: dict) -> bool:
    """Texto e data iguais ("Arquivo: rel_226-2024.txt") podem ser atos diferentes do mesmo despacho: o tipo oficial separa."""
    return bool(fato.tipo_oficial and sabido["tipos"] and _normal(fato.tipo_oficial) not in sabido["tipos"])


def atos_novos(sb, evento: dict, fatos: List[Fato]) -> List[int]:
    """Posições dos fatos que o evento ainda não conhece. Só leitura."""
    sabido = conhecido(sb, evento)
    separados = separar(fatos, sabido, evento["id"])
    return [i for i, f in enumerate(fatos) if any(f is n for n in separados["novos"])
            or (_outro_tipo(f, sabido) and any(f is n for n in separados["repetidos"]))]


def evento_do_mesmo_ato(sb, candidatos: List[dict], fatos: List[Fato]) -> Optional[dict]:
    """Entre eventos do mesmo processo, o que já tem TODOS estes atos na linha do tempo (mesmo texto, data e tipo oficial)."""
    for evento in candidatos:
        sabido = conhecido(sb, evento)
        trechos = {(t, d) for t, d in sabido["trechos"] if d}
        if fatos and all(f.data and _ja_registrado(f, trechos) and not _outro_tipo(f, sabido) for f in fatos):
            return evento
    return None


def _documento(sb, evento: dict, fato: Fato, empresa_id: str) -> Optional[str]:
    if not fato.url or not fato.hash_documento:
        return None
    r = (sb.table("documentos").select("id").eq("empresa_id", empresa_id).eq("url", fato.url)
         .eq("hash_documento", fato.hash_documento).limit(1).execute())
    if r.data:
        return r.data[0]["id"]
    return sb.table("documentos").insert({
        "event_id": evento["id"], "url": fato.url, "hash_documento": fato.hash_documento, "tipo": "novidade_material",
        "orgao": fato.orgao, "status": "processado", "empresa_id": empresa_id}).execute().data[0]["id"]


def registrar(sb, empresa_id: str, evento: dict, fatos: List[Fato]) -> List[dict]:
    """Acrescenta ao evento o que for novo. Devolve as novidades gravadas, prontas para totais.novidades."""
    separados = separar(fatos, conhecido(sb, evento), evento["id"])
    saida = []
    for f in separados["novos"]:
        ev = sb.table("evidencias").insert({
            "event_id": evento["id"], "documento_id": _documento(sb, evento, f, empresa_id),
            "trecho_literal": sem_cpf(f.trecho)[:MAX_TRECHO], "campo_sustentado": CAMPO, "hash_evidencia": impressao(evento["id"], f),
            "tipo_afirmacao": "fato", "metodo_extracao": "nativo", "confianca": None, "empresa_id": empresa_id,
            **({"resumo_extraido": f"Processo {f.processo}"} if f.processo else {}),
        }).execute().data[0]["id"]
        sb.table("timeline_processual").insert({
            "event_id": evento["id"], "tipo_marco": f.tipo_marco, "data_marco": f.data, "trecho_literal": sem_cpf(f.trecho)[:MAX_TRECHO],
            "url_documento": f.url, "evidencia_id": ev, "confianca": None, "empresa_id": empresa_id}).execute()
        saida.append(resumo(evento, f.tipo, f.data, f.trecho, ev))
    return saida


def resumo(evento: dict, tipo: str, data: Optional[str], trecho: str, evidencia_id: Optional[str]) -> dict:
    """Formato único de totais.novidades, lido pelos indicadores da carteira."""
    return {"event_id": evento["id"], "id_evento": evento["id_evento"], "tipo": tipo, "data": data,
            "trecho": sem_cpf(trecho)[:200], "evidencia_id": evidencia_id, "status_editorial": evento.get("status_editorial")}


def vincular_mesmo_processo(sb, empresa_id: str, event_id: str, processo: Optional[str], so_o_primeiro: bool = False) -> int:
    """Evento novo sobre processo que já tem outros eventos: cria a relação, sem mexer em nenhum dos dois.

    `so_o_primeiro` liga ao evento mais antigo do processo, que serve de âncora do dossiê: processo com centenas de
    atos (projeto de lei) não vira uma relação de todos com todos."""
    if not processo or not processo.strip():
        return 0
    r = (sb.table("events").select("id").eq("empresa_id", empresa_id).eq("processo", processo.strip())
         .order("created_at").limit(PAGINA).execute())
    n = 0
    for x in r.data or []:
        if x["id"] == event_id:
            continue
        sb.table("eventos_relacionados").upsert({
            "event_origem_id": event_id, "event_relacionado_id": x["id"], "criterio_vinculo": "mesmo_processo",
            "status_relacao": "observado_automatico_requer_revisao", "confianca": None, "evidencia_id": None,
            "empresa_id": empresa_id}, on_conflict="event_origem_id,event_relacionado_id,criterio_vinculo").execute()
        n += 1
        if so_o_primeiro:
            break
    return n
