"""Confere a régua geográfica de uma carteira contra os mapas oficiais, fora da produção.

    python validar_mapas.py --processos 830.123/2020 831.456/2021 --saida relatorio.json

Só lê os mapas que a régua cita e grava um relatório local. Não abre o banco, não cria evento, não pontua, não chama IA e
recusa rodar se houver credencial do Supabase no ambiente. Distância é parâmetro editorial: o relatório separa
sobreposição de proximidade e nunca afirma dano ou proibição.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List
from urllib.parse import urlparse

import acesso
import cruzamento_geografico as geo

REGUA_PADRAO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "cartas", "reguas", "crit-v2-0.json")
AVISO = ("Validação técnica da régua. Distâncias são parâmetros editoriais de monitoramento, não definição legal. "
         "Sobreposição e proximidade são leitura de mapa, não prova de impacto.")
MAX_PROCESSOS = 30


def exigir_isolamento(ambiente=os.environ) -> None:
    presentes = sorted(k for k in ambiente if k.startswith("SUPABASE_"))
    if presentes:
        raise SystemExit(f"recusado: esta validação roda sem acesso ao banco, e o ambiente tem {presentes}")


def configuracao(regua: dict) -> dict:
    cfg = (((regua["m9a"].get("relevancia") or {}).get("situacoes") or {}).get("impacto_potencial") or {}).get("cruzamento")
    if not cfg:
        raise SystemExit("a régua não pede cruzamento geográfico")
    erros = geo.erros(cfg)
    if erros:
        raise SystemExit("régua inválida: " + "; ".join(erros))
    return cfg


def hosts(cfg: dict) -> tuple:
    return tuple(sorted({urlparse(x["url"]).hostname for x in [cfg["area_do_processo"], *cfg["camadas"]]}))


def validar(regua: dict, processos: List[str], baixar) -> dict:
    cfg = configuracao(regua)
    cruz = geo.Cruzador(cfg, baixar)
    casos: List[dict] = []
    lidas: Dict[str, dict] = {}
    falhas: Dict[str, str] = {}
    for p in dict.fromkeys(processos):
        r = cruz.cruzar([p])
        por = {rel: [a for a in r["achados"] if (a["relacao"] == "proximidade") == (rel == "proximidade")] for rel in ("sobreposicao", "proximidade")}
        casos.append({"processo": p, "situacao": r["situacao"], **por, "area": r["area"], "falhas": r["falhas"]})
        lidas.update({c["chave"]: c for c in r["camadas_lidas"]})
        falhas.update({k: v for k, v in r["falhas"].items() if k != "area_do_processo"})
    ausentes = [c["chave"] for c in cfg["camadas"] if c["chave"] not in lidas]
    return {"aviso": AVISO, "versao_regra": regua.get("versao_regra"), "limitacoes": cfg.get("limitacoes") or [],
            "aprovada": not ausentes and all(c["area"] for c in casos), "camadas_lidas": list(lidas.values()),
            "camadas_nao_lidas": {c: falhas.get(c, "nenhum processo com área no mapa") for c in ausentes}, "casos": casos}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Valida a régua geográfica contra os mapas oficiais, sem banco.")
    ap.add_argument("--processos", nargs="+", required=True, help="processos minerários com área conhecida")
    ap.add_argument("--regua", default=REGUA_PADRAO)
    ap.add_argument("--saida", required=True)
    a = ap.parse_args(argv)
    exigir_isolamento()
    if len(a.processos) > MAX_PROCESSOS:
        raise SystemExit(f"no máximo {MAX_PROCESSOS} processos por validação")
    with open(a.regua, encoding="utf-8") as f:
        regua = json.load(f)
    acessador = acesso.Acessador("VALIDACAO_MAPAS", hosts_autorizados=hosts(configuracao(regua)))
    r = validar(regua, a.processos, lambda url, params: acessador.get(url, params, metodo_acesso="validacao_mapas").corpo)
    with open(a.saida, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    print(f"{len(r['camadas_lidas'])} camada(s) lida(s), {len(r['camadas_nao_lidas'])} sem leitura; relatório em {a.saida}")
    return 0 if r["aprovada"] else 1


if __name__ == "__main__":
    sys.exit(main())
