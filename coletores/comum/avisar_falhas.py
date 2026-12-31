"""Leitura que falhou na rodada diária vira aviso no Radar; a leitura boa seguinte fecha o aviso.

Olha o resultado de cada tarefa da rodada no GitHub, porque a fonte que não responde pode derrubar a coleta antes de
ela gravar qualquer coisa no banco (foi o caso da ANM em 31/12/2026). Usa a tabela que já existe
(public.operacao_incidentes, tipo coleta_com_falha): um aviso aberto por leitura, a repetição só soma.
O alvo começa com "rodada:" e não é uma fonte cadastrada, então operacao_incidentes_conferir não o fecha sozinho.
Não coleta, não usa IA e não toca em fato, nota ou regra.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from typing import Dict, List, Optional

NOMES = {"direitos-minerarios": "ANM (direitos minerários)", "outorgas-agua": "Semad/Igam (outorgas de água)", "acidentes-ambientais": "Semad (acidentes ambientais)",
         "pautas-copam": "Copam (pautas da CMI)",
         "casos-prioritarios": "Casos prioritários e buscas (ANM, Semad e Copam)", "complementares": "Leituras complementares dos casos prioritários",
         "processos-acompanhados": "Processos acompanhados (Diário de Justiça)", "preparo": "Preparo da rodada (nenhuma fonte foi lida)"}
FALHOU = {"failure", "timed_out", "cancelled", "startup_failure"}
TIPO = "coleta_com_falha"


def resultados(jobs: List[dict], empresa: str) -> Dict[str, bool]:
    """{leitura: deu certo?} desta empresa. O que não rodou não aparece: nem abre nem fecha aviso."""
    saida: Dict[str, bool] = {}
    for j in jobs:
        nome, fim = j.get("name") or "", j.get("conclusion")
        coleta = re.match(r"coletar \(([^,)]+), ([^,)]+)", nome)
        if coleta and coleta[1] == empresa:
            leitura = coleta[2]
        elif nome == f"casos_prioritarios ({empresa})":
            leitura = "casos-prioritarios"
        elif nome == f"acompanhar_processos ({empresa})":
            leitura = "processos-acompanhados"
        elif nome in ("validar_cartas", "planejar"):
            leitura = "preparo"
        else:
            continue
        if fim == "success" or fim in FALHOU:
            saida[leitura] = saida.get(leitura, True) and fim == "success"
    return saida


def complementares(sb, empresa_id: str, desde: str) -> Optional[List[str]]:
    """Sites que não responderam na busca dos casos prioritários (ela avisa e segue). None: a busca não rodou agora."""
    r = (sb.table("execucoes").select("totais, inicio").eq("empresa_id", empresa_id).eq("versao_coletor", "casos-prioritarios-v1").gte("inicio", desde)
         .order("inicio", desc=True).limit(1).execute().data) or []
    if not r or r[0].get("totais") is None:
        return None
    return sorted({str(a).split(":")[0].strip() for a in r[0]["totais"].get("avisos") or []})


def processos_com_falha(sb, empresa_id: str) -> List[str]:
    """Processos em acompanhamento cuja última leitura falhou. A rotina segue com os outros e termina bem, então só o banco conta isto."""
    r = sb.table("processos_acompanhados").select("orgao, processo, falha").eq("empresa_id", empresa_id).eq("estado", "acompanhando").execute().data or []
    return sorted(f"{x['orgao']} {x['processo']}" for x in r if x.get("falha"))


def registrar(sb, empresa_id: str, leituras: Dict[str, bool], rodada: dict, sites: Optional[List[str]] = None, processos: Optional[List[str]] = None) -> dict:
    agora = datetime.now(timezone.utc).isoformat()
    leituras = dict(leituras)
    if sites is not None:
        leituras["complementares"] = not sites
    if processos:
        leituras["processos-acompanhados"] = False
    feito = {"abertos": [], "repetidos": [], "encerrados": []}
    for leitura, certo in sorted(leituras.items()):
        alvo = f"rodada:{leitura}"
        aberto = (sb.table("operacao_incidentes").select("id, ocorrencias, detalhe").eq("empresa_id", empresa_id).eq("tipo", TIPO).eq("alvo", alvo)
                  .is_("encerrado_em", "null").limit(1).execute().data)
        if certo:
            if aberto:
                sb.table("operacao_incidentes").update({"encerrado_em": agora, "prova_da_volta": {**rodada, "medida": "a leitura seguinte deu certo"}}).eq("id", aberto[0]["id"]).execute()
                feito["encerrados"].append(leitura)
            continue
        nome = NOMES.get(leitura, leitura) + (f": {', '.join(sites)}" if leitura == "complementares" and sites else "")
        if leitura == "processos-acompanhados" and processos:
            nome += f": {', '.join(processos[:3])}" + (f" e mais {len(processos) - 3}" if len(processos) > 3 else "")
        dados = {"resumo": nome, "detalhe": rodada, "visto_em": agora, "gravidade": "aviso" if leitura == "complementares" else "alta"}
        if aberto:
            if (aberto[0].get("detalhe") or {}).get("rodada") == rodada["rodada"]:   # repetir a conferência da mesma rodada não soma
                continue
            sb.table("operacao_incidentes").update({**dados, "ocorrencias": aberto[0]["ocorrencias"] + 1}).eq("id", aberto[0]["id"]).execute()
            feito["repetidos"].append(leitura)
        else:
            sb.table("operacao_incidentes").insert({**dados, "empresa_id": empresa_id, "tipo": TIPO, "alvo": alvo, "ocorrencias": 1, "aberto_em": agora}).execute()
            feito["abertos"].append(leitura)
    return feito


def _github(caminho: str) -> dict:
    req = urllib.request.Request(f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{caminho}",
                                 headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def main() -> int:
    empresa_id, run = os.environ.get("RADAR_EMPRESA_ID"), os.environ["GITHUB_RUN_ID"]
    if not empresa_id:
        print("[avisos] BLOQUEADO: RADAR_EMPRESA_ID não definido para esta empresa.")
        return 1
    execucao, jobs = _github(run), _github(f"{run}/jobs?per_page=100")["jobs"]
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    leituras = resultados(jobs, os.environ["RADAR_EMPRESA_NOME"])
    rodada = {"rodada": f"{run}.{execucao['run_attempt']}", "inicio": execucao["run_started_at"], "link": execucao["html_url"]}
    feito = registrar(sb, empresa_id, leituras, rodada, complementares(sb, empresa_id, execucao["run_started_at"]),
                      processos_com_falha(sb, empresa_id) if "processos-acompanhados" in leituras else None)
    print("[avisos] " + "; ".join(f"{k}: {', '.join(v) or 'nenhum'}" for k, v in feito.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
