"""Orquestrador central: empresas -> carteiras ativas -> regras habilitadas -> fontes autorizadas -> componente técnico.

Nada aqui conhece empresa, carteira, fonte ou regra: tudo vem do banco (regras_config.carregar). O caminho antigo
(cartas em arquivo, `coletor.py planejar/rodar`) continua existindo e é o padrão até a homologação.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import date
from typing import Callable, List, Optional

import execucao_generica
import regra_execucao
import regras_config
from registro_modulos import DIAS_SEMANA, MODULOS
from regras_config import Conjunto, Grupo

AQUI = os.path.dirname(os.path.abspath(__file__))
COLETORES = os.path.dirname(AQUI)


def conjunto_do_dia(sb, dia: date, empresas=None, incluir_status=()) -> Conjunto:
    c = regras_config.carregar(sb, empresas, incluir_status)
    c.regras = regras_config.do_dia(c.regras, DIAS_SEMANA[dia.weekday()])
    return c


def filtrar(c: Conjunto, grupos: List[Grupo], captura: Optional[str], regra: Optional[str]) -> List[Grupo]:
    if captura:
        grupos = [g for g in grupos if g.captura.startswith(captura)]
    if regra:
        grupos = [Grupo(g.captura, [r for r in g.regras if regra in (r.id, r.chave)]) for g in grupos]
        grupos = [g for g in grupos if g.regras]
    return grupos


def plano(c: Conjunto) -> dict:
    """Retrato do que rodaria: serve à matriz do workflow, à conferência humana e ao registro da rodada."""
    grupos = regras_config.agrupar(c.regras)
    return {
        "manifesto": regras_config.manifesto(c.regras)["id"],
        "capturas": [{"captura": g.captura[:16], "adaptador": g.principal.adaptador, "tipo": g.principal.tipo,
                      "fonte": g.principal.fonte.get("nome"), "regras": [r.rotulo for r in g.regras],
                      "timeout_minutos": max(r.config["execucao"]["timeout_minutos"] for r in g.regras)} for g in grupos],
        "invalidas": c.invalidas, "ignoradas": c.ignoradas, "avisos": c.avisos, "empresas_sem_regra": c.empresas_sem_regra}


def ambiente_da_regra(grupo: Grupo, id_manifesto: str, cartas: str) -> dict:
    p = grupo.principal
    return {"RADAR_CARTAS_DIR": cartas, "RADAR_EMPRESA_ID": p.empresa["id"], "RADAR_CARTEIRA_ID": p.carteira["id"],
            regra_execucao.VAR_ID: p.id, regra_execucao.VAR_VERSAO: str(p.versao),
            regra_execucao.VAR_MANIFESTO: id_manifesto, regra_execucao.VAR_PRESERVAR: "1",
            regra_execucao.VAR_ADICIONAIS: json.dumps(
                [{"id": r.id, "versao": r.versao, "carteira_id": r.carteira["id"]} for r in grupo.regras[1:]])}


def _rodar_modulo(grupo: Grupo, c: Conjunto, ambiente: str, id_manifesto: str, simular: bool, preparados: set,
                  linha_de_comando: Callable, chamar: Callable) -> dict:
    p = grupo.principal
    mod = MODULOS[p.adaptador]
    with tempfile.TemporaryDirectory(prefix="radar-regras-") as cartas:
        tema = regras_config.materializar(p, c.regras, cartas)
        with open(os.path.join(cartas, f"{tema}.json"), encoding="utf-8") as f:
            args = linha_de_comando(json.load(f), ambiente)
        env = {**os.environ, "PYTHONUNBUFFERED": "1", **ambiente_da_regra(grupo, id_manifesto, cartas)}
        passos = []
        if mod["preparar"] and p.adaptador not in preparados:  # o mesmo arquivo grande não é baixado duas vezes
            passos.append((mod["preparar"][1:], {**env, **mod["preparar_env"]}))
        passos.append(([mod.get("programa", "main.py")] + args, env))
        saida = {"regra": p.rotulo, "tambem": [r.rotulo for r in grupo.regras[1:]], "comandos": []}
        for cmd, env_passo in passos:
            saida["comandos"].append(f"{mod['pasta']}$ python {' '.join(cmd)}")
            print(f"[regras] {p.rotulo}: {saida['comandos'][-1]}", flush=True)
            if simular:
                continue
            r = chamar([sys.executable] + cmd, cwd=os.path.join(COLETORES, mod["pasta"]), env=env_passo)
            if r.returncode != 0:
                return {**saida, "status": "falha", "falha": f"o módulo terminou com código {r.returncode}"}
        preparados.add(p.adaptador)
        return {**saida, "status": "simulada" if simular else "concluída"}


def rodar(sb, dia: date, ambiente: str, linha_de_comando: Callable, empresas=None, captura: Optional[str] = None,
          regra: Optional[str] = None, simular: bool = False, incluir_status=(), sessao=None,
          chamar: Callable = subprocess.run) -> dict:
    """Roda as regras do dia. Falha de uma captura não impede as outras."""
    if incluir_status and not simular:
        raise RuntimeError("regra não homologada só pode ser simulada, nunca gravada")
    c = conjunto_do_dia(sb, dia, empresas, incluir_status)
    id_manifesto = regras_config.manifesto(c.regras)["id"]
    grupos = filtrar(c, regras_config.agrupar(c.regras), captura, regra)
    resultados, preparados = [], set()
    with tempfile.TemporaryDirectory(prefix="radar-captura-") as cache:
        anterior = os.environ.get("RADAR_CACHE_CAPTURA")
        os.environ["RADAR_CACHE_CAPTURA"] = anterior or cache
        try:
            for g in grupos:
                try:
                    if g.principal.tipo == "modulo":
                        resultados.append(_rodar_modulo(g, c, ambiente, id_manifesto, simular, preparados,
                                                        linha_de_comando, chamar))
                    elif simular:
                        resultados += [{**r, "status": "simulada"} for r in execucao_generica.simular(g, dia, sessao)]
                    else:
                        resultados += execucao_generica.executar(sb, g, ambiente, id_manifesto, dia, sessao)
                except Exception as e:  # noqa: BLE001
                    resultados += [{"regra": r.rotulo, "status": "falha", "falha": f"{type(e).__name__}: {e}"[:500]}
                                   for r in g.regras]
        finally:
            if anterior is None:
                os.environ.pop("RADAR_CACHE_CAPTURA", None)
    return {"manifesto": id_manifesto, "resultados": resultados, "invalidas": c.invalidas, "ignoradas": c.ignoradas,
            "avisos": c.avisos}
