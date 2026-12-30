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
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional

import agenda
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


def filtrar(c: Conjunto, grupos: List[Grupo], captura: Optional[str], regra: Optional[str], adaptador: Optional[str] = None) -> List[Grupo]:
    if adaptador:
        grupos = [g for g in grupos if g.principal.adaptador == adaptador]
    if captura:
        grupos = [g for g in grupos if g.captura.startswith(captura) or g.leitura.startswith(captura)]
    if regra:
        grupos = [Grupo(g.captura, [r for r in g.regras if regra in (r.id, r.chave)], g.leitura) for g in grupos]
        grupos = [g for g in grupos if g.regras]
    return grupos


JANELA_EXECUCOES = timedelta(days=35)


def _ausente(e: Exception) -> bool:
    """A tabela ou função ainda não existe (migração pendente): o orquestrador segue sem ela."""
    t = str(e)
    return any(x in t for x in ("PGRST205", "PGRST202", "42P01", "42883", "does not exist", "Could not find"))


def execucoes_por_regra(sb, regras, agora: datetime) -> Dict[str, List[dict]]:
    """Execuções recentes de cada versão de regra, em qualquer situação."""
    saida: Dict[str, List[dict]] = {r.id: [] for r in regras}
    desde = (agora - JANELA_EXECUCOES).isoformat()
    for empresa in sorted({r.empresa["id"] for r in regras}):
        lidas = 0
        while True:
            lote = (sb.table("execucoes").select("id, inicio, status_final, totais").eq("empresa_id", empresa)
                    .gte("inicio", desde).order("id").range(lidas, lidas + regras_config.PAGINA - 1).execute().data) or []
            for ex in lote:
                for i in agenda.ids_da_execucao(ex) & set(saida):
                    saida[i].append(ex)
            lidas += len(lote)
            if len(lote) < regras_config.PAGINA:
                break
    return saida


def necessidades(sb, regras) -> dict:
    """Prioridade dos temas, carteiras abaixo da meta e temas com pouca cobertura. Muda a ordem da rodada; consulta a mais
    só na regra com horarios_reforco. Nunca muda filtro, nota nem o que conta como relevante."""
    temas: Dict[tuple, int] = {}
    abaixo, pouca = set(), set()
    try:
        for t in regras_config._todas(sb, "carteira_temas"):
            if t.get("situacao") == "ativo":
                temas[(t["carteira_id"], t["chave"])] = t["prioridade"]
        for c in sorted({r.carteira["id"] for r in regras}):
            ind = sb.rpc("carteira_indicadores", {"p_carteira": c}).execute().data or {}
            if ind.get("alertas") and {a["tipo"] for a in ind["alertas"]} & {"estoque_abaixo_da_meta", "producao_abaixo_da_meta"}:
                abaixo.add(c)
    except Exception as e:  # noqa: BLE001
        if not _ausente(e):
            print(f"[regras] aviso: prioridades editoriais não lidas ({type(e).__name__}: {e})"[:300], flush=True)
    for c in sorted({r.carteira["id"] for r in regras if r.config.get("temas")}):
        try:
            est = sb.rpc("carteira_estoque_elegivel", {"p_carteira": c}).execute().data or {}
            pouca |= {(c, t["chave"]) for t in est.get("buscar_mais") or []}
        except Exception as e:  # noqa: BLE001
            if _ausente(e):
                break
            print(f"[regras] aviso: cobertura dos temas não lida ({type(e).__name__}: {e})"[:300], flush=True)
    return {"temas": temas, "abaixo": abaixo, "pouca_cobertura": pouca}


def agendar(sb, c: Conjunto, agora: datetime, forcar: bool = False) -> tuple:
    """(regras da vez já ordenadas, decisões). Regra de filtro acompanha sempre; `forcar` ignora só o que já rodou."""
    coletoras = [r for r in c.regras if r.tipo != "filtro"]
    passadas = execucoes_por_regra(sb, coletoras, agora)
    nec = necessidades(sb, coletoras)
    decisoes, da_vez = [], []
    for r in coletoras:
        reforco = any((r.carteira["id"], t) in nec["pouca_cobertura"] for t in r.config.get("temas") or [])
        d = agenda.decidir(r.config["execucao"], agora, passadas[r.id], reforco)
        if forcar and d.motivo in ("ronda_ja_feita", "intervalo_minimo", "tentativas_esgotadas_nesta_ronda", "retomada_de_etapa", "aguarda_pessoa"):
            d = agenda.Decisao(True, "forcada_por_pessoa", d.atrasada, d.ultima)
        decisoes.append({"regra": r.rotulo, "regra_id": r.id, "tema_com_pouca_cobertura": reforco, **d.como_dict()})
        if d.rodar:
            temas = {k: p for (cart, k), p in nec["temas"].items() if cart == r.carteira["id"]}
            da_vez.append((agenda.ordem(r, d, temas, nec["abaixo"], reforco), r))
    da_vez.sort(key=lambda x: x[0])
    return [r for r in c.regras if r.tipo == "filtro"] + [r for _, r in da_vez], decisoes


def plano(c: Conjunto) -> dict:
    """Retrato do que rodaria: serve à matriz do workflow, à conferência humana e ao registro da rodada."""
    capturas: Dict[str, dict] = {}
    for g in regras_config.agrupar(c.regras):  # uma máquina por leitura da fonte, ainda que haja módulos com filtros diferentes
        item = capturas.setdefault(g.leitura, {
            "captura": g.leitura[:16], "adaptador": g.principal.adaptador, "tipo": g.principal.tipo,
            "fonte": g.principal.fonte.get("nome"), "regras": [], "timeout_minutos": 0})
        item["regras"] += [r.rotulo for r in g.regras]
        item["timeout_minutos"] = min(360, item["timeout_minutos"] + max(r.config["execucao"]["timeout_minutos"] for r in g.regras))
    return {
        "manifesto": regras_config.manifesto(c.regras)["id"], "capturas": list(capturas.values()),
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
          chamar: Callable = subprocess.run, agora: Optional[datetime] = None, forcar: bool = False,
          adaptador: Optional[str] = None) -> dict:
    """Roda as regras da vez. Falha de uma captura não impede as outras.

    Com `agora`, vale a agenda de cada regra (rondas, janela, intervalos): o que já foi lido na ronda não é lido de
    novo. Sem `agora` vale só o dia da semana. A simulação nunca consulta a agenda: serve para conferir a regra."""
    if incluir_status and not simular:
        raise RuntimeError("regra não homologada só pode ser simulada, nunca gravada")
    c = conjunto_do_dia(sb, dia, empresas, incluir_status)
    decisoes: List[dict] = []
    if agora is not None and not simular:
        c.regras, decisoes = agendar(sb, c, agora, forcar)
    id_manifesto = regras_config.manifesto(c.regras)["id"]
    grupos = filtrar(c, regras_config.agrupar(c.regras), captura, regra, adaptador)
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
                        resultados += [{"status": "simulada", **r} for r in execucao_generica.simular(g, dia, sessao)]
                    else:
                        resultados += execucao_generica.executar(sb, g, ambiente, id_manifesto, dia, sessao, agora, retomar=not forcar)
                except Exception as e:  # noqa: BLE001
                    resultados += [{"regra": r.rotulo, "status": "falha", "falha": f"{type(e).__name__}: {e}"[:500]}
                                   for r in g.regras]
        finally:
            if anterior is None:
                os.environ.pop("RADAR_CACHE_CAPTURA", None)
    return {"manifesto": id_manifesto, "resultados": resultados, "invalidas": c.invalidas, "ignoradas": c.ignoradas,
            "avisos": c.avisos, "agenda": decisoes}
