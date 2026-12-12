"""M11 — coletor legislativo da ALMG (Diário do Legislativo), modo arquivo.

Lê PDFs do Diário já baixados, reconhece as proposições e os atos (apresentação, leitura, retirada de pauta,
convocação...) e monta um dossiê por proposição, com Diário, página e trecho literal de cada ato.

Nesta versão NÃO grava no Supabase, NÃO chama IA e NÃO baixa o Diário: a saída é um arquivo JSON.
A única rede possível é a consulta da ficha com --ficha online (uma requisição por proposição em foco).

Uso (homologação FI-20261212-02, PL 6.309/2026), a partir da raiz do repositório:
    python coletores/m11_legislativo_almg/main.py --pdfs <pasta dos PDFs> --diarios 2026-11-20,2026-12-04 \
        --proposicao PL-6309-2026 --ficha indisponivel --sem-banco --saida saida-1-ficha-fora.json
    python coletores/m11_legislativo_almg/main.py --pdfs <pasta dos PDFs> --diarios 2026-11-20,2026-12-04 \
        --proposicao PL-6309-2026 --ficha online --sem-banco --base saida-1-ficha-fora.json \
        --saida saida-2-ficha-de-volta.json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import platform
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Dict, List, Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(RAIZ, "coletores", "comum"))

import diario  # noqa: E402
import dossie  # noqa: E402
import ficha  # noqa: E402
import reconhecimento  # noqa: E402

VERSAO = "M11-0.1.0"
CARTA_PADRAO = os.path.join(RAIZ, "cartas", "base", "legislativo-almg.json")
ATOS_OBRIGATORIOS = ("atos_retirada_pauta", "atos_retirada_tramitacao", "termos_retirada_coletiva",
                     "termos_verbo_retirada", "atos_convocacao", "atos_ordem_pauta", "atos_parecer", "atos_leitura")


def carregar_carta(caminho: str) -> Dict:
    """Carta validada antes de coletar: se houver um problema, o coletor não roda."""
    from validar_cartas import SCHEMA, _conteudo  # mesmas regras de conteúdo das outras cartas

    with open(caminho, encoding="utf-8") as f:
        carta = json.load(f)
    erros: List[str] = []
    if carta.get("schema") != SCHEMA:
        erros.append(f"schema {carta.get('schema')!r} (esperado {SCHEMA!r})")
    if carta.get("tema") != "legislativo-almg":
        erros.append(f"tema {carta.get('tema')!r} (esperado 'legislativo-almg')")
    if "M11" not in (carta.get("alimenta_modulos") or []):
        erros.append("alimenta_modulos não inclui M11")
    atos = ((carta.get("modulos") or {}).get("M11") or {}).get("atos") or {}
    for k in ATOS_OBRIGATORIOS:
        if k not in atos:
            erros.append(f"modulos.M11.atos.{k} ausente")
    _conteudo("legislativo-almg.modulos.M11", (carta.get("modulos") or {}).get("M11") or {}, erros)
    if erros:
        raise SystemExit("[M11] carta inválida, nada foi coletado:\n  - " + "\n  - ".join(erros))
    return carta


def localizar_pdfs(pasta: str, datas: Optional[List[str]]) -> List[str]:
    if datas:
        caminhos = []
        for d in datas:
            c = os.path.join(pasta, f"L{d.replace('-', '')}.pdf")
            if not os.path.exists(c):
                raise SystemExit(f"[M11] Diário de {d} não encontrado: {c}")
            caminhos.append(c)
        return caminhos
    caminhos = sorted(glob.glob(os.path.join(pasta, "L*.pdf")))
    if not caminhos:
        raise SystemExit(f"[M11] nenhum PDF L<AAAAMMDD>.pdf em {pasta}")
    return caminhos


def run(pdfs: str, datas: Optional[List[str]], foco: Optional[List[str]], modo_ficha: str,
        saida: str, base: Optional[str] = None, carta_path: str = CARTA_PADRAO,
        ficha_pasta: Optional[str] = None) -> Dict:
    inicio = datetime.now(timezone.utc)
    execucao_id = str(uuid.uuid4())
    print(f"[M11] execução {execucao_id} — {VERSAO} — sem banco, sem IA")
    carta = carregar_carta(carta_path)
    atos_carta = carta["modulos"]["M11"]["atos"]
    print(f"[M11] carta {carta['tema']} {carta['versao']} ({carta['status']}): OK")

    dossies: Dict[str, Dict] = {}
    base_info = None
    if base:
        with open(base, encoding="utf-8") as f:
            anterior = json.load(f)
        dossies = dossie.de_saida_anterior(anterior)
        base_info = {"arquivo": os.path.basename(base), "execucao_id": anterior.get("execucao", {}).get("id"),
                     "dossies": len(dossies)}
        print(f"[M11] base: {base} ({len(dossies)} dossiês)")

    filtro = set(foco) if foco else None
    contadores: Counter = Counter()
    diarios_lidos = []
    for caminho in localizar_pdfs(pdfs, datas):
        d = diario.ler_pdf(caminho)
        atos, vinc = reconhecimento.reconhecer(d, atos_carta, filtro)
        antes = contadores["atos_novos"]
        dossie.acrescentar(dossies, d.data, d.arquivo, atos, vinc, contadores)
        print(f"[M11] Diário {d.data}: {d.paginas} páginas, {len(atos)} atos reconhecidos, "
              f"{contadores['atos_novos'] - antes} novos")
        diarios_lidos.append({"data": d.data, "arquivo": d.arquivo, "sha256": d.sha256, "paginas": d.paginas})
    dossie.fechar(dossies)

    # Ficha: só para as proposições em foco (evita uma requisição por proposição citada no Diário).
    for pid in (foco or []):
        if pid in dossies:
            p = reconhecimento.Proposicao(dossies[pid]["tipo"], dossies[pid]["numero"], dossies[pid]["ano"])
            dossies[pid]["ficha"] = ficha.consultar(p, modo_ficha, ficha_pasta)
            print(f"[M11] ficha {pid}: {dossies[pid]['ficha']['status']}")

    res = dossie.resumo(dossies, foco)
    fim = datetime.now(timezone.utc)
    saida_json = {
        "coletor": "M11", "versao": VERSAO,
        "carta": {"tema": carta["tema"], "versao": carta["versao"], "status": carta["status"]},
        "execucao": {
            "id": execucao_id, "inicio": inicio.isoformat(timespec="seconds"),
            "fim": fim.isoformat(timespec="seconds"), "gravacao": "somente arquivo (sem Supabase)",
            "ficha_modo": modo_ficha, "foco": foco or "todas", "base": base_info,
            "diarios": diarios_lidos, "atos_novos": contadores["atos_novos"],
            "atos_ja_existentes": contadores["atos_ja_existentes"],
            "python": platform.python_version(),
        },
        "resumo": res,
        "dossies": [dossies[k] for k in sorted(dossies)],
    }
    os.makedirs(os.path.dirname(os.path.abspath(saida)), exist_ok=True)
    with open(saida, "w", encoding="utf-8") as f:
        json.dump(saida_json, f, ensure_ascii=False, indent=2)
    for pid, r in res.items():
        print(f"[M11] {pid}: dossiês={r.get('dossies')} atos={r.get('atos')} retiradas={r.get('retiradas')} "
              f"{r.get('retiradas_paginas')} duplicados={r.get('duplicados')} ficha={r.get('ficha')}")
    print(f"[M11] saída: {saida}")
    return saida_json


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="M11 — coletor legislativo ALMG (modo arquivo)")
    ap.add_argument("--pdfs", required=True, help="pasta com os PDFs L<AAAAMMDD>.pdf")
    ap.add_argument("--diarios", help="datas AAAA-MM-DD separadas por vírgula (padrão: todos os PDFs da pasta)")
    ap.add_argument("--proposicao", help="ids em foco, ex.: PL-6309-2026 (vírgula para vários)")
    ap.add_argument("--ficha", default="indisponivel", choices=["indisponivel", "online", "arquivo"])
    ap.add_argument("--ficha-pasta", help="pasta com <id>.html, para --ficha arquivo")
    ap.add_argument("--base", help="saída anterior a completar (os atos repetidos não entram de novo)")
    ap.add_argument("--saida", required=True, help="arquivo JSON de saída")
    ap.add_argument("--carta", default=CARTA_PADRAO)
    ap.add_argument("--sem-banco", action="store_true",
                    help="obrigatório nesta versão: confirma que nada vai para o Supabase")
    a = ap.parse_args(argv)
    if not a.sem_banco:
        print("[M11] esta versão só grava em arquivo. Rode com --sem-banco.", file=sys.stderr)
        return 2
    datas = [x.strip() for x in a.diarios.split(",")] if a.diarios else None
    foco = [x.strip() for x in a.proposicao.split(",")] if a.proposicao else None
    run(a.pdfs, datas, foco, a.ficha, a.saida, a.base, a.carta, a.ficha_pasta)
    return 0


if __name__ == "__main__":
    sys.exit(main())
