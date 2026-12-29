"""Quando cada regra deve rodar e em que ordem. Técnico: os valores vêm da regra (execucao) e do tema (carteira_temas).

    execucao.dias_semana              dias em que a regra roda (obrigatório)
    execucao.horarios                 ["09:00", "19:00"]: rondas do dia, em Brasília. Sem isto, uma vez por dia
    execucao.horarios_reforco         ["13:00"]: rondas a mais, só enquanto um tema da regra tem pouca cobertura na carteira
    execucao.janela                   {"inicio": "06:00", "fim": "22:00"}: fora dela não consulta a fonte
    execucao.intervalo_minimo_horas   não consulta de novo antes disso, mesmo com ronda aberta
    execucao.intervalo_maximo_horas   sem leitura concluída há mais tempo que isso, a regra está atrasada
    execucao.prioridade               1 (primeiro) a 5; padrão 3

Uma ronda conta como feita quando houve leitura concluída ou parcial desde o horário dela. Falha não conta, mas só há
MAX_TENTATIVAS por ronda: fonte fora do ar não gera consulta sem fim. Leitura que parou numa etapa que dá para retomar
(recuperacao.py) volta na mesma ronda, dentro do mesmo limite; a que espera uma pessoa só volta na ronda seguinte. Estoque ou produção abaixo da meta muda a ORDEM,
nunca cria consulta extra; busca a mais só existe na regra que escreveu horarios_reforco. O que é relevante não muda:
reforço lê a fonte mais vezes, com os mesmos filtros e a mesma nota. Não acessa rede nem banco.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from registro_modulos import DIAS_SEMANA

BRASILIA = timezone(timedelta(hours=-3))
MAX_TENTATIVAS = 3
PRIORIDADE_PADRAO = 3
CHAVES = {"horarios", "horarios_reforco", "janela", "intervalo_minimo_horas", "intervalo_maximo_horas", "prioridade"}
CONCLUIDAS = ("concluída", "parcial")
_RE_HORA = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _hora_ok(v: Any) -> bool:
    return isinstance(v, str) and bool(_RE_HORA.match(v))


def _inteiro(v: Any, minimo: int, maximo: int) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and minimo <= v <= maximo


def erros(ex: dict) -> List[str]:
    """Erros da parte de agenda de `execucao`. Chave ausente é aceita; chave presente precisa estar certa."""
    saida = []
    if "horarios" in ex:
        h = ex["horarios"]
        if not isinstance(h, list) or not h or not all(_hora_ok(x) for x in h) or h != sorted(set(h)):
            saida.append("execucao.horarios: lista de HH:MM em ordem crescente e sem repetição")
    if "horarios_reforco" in ex:
        h = ex["horarios_reforco"]
        if not isinstance(h, list) or not h or not all(_hora_ok(x) for x in h) or h != sorted(set(h)):
            saida.append("execucao.horarios_reforco: lista de HH:MM em ordem crescente e sem repetição")
    if "janela" in ex:
        j = ex["janela"]
        if not isinstance(j, dict) or set(j) != {"inicio", "fim"} or not _hora_ok(j["inicio"]) or not _hora_ok(j["fim"]) or j["inicio"] >= j["fim"]:
            saida.append("execucao.janela: inicio e fim em HH:MM, com inicio antes do fim")
    for k in ("intervalo_minimo_horas", "intervalo_maximo_horas"):
        if k in ex and not _inteiro(ex[k], 1, 8760):
            saida.append(f"execucao.{k}: inteiro entre 1 e 8760")
    if not saida and ex.get("intervalo_minimo_horas", 0) > ex.get("intervalo_maximo_horas", 8760):
        saida.append("execucao.intervalo_minimo_horas: maior que o intervalo máximo")
    if "prioridade" in ex and not _inteiro(ex["prioridade"], 1, 5):
        saida.append("execucao.prioridade: inteiro de 1 (primeiro) a 5")
    return saida


@dataclass
class Decisao:
    rodar: bool
    motivo: str                 # ronda_aberta | dia_sem_coleta | fora_da_janela | antes_da_primeira_ronda | ...
    atrasada: bool = False
    ultima: Optional[str] = None

    def como_dict(self) -> dict:
        return {"rodar": self.rodar, "motivo": self.motivo, "atrasada": self.atrasada, "ultima_leitura": self.ultima}


def _instante(v: Any) -> datetime:
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _no_dia(agora: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime.combine(agora.date(), time(h, m), BRASILIA)


def ids_da_execucao(ex: dict) -> set:
    """Regras servidas por uma execução: a principal e as que aproveitaram a mesma leitura."""
    t = ex.get("totais") or {}
    return {(t.get("regra") or {}).get("id")} | {r.get("id") for r in t.get("regras_adicionais") or []} - {None}


def _rondas_abertas(ex: dict, agora: datetime, reforco: bool = False) -> List[datetime]:
    horas = set(ex.get("horarios") or ["00:00"]) | set(ex.get("horarios_reforco") or [] if reforco else [])
    return [r for r in (_no_dia(agora, h) for h in sorted(horas)) if r <= agora]


def inicio_da_ronda(ex: dict, agora: datetime) -> Optional[datetime]:
    """Horário da ronda que está valendo, ou None antes da primeira do dia."""
    return max(_rondas_abertas(ex, agora.astimezone(BRASILIA)), default=None)


def decidir(ex: dict, agora: datetime, execucoes: Iterable[dict], reforco: bool = False) -> Decisao:
    """`ex` = execucao da regra; `execucoes` = linhas de execucoes desta regra (inicio, status_final, totais).
    `reforco`: algum tema da regra está com pouca cobertura; abre também as rondas de horarios_reforco."""
    agora = agora.astimezone(BRASILIA)
    feitas = sorted(((_instante(e["inicio"]), e.get("status_final"), (e.get("totais") or {}).get("recuperacao") or {}) for e in execucoes),
                    key=lambda x: x[0])
    boas = [i for i, s, _ in feitas if s in CONCLUIDAS]
    ultima = boas[-1] if boas else None
    maximo = ex.get("intervalo_maximo_horas")
    atrasada = bool(maximo) and (ultima is None or agora - ultima > timedelta(hours=maximo))

    def nao(motivo: str) -> Decisao:
        return Decisao(False, motivo, atrasada, ultima.isoformat() if ultima else None)

    if DIAS_SEMANA[agora.weekday()] not in ex["dias_semana"]:
        return nao("dia_sem_coleta")
    j = ex.get("janela")
    if j and not _no_dia(agora, j["inicio"]) <= agora <= _no_dia(agora, j["fim"]):
        return nao("fora_da_janela")
    abertas = _rondas_abertas(ex, agora, reforco)
    if not abertas:
        return nao("antes_da_primeira_ronda")
    nesta = [(s, r) for i, s, r in feitas if i >= abertas[-1]]
    situacao = nesta[-1][1].get("situacao") if nesta else None
    ja_feita = bool(ultima) and ultima >= abertas[-1]
    if ja_feita and situacao != "retomar":
        return nao("ronda_ja_feita")
    if situacao == "precisa_de_pessoa":     # repetir não resolve: não consulta de novo nesta ronda
        return nao("aguarda_pessoa")
    minimo = ex.get("intervalo_minimo_horas")
    so_gravar = ja_feita and nesta[-1][1].get("etapa_pendente") == "evidencia_preservada"
    if ultima and minimo and agora - ultima < timedelta(hours=minimo) and not so_gravar:
        return nao("intervalo_minimo")
    if (len(nesta) if ja_feita else sum(1 for s, _ in nesta if s not in CONCLUIDAS)) >= MAX_TENTATIVAS:
        return nao("tentativas_esgotadas_nesta_ronda")
    if situacao == "retomar":
        return Decisao(True, "retomada_de_etapa", atrasada, ultima.isoformat() if ultima else None)
    return Decisao(True, "ronda_aberta", atrasada, ultima.isoformat() if ultima else None)


def ordem(regra: Any, decisao: Decisao, temas: Dict[str, int], abaixo_da_meta: Iterable[str] = (), reforco: bool = False) -> tuple:
    """Chave de ordenação: atrasada, prioridade do tema, prioridade da regra, tema com pouca cobertura, carteira abaixo da meta, ordem.
    `temas`: {chave do tema: prioridade}; `abaixo_da_meta`: ids das carteiras com estoque ou produção abaixo da meta."""
    ex = regra.config.get("execucao") or {}
    do_tema = min([temas[t] for t in regra.config.get("temas") or [] if t in temas], default=PRIORIDADE_PADRAO)
    return (not decisao.atrasada, do_tema, ex.get("prioridade", PRIORIDADE_PADRAO), not reforco, regra.carteira["id"] not in set(abaixo_da_meta),
            ex.get("ordem", 100), regra.chave)
