"""De onde vem a régua de criticidade de uma coleta.

Coleta por regra de carteira (RADAR_REGRA_ID definida): os parâmetros vêm INTEIROS da regra, em
modulos.<módulo>.criticidade.parametros. Regra sem eles não roda; valor de arquivo nunca entra no lugar.
Rodada diária pela carta-base: segue lendo o arquivo versionado de sempre, até as regras das carteiras serem ativadas.
"""
from __future__ import annotations

from typing import List

import cartas_config
import contexto
import criticidade
import empresas
import regra_execucao
import relevancia

SECOES = ("versao_parametros", "versao_regra", "niveis", "prioridade_derivada", "piso_selecao", "m9a", "m8", "selecao",
          "score_final", "empresas_grande_porte")


class ErroRegua(RuntimeError):
    pass


def erros(par) -> List[str]:
    """Erros de uma régua escrita dentro da regra da carteira."""
    if not isinstance(par, dict):
        return ["criticidade.parametros: precisa ser um objeto"]
    faltam = [s for s in SECOES if s not in par]
    if faltam:
        return [f"criticidade.parametros.{s}: ausente" for s in faltam]
    saida = []
    if not str(par["versao_regra"]).startswith("CRIT-") or par["versao_regra"] in criticidade.VERSOES_DE_ARQUIVO:
        saida.append(f"criticidade.parametros.versao_regra: versão CRIT própria da carteira (está {par['versao_regra']!r})")
    base = criticidade.carregar_parametros()
    for bloco in ("m9a", "m8"):
        exigidas = set(base[bloco]) - {"piso_empresa_grande_porte"} | ({"recorte_territorial"} if bloco == "m9a" else set())
        saida += [f"criticidade.parametros.{bloco}.{k}: ausente" for k in sorted(exigidas - set(par[bloco]))]
    if saida:
        return saida
    ufs = par["m9a"]["recorte_territorial"].get("ufs")
    if not isinstance(ufs, list) or not ufs or any(not isinstance(u, str) or len(u) != 2 for u in ufs):
        saida.append("criticidade.parametros.m9a.recorte_territorial.ufs: lista de siglas")
    if not isinstance(par["m9a"]["recorte_territorial"].get("municipios"), list):
        saida.append("criticidade.parametros.m9a.recorte_territorial.municipios: lista (vazia = todos)")
    return saida + ["criticidade.parametros." + e for e in [*relevancia.erros(par["m9a"].get("relevancia"), par), *contexto.erros(par["m9a"].get("contexto"), par)]]


def carregar(tema: str, modulo: str) -> dict:
    par = _carregar(tema, modulo)
    identidade = empresas.do_modulo(tema, modulo)
    return {**par, "identidade_empresas": identidade} if identidade else par


def _carregar(tema: str, modulo: str) -> dict:
    if not regra_execucao.regra_atual():
        return criticidade.carregar_parametros()
    par = cartas_config.carregar(tema)["modulos"][modulo]["criticidade"].get("parametros")
    achados = erros(par)
    if achados:
        raise ErroRegua(f"a regra da carteira não traz a régua do {modulo}: " + "; ".join(achados[:5]))
    return par
