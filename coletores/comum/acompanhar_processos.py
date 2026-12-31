"""Acompanhamento contínuo de processos: o que cada processo já ligado a um dossiê publicou de novo no Diário de Justiça Eletrônico Nacional.

Não é fonte nova de pauta: só lê os processos que uma pessoa mandou acompanhar (public.processos_acompanhados), e cada publicação entra no MESMO
evento, como evidência e marco da linha do tempo (novidades.registrar). Título, nota, status e texto não são tocados; não usa IA.
O DJEN é documento oficial, mas incompleto: em 31/12/2026 ele mostrava só a distribuição dos mandados de segurança das terras raras, dez dias
depois das liminares. Por isso leitura sem novidade NUNCA conta como conferência da situação atual: quem confirma são os autos.
Publicação anterior ao início do acompanhamento não entra. Barreira de acesso (inclusive a países) é registrada e não é contornada.
Desligado enquanto nenhuma carteira tiver acompanhamento.ativo; ligada sem a migração 20270125 ou sem a empresa cadastrada, falha para virar aviso (avisar_falhas.py).

    python acompanhar_processos.py                       rotina: sugere, lê e grava (RADAR_EMPRESA_ID)
    python acompanhar_processos.py --ver TJMG 2865143-21.2026.8.13.0000     mostra o que o DJEN tem, sem banco
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Callable, List

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acesso  # noqa: E402
import novidades  # noqa: E402

API = "https://comunicaapi.pje.jus.br/api/v1/comunicacao"
HOSTS = ("comunicaapi.pje.jus.br",)
POR_PAGINA, MAX_PAGINAS = 50, 10
MARCO = (("acordao", "julgamento"), ("sentenca", "julgamento"), ("decisao", "decisao"), ("liminar", "decisao"))


class FonteMudou(RuntimeError):
    """Respondeu fora do combinado: falhar é melhor que dizer que não há novidade."""


def _simples(t: str) -> str:
    return (t or "").casefold().translate(str.maketrans("áàâãäéêíóôõúüç", "aaaaaeeiooouuc"))


def texto_do_ato(bruto: str) -> str:
    """O corpo do ato, sem a tabela de partes e advogados: nome de pessoa não é o que se acompanha."""
    sopa = BeautifulSoup(bruto or "", "html.parser")
    for x in sopa(["table", "style", "script"]):
        x.decompose()
    return re.sub(r"\s+", " ", html.unescape(sopa.get_text(" ", strip=True))).strip()


def ler_djen(tribunal: str, processo: str, desde: str, ler: Callable[[str, dict], str]) -> List[novidades.Fato]:
    """Publicações do processo a partir de `desde`. Erro se a resposta vier incompleta ou de outro processo."""
    numero = re.sub(r"\D", "", processo)
    if len(numero) != 20:
        raise ValueError(f"número fora do padrão do CNJ: {processo}")
    itens, total = [], 0
    for pagina in range(1, MAX_PAGINAS + 1):
        d = json.loads(ler(API, {"siglaTribunal": tribunal, "numeroProcesso": numero, "itensPorPagina": POR_PAGINA, "pagina": pagina}))
        if not isinstance(d, dict) or d.get("status") != "success" or not isinstance(d.get("items"), list) or not isinstance(d.get("count"), int):
            raise FonteMudou("o DJEN respondeu em outro formato")
        itens, total = itens + d["items"], d["count"]
        if len(itens) >= total or not d["items"]:
            break
    if len(itens) < total:
        raise FonteMudou(f"o DJEN diz ter {total} publicações e entregou {len(itens)}")
    fatos = []
    for x in itens:
        if re.sub(r"\D", "", str(x.get("numero_processo") or "")) != numero:
            raise FonteMudou("o DJEN devolveu publicação de outro processo")
        data = str(x.get("data_disponibilizacao") or "")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data) or not x.get("hash"):
            raise FonteMudou("publicação do DJEN sem data ou sem identificação")
        cancelada = bool(x.get("data_cancelamento")) or x.get("ativo") is False
        if data < desde and not (cancelada and str(x.get("data_cancelamento") or "")[:10] >= desde):
            continue
        tipo = x.get("tipoDocumento") or x.get("tipoComunicacao") or "Publicação"
        aviso = f"PUBLICAÇÃO CANCELADA no DJEN{': ' + x['motivo_cancelamento'] if x.get('motivo_cancelamento') else ''}. " if cancelada else ""
        fatos.append(novidades.Fato(
            tipo="publicacao_judicial", data=data, url=x.get("link") if str(x.get("link") or "").startswith("https://") else None,
            trecho=f"{aviso}{tribunal}, {x.get('nomeOrgao') or 'órgão não informado'}, processo {processo}. {tipo}, disponibilizado em {data[8:]}/{data[5:7]}/{data[:4]}. {texto_do_ato(x.get('texto'))}"[:novidades.MAX_TRECHO],
            hash_documento=x["hash"], orgao=tribunal, tipo_oficial=tipo, identidade=f"djen|{x['hash']}|{'cancelada' if cancelada else 'ativa'}",
            tipo_marco="publicacao" if cancelada else next((m for t, m in MARCO if t in _simples(tipo)), "publicacao")))
    return sorted(fatos, key=lambda f: f.data)


def rodar(sb, empresa_id: str, ler: Callable[[str, dict], str], ambiente: str = "piloto") -> dict:
    sugeridos = sb.rpc("acompanhamento_sugerir", {"p_empresa": empresa_id}).execute().data or {}
    fila = sb.rpc("acompanhamento_a_ler", {"p_empresa": empresa_id}).execute().data or []
    totais = {"avaliacao": sugeridos, "lidos": 0, "novos": 0, "erros": 0, "falhas": [], "novidades": []}
    if not fila:
        return totais
    agora = datetime.now(timezone.utc)
    execucao = sb.table("execucoes").insert({
        "id_execucao": f"acompanhar-processos-{agora:%Y%m%dT%H%M%S}", "inicio": agora.isoformat(), "ambiente": ambiente, "versao_coletor": "acompanhar-processos-v1",
        "versao_score": {}, "status_final": "parcial", "empresa_id": empresa_id, "carteira_id": fila[0]["carteira_id"]}).execute().data[0]["id"]
    for p in fila:
        falha = None
        try:
            evento = sb.table("events").select("id, id_evento, data_evento, status_editorial, created_at").eq("empresa_id", empresa_id).eq("id", p["event_id"]).limit(1).execute().data[0]
            totais["novidades"] += novidades.registrar(sb, empresa_id, evento, ler_djen(p["orgao"], p["processo"], str(p["desde"])[:10], ler))
            totais["lidos"] += 1
        except Exception as e:  # noqa: BLE001 - um processo com erro não segura os outros
            falha = f"{type(e).__name__}: {str(e)[:200]}"
            totais["falhas"].append(f"{p['orgao']} {p['processo']}: {falha}")
        sb.rpc("acompanhamento_lido", {"p_id": p["id"], "p_falha": falha}).execute()
    totais.update(novos=len(totais["novidades"]), erros=len(totais["falhas"]))
    sb.table("execucoes").update({"fim": datetime.now(timezone.utc).isoformat(), "totais": totais,
                                  "status_final": "concluída" if not totais["falhas"] else "parcial" if totais["lidos"] else "falha"}).eq("id", execucao).execute()
    return totais


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--ver", nargs=2, metavar=("TRIBUNAL", "PROCESSO"))
    a = p.parse_args(argv)
    acessador = acesso.Acessador("DJEN", hosts_autorizados=HOSTS, aceitar="application/json")
    ler = lambda url, params: acessador.get(url, params=params).texto  # noqa: E731
    if a.ver:
        for f in ler_djen(a.ver[0], a.ver[1], "0000-00-00", ler):
            print(f"{f.data} [{f.tipo_marco}] {f.trecho[:300]}\n  {f.url}")
        return 0
    if not os.environ.get("RADAR_EMPRESA_ID"):
        print("::error::Acompanhamento de processos: empresa sem RADAR_EMPRESA_ID cadastrado; nada foi lido.")
        return 1        # ligada e sem ler nada é falha: vira aviso no Radar
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    try:
        t = rodar(sb, os.environ["RADAR_EMPRESA_ID"], ler, os.environ.get("AMBIENTE") or "piloto")
    except Exception as e:  # noqa: BLE001
        if "PGRST202" in str(e):
            print("::error::Acompanhamento de processos: rotina ligada, mas a migração 20270125 não está no banco.")
            return 1
        raise
    print(f"Acompanhamento de processos: {t['lidos']} lido(s), {t['novos']} publicação(ões) nova(s), {t['erros']} falha(s). Avaliação: {json.dumps(t['avaliacao'], ensure_ascii=False)}")
    for f in t["falhas"]:
        print(f"::warning::{f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
