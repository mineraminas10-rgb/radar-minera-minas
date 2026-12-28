"""Trechos literais que o Radar já guarda sobre um processo, de qualquer coletor da mesma empresa cliente. Só leitura.

Serve para o impacto comprovado não depender do texto do ato: um parecer, uma pauta ou um comunicado do mesmo processo
também é prova. Quem decide se usa, e quais tipos de afirmação valem, é a regra da carteira.
"""
from __future__ import annotations

from typing import List

LOTE = 200


def trechos(sb, empresa_id: str, processo: str, tipos_afirmacao: List[str]) -> List[dict]:
    """[{texto, origem, url}] dos eventos da empresa sobre exatamente este processo."""
    if not empresa_id:
        raise RuntimeError("trechos exige empresa_id (isolamento por empresa).")
    eventos = (sb.table("events").select("id, id_evento, processo, modulo").eq("empresa_id", empresa_id)
               .ilike("processo", f"%{processo}%").limit(LOTE).execute().data) or []
    # o campo pode trazer vários processos ("830.1/2020; 830.2/2020"): confere o número inteiro
    eventos = [e for e in eventos if processo in [p.strip() for p in str(e.get("processo") or "").split(";")]]
    saida = []
    for e in eventos:
        linhas = (sb.table("evidencias").select("trecho_literal, tipo_afirmacao, superseded, documentos(url, orgao, tipo)")
                  .eq("empresa_id", empresa_id).eq("event_id", e["id"]).limit(LOTE).execute().data) or []
        for l in linhas:
            if l.get("superseded") or l.get("tipo_afirmacao") not in tipos_afirmacao or not l.get("trecho_literal"):
                continue
            d = l.get("documentos") or {}
            nome = " ".join(x for x in (d.get("tipo"), d.get("orgao")) if x) or str(e.get("modulo") or "evento")
            saida.append({"texto": l["trecho_literal"], "origem": f"{nome} (evento {e['id_evento']})", "url": d.get("url")})
    return saida
