"""Liga aos fatos de licenciamento os documentos que a Semad publica na página do processo: parecer, decisão, certificado e edital.

A lista da Semad traz só classe, município e decisão. O impacto está no parecer, e quem o marca é uma pessoa, na tela de prova
(20270120_prova_licenciamento.sql). Aqui o Radar só deixa o documento à mão: abre a página de cada fato em aberto que ainda não tem
documento, baixa o que está em /licenciamento/uploads/ para calcular a impressão digital e guarda o endereço. Não lê o conteúdo,
não dá nota, não usa IA e não altera fato. O estudo ambiental fica no site da empresa: a tela mostra o edital, que traz o endereço.
Desligado até a variável RADAR_DOCUMENTOS_LICENCA = ligada.

    python documentos_licenca.py --simular 47038 47046     lê as páginas e mostra o que guardaria, sem banco
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Callable, Dict, List, Tuple
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import acesso  # noqa: E402

SITE = "https://sistemas.meioambiente.mg.gov.br/licenciamento/site/"
UPLOADS = "/licenciamento/uploads/"
LICENCAS, AUDIENCIA = ("licenca_ambiental_mineracao", "licenca_pilha"), "audiencia_publica_licenciamento"
ABERTOS = ("novo", "em_apuracao")
MAX_FATOS, MAX_BYTES = 20, 60_000_000
# do nome do arquivo primeiro: na seção "Ofício de Indeferimento/Certificado de Licença" cabem os dois
TIPOS = (("publicacao_diario_oficial", r"publica[cç]|di[aá]rio oficial|\bdoe\b"), ("folha_de_decisao", r"papeleta|folha de decis"),
         ("parecer_tecnico", r"parecer"), ("oficio", r"of[ií]cio"), ("certificado_de_licenca", r"certificado|licen[cç]a"))


def tipo(nome: str, secao: str) -> str:
    for texto in (nome, secao.split("/")[0], secao):
        for t, padrao in TIPOS:
            if re.search(padrao, texto, re.I):
                return t
    return "outro_documento"


def documentos_da_pagina(html: str, base: str) -> List[Tuple[str, str]]:
    """[(url, tipo)] dos arquivos publicados na página do processo, sem repetir."""
    saida: Dict[str, str] = {}
    for a in BeautifulSoup(html, "html.parser").select("a[href]"):
        url = urljoin(base, a["href"])
        p = urlparse(url)
        if p.scheme != "https" or p.netloc != urlparse(SITE).netloc or not p.path.startswith(UPLOADS):
            continue
        tabela = a.find_parent("table")
        cabecalho = tabela.find("th") if tabela else None
        saida.setdefault(url, tipo(a.get_text(" ", strip=True), cabecalho.get_text(" ", strip=True) if cabecalho else ""))
    return list(saida.items())


def procurar(ler: Callable, tipo_evento: str, numero: str) -> List[dict]:
    """[{url, tipo, hash_documento}] do fato. `ler(url)` devolve a Resposta de acesso.py; barreira não é contornada."""
    if tipo_evento == AUDIENCIA:
        achados = [(f"{SITE}aguardando-solicitacao?id={numero}", "edital_audiencia_publica")]
    else:
        pagina = f"{SITE}view-externo?id={numero}"
        achados = documentos_da_pagina(ler(pagina).texto, pagina)
    return [{"url": u, "tipo": t, "hash_documento": ler(u).registro["hash"]} for u, t in achados]


def pendentes(sb, empresa_id: str) -> List[dict]:
    """Fatos de licenciamento em aberto, da empresa, sem nenhum documento além do registro da listagem."""
    evs = (sb.table("events").select("id, id_evento, tipo_evento").eq("empresa_id", empresa_id).in_("tipo_evento", [*LICENCAS, AUDIENCIA])
           .in_("status_editorial", list(ABERTOS)).order("created_at", desc=True).limit(200).execute().data) or []
    ids = [e["id"] for e in evs]
    com = {d["event_id"] for d in ((sb.table("documentos").select("event_id").eq("empresa_id", empresa_id).in_("event_id", ids)
                                    .neq("tipo", "registro_da_fonte").limit(1000).execute().data) or [])} if ids else set()
    return [{**e, "numero": m[1]} for e in evs if e["id"] not in com and (m := re.fullmatch(r"semad-(?:licenca|pilha|audiencia)-(\d+)", e["id_evento"]))][:MAX_FATOS]


def executar(sb, empresa_id: str, ler: Callable) -> dict:
    t = {"fatos": 0, "documentos": 0, "sem_documento": 0, "erros": []}
    for e in pendentes(sb, empresa_id):
        t["fatos"] += 1
        try:
            achados = procurar(ler, e["tipo_evento"], e["numero"])
        except acesso.BarreiraDeAcesso as erro:
            t["erros"].append(f"{e['id_evento']}: {erro}")
            break       # o site pediu para parar: a rodada para aqui
        except Exception as erro:       # noqa: BLE001 - um processo com defeito não segura os outros
            t["erros"].append(f"{e['id_evento']}: {type(erro).__name__}: {erro}")
            continue
        t["sem_documento"] += not achados
        for d in achados:
            existe = (sb.table("documentos").select("id").eq("empresa_id", empresa_id).eq("url", d["url"]).eq("hash_documento", d["hash_documento"]).limit(1).execute().data)
            if existe:
                continue
            sb.table("documentos").insert({**d, "event_id": e["id"], "empresa_id": empresa_id, "orgao": "Semad", "status": "processado"}).execute()
            t["documentos"] += 1
    return t


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--simular", nargs="+", metavar="ID", help="números de licença no site da Semad")
    a = p.parse_args()
    acessador = acesso.Acessador("M1", hosts_autorizados=(urlparse(SITE).netloc,))

    def ler(url: str):
        return acessador.get(url, max_bytes=MAX_BYTES)
    if a.simular:
        for n in a.simular:
            for d in procurar(ler, LICENCAS[0], n):
                print(n, d["tipo"], d["url"], d["hash_documento"][:12])
        return 0
    if os.environ.get("RADAR_DOCUMENTOS_LICENCA") != "ligada":
        print("Documentos de licenciamento: desligado.")
        return 0
    from supabase import create_client
    t = executar(create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"]), os.environ["RADAR_EMPRESA_ID"], ler)
    print(f"Documentos de licenciamento: {t['fatos']} fato(s) sem documento, {t['documentos']} documento(s) guardado(s), {t['sem_documento']} sem arquivo publicado, {len(t['erros'])} erro(s).")
    for e in t["erros"]:
        print(f"::warning::{e}")
    return 1 if t["erros"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
