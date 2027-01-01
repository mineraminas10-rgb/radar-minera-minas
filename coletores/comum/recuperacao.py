"""Controle das cinco etapas de recuperação de uma fonte (regra R7 do Guia, demanda RAD-060). Sem banco e sem IA.

    1 origem_localizada      o endereço existe e pertence à fonte cadastrada
    2 original_obtido        a fonte entregou o arquivo ou a página
    3 conteudo_lido          o conteúdo abriu no formato combinado e trouxe registros
    4 identidade_conferida   cada registro diz qual é o ato (identidade, data e `recuperacao.conferir`)
    5 evidencia_preservada   documento, trecho e nota gravados no banco

As etapas 1 a 3 são da leitura, que é uma só para todas as regras do grupo; a 4 e a 5 são de cada regra.

O retrato fica em execucoes.totais.recuperacao (nenhuma tabela nova). Situação da recuperação:
    concluida            as cinco etapas terminaram
    retomar              falta algo que uma nova tentativa pode resolver; a agenda reabre a regra na mesma ronda
    precisa_de_pessoa    repetir não resolve: barreira de acesso, endereço que não existe, formato que mudou

Retomar é repetir só o que falta. O que a fonte já entregou fica em RADAR_ORIGINAIS_DIR até a recuperação terminar e
não é pedido de novo. Sem essa pasta (ou se ela se perdeu) o controle funciona igual, mas as etapas 1 a 3 voltam a
consultar a fonte. A retomada vale na mesma ronda: na ronda seguinte a leitura é nova, para não usar página velha.

Seção opcional da regra genérica, conferida em motor_regras.py:
  recuperacao   {"conferir": [cond],           o registro só vira evento se atender a todas (etapa 4)
                 "minimo_registros": 1}        menos que isso é "a busca voltou vazia", não é zero (etapa 3)
"""
from __future__ import annotations

import os
import re
import shutil
import time
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

import acesso
import agenda

ETAPAS = ("origem_localizada", "original_obtido", "conteudo_lido", "identidade_conferida", "evidencia_preservada")
ORIGEM, ORIGINAL, CONTEUDO, IDENTIDADE, EVIDENCIA = ETAPAS
CONCLUIDA, RETOMAR, PESSOA = "concluida", "retomar", "precisa_de_pessoa"
VAR_ORIGINAIS = "RADAR_ORIGINAIS_DIR"
GUARDAR_HORAS = 48
MAX_PENDENCIAS = 50
MAX_GRAVACAO = 5000
SEM_ENDERECO = (404, 410)


# -- pendências --------------------------------------------------------------------------------------------
def pendencia(etapa: str, motivo: str, retomavel: bool, url: Optional[str] = None, hash_: Optional[str] = None) -> dict:
    return {"etapa": etapa, "motivo": motivo[:300], "retomavel": retomavel, "url": url, "hash": hash_}


def da_falha(erro: Exception, url: Optional[str] = None, registro: Optional[dict] = None) -> dict:
    """Em que etapa a falha parou. `registro` é o acesso cujo conteúdo não pôde ser lido, quando houve um."""
    texto = f"{type(erro).__name__}: {erro}"
    if isinstance(erro, acesso.AcessoInterrompido):
        reg = erro.registro or {}
        sem_endereco = erro.resultado == "fora_da_rota" or reg.get("status_http") in SEM_ENDERECO
        return pendencia(ORIGEM if sem_endereco else ORIGINAL, texto,
                         not sem_endereco and not isinstance(erro, acesso.BarreiraDeAcesso), url or reg.get("url_original"))
    etapa = getattr(erro, "etapa", None)
    reg = registro or {}
    if etapa:                                    # configuração da regra: repetir não muda nada; fonte que não entregou: vale repetir
        return pendencia(etapa, texto, bool(getattr(erro, "retomavel", False)), url or reg.get("url_requisitada"), reg.get("hash"))
    return pendencia(CONTEUDO, texto, bool(reg), url or reg.get("url_requisitada"), reg.get("hash"))


def da_leitura(captura, minimo: Optional[int], ultimo_acesso: Optional[dict] = None) -> List[dict]:
    """Pendências de uma leitura que chegou ao fim: partes que não abriram, limite atingido, busca vazia."""
    saida = [da_falha(erro, url, reg) for url, erro, reg in captura.falhas]
    if not captura.completa and not saida:
        saida.append(pendencia(CONTEUDO, "leitura incompleta: " + "; ".join(captura.avisos[:3]), False))
    n = len(captura.registros)
    if minimo and n < minimo:
        reg = ultimo_acesso or {}
        saida.append(pendencia(CONTEUDO, f"a busca voltou com {n} registro(s); a regra espera pelo menos {minimo}", bool(reg),
                               reg.get("url_requisitada"), reg.get("hash")))
    return saida


def sem_repeticao(pendencias: List[dict], anterior: Optional[dict]) -> List[dict]:
    """O mesmo arquivo que falhou do mesmo jeito duas vezes não melhora na terceira: passa para uma pessoa."""
    antes = {(p["url"], p["hash"]) for p in (anterior or {}).get("pendencias") or [] if p["etapa"] == CONTEUDO and p.get("hash")}
    return [{**p, "retomavel": False, "motivo": (p["motivo"] + " (a fonte devolveu o mesmo conteúdo: conferir a leitura configurada na regra)")[:400]}
            if p["etapa"] == CONTEUDO and (p["url"], p["hash"]) in antes else p for p in pendencias]


# -- retrato -----------------------------------------------------------------------------------------------
def retrato(comum: dict, pendencias: List[dict], agora: datetime, anterior: Optional[dict] = None, parou: bool = False,
            gravacao_pendente: Iterable[str] = ()) -> dict:
    """Conteúdo de execucoes.totais.recuperacao.

    `comum` traz id, captura, referencia e inicio. `parou`: a pendência impediu as etapas seguintes. Etapa já concluída
    numa tentativa anterior da mesma recuperação mantém a data em que terminou."""
    anterior = anterior or {}
    mesma = anterior.get("id") == comum["id"]
    feitas = {e["etapa"]: e for e in anterior.get("etapas") or [] if e["situacao"] == CONCLUIDA} if mesma else {}
    tentativa = anterior.get("tentativa", 1) + 1 if mesma else 1
    com_falta = [p["etapa"] for p in pendencias]
    limite = min((ETAPAS.index(e) for e in com_falta), default=len(ETAPAS)) if parou else len(ETAPAS)
    etapas = []
    for i, nome in enumerate(ETAPAS):
        if i > limite:
            etapas.append({"etapa": nome, "situacao": "nao_iniciada"})
        elif nome in com_falta:
            etapas.append({"etapa": nome, "situacao": "falhou" if i == limite else "parcial", "em": agora.isoformat(), "tentativa": tentativa,
                           "pendencias": com_falta.count(nome)})
        else:
            etapas.append(feitas.get(nome) or {"etapa": nome, "situacao": CONCLUIDA, "em": agora.isoformat(), "tentativa": tentativa})
    situacao = CONCLUIDA if not pendencias else RETOMAR if any(p["retomavel"] for p in pendencias) else PESSOA
    saida = {**comum, "situacao": situacao, "tentativa": tentativa, "etapas": etapas,
             "etapa_pendente": next((e["etapa"] for e in etapas if e["situacao"] != CONCLUIDA), None),
             "pendencias": pendencias[:MAX_PENDENCIAS], "total_pendencias": len(pendencias),
             "gravacao_pendente": sorted(set(gravacao_pendente))[:MAX_GRAVACAO]}
    if anterior and not mesma and anterior.get("situacao") != CONCLUIDA:   # a leitura nova não apaga a lacuna da antiga
        saida["anterior_sem_conclusao"] = {k: anterior.get(k) for k in ("id", "referencia", "situacao", "etapa_pendente")}
    return saida


def da_execucao(ex: dict) -> dict:
    return (ex.get("totais") or {}).get("recuperacao") or {}


def anterior(sb, empresa_id: str, carteira_id: str, chave: str) -> Optional[dict]:
    """Retrato mais recente desta regra (qualquer versão)."""
    linhas = (sb.table("execucoes").select("id_execucao, totais, inicio").eq("empresa_id", empresa_id).eq("carteira_id", carteira_id)
              .like("id_execucao", f"REGRA-{chave}-v%").order("inicio", desc=True).limit(20).execute().data) or []
    da_regra = re.compile(rf"REGRA-{re.escape(chave)}-v\d+-")
    return next((da_execucao(x) for x in linhas if da_regra.match(str(x.get("id_execucao") or "")) and da_execucao(x)), None)


def para_retomar(ant: Optional[dict], captura: str, execucao: dict, hoje: date, agora: datetime) -> bool:
    """A recuperação parada é desta mesma leitura, do mesmo dia e da ronda que ainda está valendo?"""
    if not ant or ant.get("situacao") != RETOMAR or ant.get("captura") != captura or ant.get("referencia") != hoje.isoformat():
        return False
    ronda = agenda.inicio_da_ronda(execucao, agora)
    return ronda is None or datetime.fromisoformat(ant["inicio"]) >= ronda


def nova(captura: str, hoje: date, agora: datetime) -> dict:
    return {"id": f"{captura[:16]}-{agora.strftime('%Y%m%dT%H%M%S%f')}", "captura": captura, "referencia": hoje.isoformat(),
            "inicio": agora.isoformat()}


# -- originais guardados entre tentativas ---------------------------------------------------------------------
def _raiz() -> Optional[str]:
    return (os.environ.get(VAR_ORIGINAIS) or "").strip() or None


def pasta_dos_originais(id_: str) -> Optional[str]:
    raiz = _raiz()
    if not raiz:
        return None
    if not re.fullmatch(r"[\w-]+", id_):         # o id vem do banco: nunca pode sair da pasta
        raise ValueError(f"identificador de recuperação inválido: {id_!r}")
    return os.path.join(raiz, id_)


def limpar(id_: str) -> None:
    pasta = pasta_dos_originais(id_)
    if pasta:
        shutil.rmtree(pasta, ignore_errors=True)


def limpar_antigos(agora: Optional[float] = None) -> None:
    """Recuperação abandonada não ocupa disco para sempre. Só mexe em pastas com o nome que este módulo cria."""
    raiz = _raiz()
    if not raiz or not os.path.isdir(raiz):
        return
    for nome in os.listdir(raiz):
        pasta = os.path.join(raiz, nome)
        if (re.fullmatch(r"[0-9a-z]{1,16}-\d{8}T\d{12}", nome) and os.path.isdir(pasta) and not os.path.islink(pasta)
                and (agora or time.time()) - os.path.getmtime(pasta) > GUARDAR_HORAS * 3600):
            shutil.rmtree(pasta, ignore_errors=True)
