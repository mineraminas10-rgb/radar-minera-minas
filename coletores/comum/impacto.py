"""Nota pelo impacto comprovado nas regras genéricas: o mesmo princípio de contexto.py, para qualquer fonte.

A regra que traz `pontuacao.impacto` só pontua quando o texto da fonte afirma o impacto. Os gatilhos e redutores dela viram
ajuste dessa nota (classe, valor, tipo de estrutura) e, sozinhos, valem zero. Três respostas:

    comprovado     o texto afirma o impacto: pontos do grau + ajustes, até `ajuste_maximo` para cima
    a_apurar       impacto citado com ressalva, ou causa sensível sem consequência descrita: zero, uma pessoa confere
    indeterminado  nada foi descrito: zero

Termos, graus, pontos, causas, negações e ressalvas vêm todos da regra da carteira. Fonte que só publica classe, valor ou
decisão, sem texto, nunca comprova impacto: a regra dela seleciona o fato e a nota fica zero.
"""
from __future__ import annotations

from typing import Any, List, Mapping

import relevancia

COMPROVADO, A_APURAR, INDETERMINADO = "comprovado", "a_apurar", "indeterminado"
CAMPOS = {"campos", "graus", "impactos", "causas", "negacoes", "ressalvas", "janela_negacao", "ajuste_maximo"}


def avaliar(cfg: dict, campos: Mapping[str, Any]) -> dict:
    textos = [{"texto": str(campos.get(c) or "").replace("_", " "), "origem": c} for c in cfg["campos"]]

    def procurar(grupos: dict, ressalvas: list) -> tuple:
        return relevancia._impactos_no_texto({"termos": grupos, "negacoes": cfg["negacoes"], "ressalvas": ressalvas,
                                              "janela_negacao": cfg["janela_negacao"]}, textos, tuple(grupos))
    comprovados, indicios = [], []
    for tipo, faixas in cfg["impactos"].items():
        for f in faixas:
            sim, talvez = procurar({tipo: f["termos"]}, cfg["ressalvas"])
            comprovados += [{**a, "grau": f["grau"]} for a in sim]
            indicios += [{**a, "motivo": "impacto_com_ressalva"} for a in talvez]
    indicios += [{**a, "motivo": "causa"} for a in procurar(cfg["causas"], [])[0]]     # "risco de rompimento" já é causa a conferir
    maior = max(comprovados, key=lambda a: cfg["graus"][a["grau"]], default=None)
    r = {"resultado": COMPROVADO if maior else A_APURAR if indicios else INDETERMINADO, "grau": maior and maior["grau"],
         "pontos": float(cfg["graus"][maior["grau"]]) if maior else 0.0}
    enxuto = [{k: a[k] for k in ("tipo", "termo", "origem", "trecho", "grau", "motivo") if k in a} for a in (comprovados or indicios)]
    return {**r, "provas" if maior else "indicios": enxuto[:10]}


def erros(cfg: Any, pontuacao: dict, campos: set) -> List[str]:
    onde = "pontuacao.impacto"
    if not isinstance(cfg, dict) or set(cfg) != CAMPOS:
        return [f"{onde}: precisa ter exatamente {sorted(CAMPOS)}"]
    saida = []
    if pontuacao.get("base") or pontuacao.get("pisos"):
        saida.append(f"{onde}: com ele, base é zero e não há pisos, porque só o impacto comprovado pontua")

    def textos(v, cam):
        if not isinstance(v, list) or not v or any(not isinstance(x, str) or not x.strip() for x in v):
            saida.append(f"{onde}.{cam}: lista de textos")
    textos(cfg["campos"], "campos")
    saida += [f"{onde}.campos: campo {c!r} não é lido na captura" for c in cfg["campos"] if c not in campos]
    textos(cfg["negacoes"], "negacoes")
    textos(cfg["ressalvas"], "ressalvas")
    for nome, topo in (("janela_negacao", 20), ("ajuste_maximo", 100)):
        if isinstance(cfg[nome], bool) or not isinstance(cfg[nome], int) or not 0 <= cfg[nome] <= topo:
            saida.append(f"{onde}.{nome}: inteiro de 0 a {topo}")
    graus = cfg["graus"]
    if not isinstance(graus, dict) or not graus or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 100 for v in graus.values()):
        return saida + [f"{onde}.graus: nome do grau e pontos de 1 a 100"]
    if not isinstance(cfg["impactos"], dict) or not cfg["impactos"] or set(cfg["impactos"]) - set(relevancia.TIPOS_DE_IMPACTO):
        return saida + [f"{onde}.impactos: um ou mais de {list(relevancia.TIPOS_DE_IMPACTO)}"]
    for tipo, faixas in cfg["impactos"].items():
        for i, f in enumerate(faixas):
            textos(f.get("termos"), f"impactos.{tipo}[{i}].termos")
            if f.get("grau") not in graus:
                saida.append(f"{onde}.impactos.{tipo}[{i}].grau: um de {list(graus)}")
    if not isinstance(cfg["causas"], dict):
        return saida + [f"{onde}.causas: nome da causa e termos"]
    for k, v in cfg["causas"].items():
        textos(v, f"causas.{k}")
    return saida
