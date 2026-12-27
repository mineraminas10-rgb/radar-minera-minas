"""Executa regras genéricas: uma captura, muitas regras. Sem IA.

Cada regra tem a própria execução (empresa + carteira) e o próprio resultado. A leitura da fonte acontece uma vez
por grupo; quem reaproveita a leitura aponta para a execução que a fez (totais.captura).

O que já existe não é alterado: evento de antes das regras não é tocado; evento criado por regra só recebe
evidência nova quando um campo vigiado muda (os campos, a nota e o status que o editor vê ficam como estão).
Falha de acesso marca a execução como falha e não grava contagem: ausência de leitura não é "zero registros".
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Dict, List, Optional
from urllib.parse import urlparse

import acesso
import adaptadores
import log_busca
import motor_regras
import novidades
import regra_execucao
import sessoes
from regras_config import Grupo, Regra

VERSAO_COLETOR = "regras-v0.1"
CAMPO_VIGIADO = "campos_vigiados"
MAX_TRECHO = 4000
CONTAGENS = ("novos", "atualizados", "identicos", "duplicatas_bloqueadas", "descartados")


class ErroExecucao(RuntimeError):
    pass


def hosts_da_fonte(regra: Regra) -> set:
    return {urlparse(str(regra.fonte.get(c) or "")).hostname for c in ("url_base", "url_secundaria")} - {None}


def hosts_do_adaptador(regra: Regra) -> set:
    """Servidores de arquivo do mesmo órgão, usados só quando a fonte da regra é desse órgão."""
    item = adaptadores.CATALOGO.get(regra.adaptador) or {}
    dominio = item.get("dominio")
    da_casa = dominio and any(h == dominio or h.endswith("." + dominio) for h in hosts_da_fonte(regra))
    return set(item.get("hosts") or []) if da_casa else set()


def conferir_endereco(regra: Regra) -> None:
    """A regra pode detalhar o endereço da fonte, nunca apontar para outro site."""
    captura = regra.config["captura"]
    for nome, url in (("captura.url", captura.get("url")), ("captura.expandir.url", (captura.get("expandir") or {}).get("url")),
                      *(("captura.mais_urls", u) for u in captura.get("mais_urls") or [])):
        if url and urlparse(url).hostname not in hosts_da_fonte(regra):
            raise ErroExecucao(f"{nome} aponta para {urlparse(url).hostname!r}, que não é o site da fonte "
                               f"{regra.fonte.get('nome')!r}; cadastre a fonte antes")


def bandas(regra: Regra) -> Dict[str, float]:
    return {letra: float(regra.carteira[f"banda_{letra.lower()}_min"]) for letra in ("A", "B", "C")}


def ler(grupo: Grupo, hoje: date, sessao=None, sink=None) -> adaptadores.Captura:
    for r in grupo.regras:
        conferir_endereco(r)
    p = grupo.principal
    acessador = acesso.Acessador("REGRAS", source_id=p.fonte["id"], sink=sink, session=sessao,
                                 hosts_autorizados=tuple(sorted(hosts_da_fonte(p) | hosts_do_adaptador(p))),
                                 aceitar=(adaptadores.CATALOGO.get(p.adaptador) or {}).get("aceitar"))
    return adaptadores.capturar(p.adaptador, p.config["captura"], p.fonte.get("url_base") or "", acessador, hoje)


def avaliar_registros(regra: Regra, captura: adaptadores.Captura, hoje: date) -> List[tuple]:
    """[(registro, avaliação)]. Registro repetido na mesma leitura sai como 'duplicata'."""
    vistos, saida = set(), []
    for reg in captura.registros:
        a = motor_regras.avaliar(regra.config, reg.campos, bandas(regra), hoje)
        if a.situacao == "selecionado":
            if a.id_evento in vistos:
                a = motor_regras.Avaliacao("duplicata", "repetido_na_mesma_leitura", a.id_evento)
            else:
                vistos.add(a.id_evento)
        saida.append((reg, a))
    return saida


# -- gravação ----------------------------------------------------------------------------------------------
def _criar_execucao(sb, regra: Regra, ambiente: str, id_manifesto: str, instante: datetime) -> str:
    return sb.table("execucoes").insert({
        "id_execucao": f"REGRA-{regra.chave}-v{regra.versao}-{instante.strftime('%Y%m%d-%H%M%S%f')}-{regra.carteira['id'][:8]}",
        "inicio": instante.isoformat(), "ambiente": ambiente, "versao_coletor": VERSAO_COLETOR,
        "versao_score": {regra.chave: regra.versao}, "status_final": "parcial", "config_manifest_id": id_manifesto,
        "empresa_id": regra.empresa["id"], "carteira_id": regra.carteira["id"]}).execute().data[0]["id"]


def _finalizar(sb, execucao_id: str, totais: dict, status: str, inicio: datetime) -> None:
    fim = datetime.now(timezone.utc)
    sb.table("execucoes").update({"fim": fim.isoformat(), "totais": totais, "status_final": status, "custo_estimado": 0,
                                  "tempo_total_segundos": int((fim - inicio).total_seconds())}).eq("id", execucao_id).execute()


def _documento(sb, regra: Regra, event_id: str, reg: adaptadores.Registro) -> str:
    emp = regra.empresa["id"]
    r = (sb.table("documentos").select("id").eq("empresa_id", emp).eq("url", reg.url_documento)
         .eq("hash_documento", reg.hash_documento).limit(1).execute())
    if r.data:  # a mesma página prova vários eventos; o banco aceita cada documento uma vez por empresa
        return r.data[0]["id"]
    return sb.table("documentos").insert({
        "event_id": event_id, "url": reg.url_documento, "hash_documento": reg.hash_documento, "status": "processado",
        "tipo": "registro_da_fonte", "orgao": regra.fonte.get("nome"), "empresa_id": emp}).execute().data[0]["id"]


def _evidencia(sb, regra: Regra, event_id: str, doc_id: str, campo: str, trecho: str, impressao: str) -> None:
    sb.table("evidencias").insert({
        "event_id": event_id, "documento_id": doc_id, "trecho_literal": trecho[:MAX_TRECHO], "campo_sustentado": campo,
        "hash_evidencia": impressao, "tipo_afirmacao": "fato", "metodo_extracao": f"regra:{regra.adaptador}",
        "data_hora_consulta": datetime.now(timezone.utc).isoformat(), "empresa_id": regra.empresa["id"]}).execute()


def _provar(sb, regra: Regra, event_id: str, reg, a: motor_regras.Avaliacao) -> None:
    doc = _documento(sb, regra, event_id, reg)
    _evidencia(sb, regra, event_id, doc, "registro_da_fonte", reg.trecho, reg.hash_documento)
    _evidencia(sb, regra, event_id, doc, CAMPO_VIGIADO,
               json.dumps(a.vigiados, ensure_ascii=False, sort_keys=True, default=str), a.hash_novidade)


def _acompanhar(sb, regra: Regra, ev: dict, reg, a: motor_regras.Avaliacao, mudancas: List[dict], hoje: date) -> str:
    """Evento que a regra já criou: acrescenta prova só quando um campo vigiado mudou desde a última leitura."""
    vistas = (sb.table("evidencias").select("hash_evidencia").eq("event_id", ev["id"])
              .eq("campo_sustentado", CAMPO_VIGIADO).order("created_at", desc=True).limit(1).execute())
    if vistas.data and vistas.data[0]["hash_evidencia"] == a.hash_novidade:
        return "identicos"
    _provar(sb, regra, ev["id"], reg, a)
    mudancas.append(novidades.resumo(ev, "campos_vigiados", hoje.isoformat(),
                                     json.dumps(a.vigiados, ensure_ascii=False, sort_keys=True, default=str), None))
    return "atualizados"


def _eventos_da_regra(sb, regra: Regra) -> Dict[str, dict]:
    """Eventos desta carteira criados por regra com este prefixo de identidade: {id_evento: evento}."""
    saida, inicio, prefixo = {}, 0, regra.config["identidade"]["prefixo"]
    while True:
        r = (sb.table("events").select("id, id_evento, status_editorial, regra_evento_id").eq("empresa_id", regra.empresa["id"])
             .eq("carteira_id", regra.carteira["id"]).like("id_evento", prefixo + "%").order("id_evento")
             .range(inicio, inicio + 999).execute())
        lote = r.data or []
        saida.update({e["id_evento"]: e for e in lote if e.get("regra_evento_id")})
        if len(lote) < 1000:
            return saida
        inicio += 1000


def _gravar_selecionado(sb, regra: Regra, execucao_id: str, reg, a: motor_regras.Avaliacao, mudancas: List[dict],
                        hoje: date) -> str:
    """Devolve a contagem em que o registro entra: novos, atualizados, identicos ou duplicatas_bloqueadas."""
    emp, cart = regra.empresa["id"], regra.carteira["id"]
    r = (sb.table("events").select("id, id_evento, status_editorial, carteira_id, regra_evento_id").eq("empresa_id", emp)
         .eq("id_evento", a.id_evento).limit(1).execute())
    if r.data:
        ev = r.data[0]
        if not ev.get("regra_evento_id"):
            return "identicos"          # anterior às regras: fica como está
        if ev.get("carteira_id") != cart:
            regra_execucao.vincular_carteiras(sb, ev["id"], [{"carteira_id": cart}])
            return "duplicatas_bloqueadas"
        return _acompanhar(sb, regra, ev, reg, a, mudancas, hoje)
    ids = {"regra_evento_id": regra.id, "regra_evento_versao": regra.versao}
    event_id = sb.table("events").insert({
        "id_evento": a.id_evento, "modulo": None, "execucao_criacao_id": execucao_id, "empresa_id": emp, "carteira_id": cart,
        "fonte_id": regra.fonte["id"], "hash_versao": a.hash_novidade, **a.campos_evento, **ids}).execute().data[0]["id"]
    _provar(sb, regra, event_id, reg, a)
    m = a.componentes
    sb.table("event_scores").insert({
        "event_id": event_id, "empresa_id": emp, "score_bruto": a.pontos, "score_normalizado": a.pontos,
        "prioridade": a.prioridade, "versao_score": f"REGRA-{regra.chave}-v{regra.versao}", "componentes": m,
        "gatilhos_aplicados": m["gatilhos"], "redutores_aplicados": m["redutores"],
        "teto_aplicado": min(m["tetos"].values(), default=None), "piso_aplicado": max(m["pisos"].values(), default=None),
        "estagio": "preliminar", "vigente": True, **ids}).execute()
    novidades.vincular_mesmo_processo(sb, emp, event_id, a.campos_evento.get("processo"), so_o_primeiro=True)
    return "novos"


def _aplicar(sb, regra: Regra, execucao_id: str, captura: adaptadores.Captura, hoje: date) -> dict:
    n = dict.fromkeys(CONTAGENS, 0)
    motivos: Dict[str, int] = {}
    pendencias, erros, mudancas, selecionados = [], [], [], 0
    avaliados = avaliar_registros(regra, captura, hoje)
    seguidos = _eventos_da_regra(sb, regra) if any(a.situacao == "descartado" and a.id_evento for _, a in avaliados) else {}
    for reg, a in avaliados:
        if a.situacao == "descartado" and a.id_evento in seguidos:
            # O registro saiu do filtro (a barragem voltou ao normal, o contrato foi encerrado): o evento já existe e a
            # mudança interessa. Registra como novidade; nota, status e campos do evento ficam como estão.
            a.vigiados, a.hash_novidade = motor_regras.vigiar(regra.config, reg.campos)
            try:
                n[_acompanhar(sb, regra, seguidos[a.id_evento], reg, a, mudancas, hoje)] += 1
            except Exception as e:  # noqa: BLE001
                erros.append({"id_evento": a.id_evento, "erro": f"{type(e).__name__}: {e}"[:300]})
        elif a.situacao == "descartado":
            n["descartados"] += 1
            motivos[a.motivo] = motivos.get(a.motivo, 0) + 1
        elif a.situacao == "duplicata":
            n["duplicatas_bloqueadas"] += 1
        elif a.situacao == "pendencia":
            pendencias.append({"id_evento": a.id_evento, "motivo": a.motivo})
        else:
            selecionados += 1
            try:
                n[_gravar_selecionado(sb, regra, execucao_id, reg, a, mudancas, hoje)] += 1
            except Exception as e:  # noqa: BLE001 - um registro com erro não impede os demais
                erros.append({"id_evento": a.id_evento, "erro": f"{type(e).__name__}: {e}"[:300]})
    sb.table("log_coleta").insert({
        "execucao_id": execucao_id, "source_id": regra.fonte["id"], "empresa_id": regra.empresa["id"],
        "brutos": len(captura.registros), "filtrados": selecionados, "analisados": sum(n.values()),
        "erros": len(erros), **n}).execute()
    return {**n, "brutos": len(captura.registros), "selecionados": selecionados, "descartes_por_motivo": motivos,
            "pendencias": pendencias, "erros": erros, "novidades": mudancas}


def _sessoes_anteriores(sb, regra: Regra) -> List[dict]:
    try:
        return sessoes.anteriores(sb, regra.empresa["id"], regra.carteira["id"], regra.chave)
    except Exception as e:  # noqa: BLE001 - sem o retrato anterior a leitura ainda vale; só não há comparação
        print(f"[regras] aviso: sessões anteriores não lidas ({e})")
        return []


def executar(sb, grupo: Grupo, ambiente: str, id_manifesto: str, hoje: date, sessao=None) -> List[dict]:
    """Lê uma vez e aplica cada regra do grupo. Um resultado por regra."""
    inicio = datetime.now(timezone.utc)
    execs = [(r, _criar_execucao(sb, r, ambiente, id_manifesto, inicio)) for r in grupo.regras]
    principal, exec_captura = execs[0]

    def sink(reg):
        try:
            log_busca.gravar(sb, reg, exec_captura, principal.fonte["id"], principal.empresa["id"])
        except Exception as e:  # noqa: BLE001 - o log não pode derrubar a leitura
            print(f"[regras] aviso: log_busca não gravado ({e})")

    base = {"captura": {"id": grupo.captura, "execucao": exec_captura}, "chamadas_ia": 0, "custo_estimado_reais": 0.0}
    saida = []
    try:
        captura = ler(grupo, hoje, sessao, sink)
    except Exception as e:  # noqa: BLE001 - a falha é registrada em cada regra que dependia da leitura
        falha = f"{type(e).__name__}: {e}"[:500]
        for r, eid in execs:
            extra = {"sessoes": sessoes.fonte_fora(_sessoes_anteriores(sb, r), falha)} if r.config.get("sessao") else {}
            _finalizar(sb, eid, {**base, "regra": {"id": r.id, "versao": r.versao}, "falha": falha, **extra}, "falha", inicio)
            saida.append({"regra": r.rotulo, "execucao_id": eid, "status": "falha", "falha": falha})
        return saida
    for r, eid in execs:
        totais = {**base, "regra": {"id": r.id, "versao": r.versao}, "leitura_completa": captura.completa,
                  "avisos": captura.avisos}
        try:
            totais.update(_aplicar(sb, r, eid, captura, hoje))
            if r.config.get("sessao"):
                totais["sessoes"] = sessoes.conferir(r.config["sessao"], [x.campos for x in captura.registros],
                                                     _sessoes_anteriores(sb, r), hoje, captura.completa)
            status = "parcial" if totais["erros"] or totais["pendencias"] or not captura.completa else "concluída"
        except Exception as e:  # noqa: BLE001 - a falha de uma regra não impede as outras
            totais["falha"], status = f"{type(e).__name__}: {e}"[:500], "falha"
        _finalizar(sb, eid, totais, status, inicio)
        saida.append({**totais, "regra": r.rotulo, "execucao_id": eid, "status": status})
    return saida


def simular(grupo: Grupo, hoje: date, sessao=None, captura: Optional[adaptadores.Captura] = None) -> List[dict]:
    """O que cada regra faria com a leitura de agora. Não escreve no banco."""
    captura = captura or ler(grupo, hoje, sessao)
    saida = []
    for r in grupo.regras:
        avs = [a for _, a in avaliar_registros(r, captura, hoje)]
        cont: Dict[str, int] = {}
        for a in avs:
            cont[a.situacao] = cont.get(a.situacao, 0) + 1
        saida.append({"regra": r.rotulo, "brutos": len(captura.registros), "leitura_completa": captura.completa,
                      "avisos": captura.avisos, "situacoes": cont,
                      "selecionados": [{"id_evento": a.id_evento, "titulo": a.campos_evento["titulo_fato"], "pontos": a.pontos,
                                        "prioridade": a.prioridade} for a in avs if a.situacao == "selecionado"],
                      "fora": [{"id_evento": a.id_evento, "motivo": a.motivo} for a in avs
                               if a.situacao not in ("selecionado",)][:200]})
    return saida
