"""Executa regras genéricas: uma captura, muitas regras. Sem IA.

Cada regra tem a própria execução (empresa + carteira) e o próprio resultado. A leitura da fonte acontece uma vez
por grupo; quem reaproveita a leitura aponta para a execução que a fez (totais.captura).

O que já existe não é alterado: evento de antes das regras não é tocado; evento criado por regra só recebe
evidência nova quando um campo vigiado muda (os campos, a nota e o status que o editor vê ficam como estão).
Falha de acesso marca a execução como falha e não grava contagem: ausência de leitura não é "zero registros".

Cada execução registra em qual das cinco etapas parou (recuperacao.py). A tentativa seguinte, na mesma ronda, usa o que
a fonte já entregou e completa só o que falta.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Dict, List, Optional
from urllib.parse import urlparse

import acesso
import adaptadores
import dados_pessoais
import log_busca
import motor_regras
import novidades
import recuperacao
import regra_execucao
import reavaliacao_pos_ia
import sessoes
from regras_config import Grupo, Regra

VERSAO_COLETOR = "regras-v0.1"
CAMPO_VIGIADO = "campos_vigiados"
MAX_TRECHO = 4000
MAX_PROVA = 60000      # a prova dos campos da régua não pode ser cortada: ato do Diário Oficial passa fácil de 4 mil letras
CONTAGENS = ("novos", "atualizados", "identicos", "duplicatas_bloqueadas", "descartados")


class ErroExecucao(RuntimeError):
    etapa = recuperacao.ORIGEM      # endereço configurado fora da fonte cadastrada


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


def criar_acessador(grupo: Grupo, sessao=None, sink=None, originais: Optional[str] = None) -> acesso.Acessador:
    p = grupo.principal
    return acesso.Acessador("REGRAS", source_id=p.fonte["id"], sink=sink, session=sessao,
                            hosts_autorizados=tuple(sorted(hosts_da_fonte(p) | hosts_do_adaptador(p))),
                            aceitar=(adaptadores.CATALOGO.get(p.adaptador) or {}).get("aceitar"), originais_dir=originais)


def ler(grupo: Grupo, hoje: date, acessador: acesso.Acessador) -> adaptadores.Captura:
    for r in grupo.regras:
        conferir_endereco(r)
    p = grupo.principal
    return adaptadores.capturar(p.adaptador, p.config["captura"], p.fonte.get("url_base") or "", acessador, hoje)


def avaliar_registros(regra: Regra, captura: adaptadores.Captura, hoje: date) -> List[tuple]:
    """[(registro, avaliação)]. Registro repetido na mesma leitura sai como 'duplicata'."""
    if regra.config.get("agrupar") is not None:
        return _avaliar_grupos(regra, captura, hoje)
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


@dataclass
class RegistroAgrupado(adaptadores.Registro):
    membros: List[adaptadores.Registro] = field(default_factory=list)


def _agrupado(primeiro: adaptadores.Registro, campos: dict, membros: list) -> RegistroAgrupado:
    return RegistroAgrupado(campos, primeiro.url_documento, primeiro.hash_documento, "", membros)


def _avaliar_grupos(regra: Regra, captura: adaptadores.Captura, hoje: date) -> List[tuple]:
    """Um evento por identidade. O primeiro registro do grupo leva a avaliação do conjunto; os demais saem 'agrupado'.

    Registro fora do filtro não fala pelo grupo: perde a identidade. Se nenhum registro do grupo passa mais no filtro,
    um deles leva o conjunto zerado, para que o evento já criado registre a mudança."""
    cfg, faixas = regra.config, bandas(regra)
    avaliados = [(reg, motor_regras.avaliar(cfg, reg.campos, faixas, hoje)) for reg in captura.registros]
    grupos: Dict[str, List[int]] = {}
    for i, (_, a) in enumerate(avaliados):
        if a.id_evento:
            grupos.setdefault(a.id_evento, []).append(i)
    for ide, indices in grupos.items():
        dentro = [i for i in indices if avaliados[i][1].situacao == "selecionado"]
        for i in indices:
            if avaliados[i][1].situacao == "descartado":
                avaliados[i][1].id_evento = None
        if dentro:
            membros = [avaliados[i][0] for i in dentro]
            campos, ilegivel = motor_regras.combinar(cfg, [m.campos for m in membros])
            motivo = "leitura_incompleta" if not captura.completa else f"soma_ilegivel:{ilegivel}" if ilegivel else None
            a = motor_regras.Avaliacao("pendencia", motivo, ide) if motivo else motor_regras.montar(cfg, ide, campos, faixas)
            for i in dentro[1:]:
                avaliados[i] = (avaliados[i][0], motor_regras.Avaliacao("agrupado", "somado_ao_grupo", ide))
            avaliados[dentro[0]] = (_agrupado(membros[0], campos, membros), a)
        elif captura.completa and all(avaliados[i][1].situacao == "descartado" for i in indices):
            reg, a = avaliados[indices[0]]
            a.id_evento = ide
            avaliados[indices[0]] = (_agrupado(reg, motor_regras.combinar(cfg, [])[0], []), a)
    return avaliados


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
    limite = MAX_PROVA if campo == reavaliacao_pos_ia.CAMPO_PROVA else MAX_TRECHO
    sb.table("evidencias").insert({
        "event_id": event_id, "documento_id": doc_id, "trecho_literal": trecho[:limite], "campo_sustentado": campo,
        "hash_evidencia": impressao, "tipo_afirmacao": "fato", "metodo_extracao": f"regra:{regra.adaptador}",
        "data_hora_consulta": datetime.now(timezone.utc).isoformat(), "empresa_id": regra.empresa["id"]}).execute()


def _trechos(regra: Regra, membros: List[adaptadores.Registro]) -> List[tuple]:
    """[(registro, trecho)]: os registros do grupo em blocos por documento, sem cortar registro no meio."""
    saida: List[list] = []
    for m in membros:
        igual = saida and (saida[-1][0].url_documento, saida[-1][0].hash_documento) == (m.url_documento, m.hash_documento)
        trecho = sem_cpf(m.trecho, regra, m.campos)
        if igual and len(saida[-1][1]) + 1 + len(trecho) <= MAX_TRECHO:
            saida[-1][1] += "\n" + trecho
        else:
            saida.append([m, trecho])
    return [tuple(x) for x in saida]


def sem_cpf(texto: str, regra: Regra, campos: dict) -> str:
    """Esconde CPF completo no trecho guardado como prova. Sem pontuação, só o campo de documento da regra é reconhecido:
    onze dígitos soltos podem ser número de processo."""
    texto = dados_pessoais.sem_cpf(texto)
    documento = str(campos.get((regra.config["evento"].get("mapa") or {}).get("cnpj")) or "").strip()
    if re.fullmatch(r"\d{11}", documento):
        texto = re.sub(rf"(?<!\d){documento}(?!\d)", f"***{documento[3:9]}**", texto)
    return texto


def _provar(sb, regra: Regra, event_id: str, reg, a: motor_regras.Avaliacao, ja_gravadas: frozenset = frozenset()) -> None:
    """`ja_gravadas`: {(campo, hash)} das evidências que uma tentativa interrompida chegou a gravar."""
    doc = _documento(sb, regra, event_id, reg)
    if isinstance(reg, RegistroAgrupado):
        for m, trecho in _trechos(regra, reg.membros):
            impressao = hashlib.sha256(trecho.encode("utf-8")).hexdigest()
            if ("registro_da_fonte", impressao) not in ja_gravadas:
                _evidencia(sb, regra, event_id, _documento(sb, regra, event_id, m), "registro_da_fonte", trecho, impressao)
    elif ("registro_da_fonte", reg.hash_documento) not in ja_gravadas:
        _evidencia(sb, regra, event_id, doc, "registro_da_fonte", sem_cpf(reg.trecho, regra, reg.campos), reg.hash_documento)
    # Prova estruturada dos campos da régua, somente de registro individual já lido.
    # Não há reconsulta, pontuação nova ou texto de IA. Não gravar payload truncado nem desmascarar CPF.
    if not isinstance(reg, RegistroAgrupado) and not regra.config.get("agrupar") and not (regra.config.get("captura") or {}).get("expandir"):
        if (regra.config.get("pontuacao") or {}).get("impacto"):
            prova = reavaliacao_pos_ia.prova_campos(regra.config, regra.id, regra.versao,
                                                  reg.campos, a.id_evento, reg.hash_documento)
            trecho = json.dumps(prova, ensure_ascii=False, sort_keys=True, default=str)
            if len(trecho) <= MAX_PROVA and sem_cpf(trecho, regra, reg.campos) == trecho:
                impressao = hashlib.sha256(trecho.encode("utf-8")).hexdigest()
                campo = reavaliacao_pos_ia.CAMPO_PROVA
                if (campo, impressao) not in ja_gravadas:
                    _evidencia(sb, regra, event_id, doc, campo, trecho, impressao)
    if (CAMPO_VIGIADO, a.hash_novidade) not in ja_gravadas:
        _evidencia(sb, regra, event_id, doc, CAMPO_VIGIADO,
                   sem_cpf(json.dumps(a.vigiados, ensure_ascii=False, sort_keys=True, default=str), regra, reg.campos), a.hash_novidade)


def _acompanhar(sb, regra: Regra, ev: dict, reg, a: motor_regras.Avaliacao, mudancas: List[dict], hoje: date,
                ja_gravadas: frozenset = frozenset()) -> str:
    """Evento que a regra já criou: acrescenta prova só quando um campo vigiado mudou desde a última leitura."""
    vistas = (sb.table("evidencias").select("hash_evidencia").eq("event_id", ev["id"])
              .eq("campo_sustentado", CAMPO_VIGIADO).order("created_at", desc=True).limit(1).execute())
    if vistas.data and vistas.data[0]["hash_evidencia"] == a.hash_novidade:
        return "identicos"
    _provar(sb, regra, ev["id"], reg, a, ja_gravadas)
    mudancas.append(novidades.resumo(ev, "campos_vigiados", hoje.isoformat(),
                                     sem_cpf(json.dumps(a.vigiados, ensure_ascii=False, sort_keys=True, default=str), regra, reg.campos), None))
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


def _pontuar(sb, regra: Regra, event_id: str, a: motor_regras.Avaliacao) -> None:
    m = a.componentes
    sb.table("event_scores").insert({
        "event_id": event_id, "empresa_id": regra.empresa["id"], "score_bruto": a.pontos, "score_normalizado": a.pontos,
        "prioridade": a.prioridade, "versao_score": f"REGRA-{regra.chave}-v{regra.versao}", "componentes": m,
        "gatilhos_aplicados": m["gatilhos"], "redutores_aplicados": m["redutores"],
        "teto_aplicado": min(m["tetos"].values(), default=None), "piso_aplicado": max(m["pisos"].values(), default=None),
        "estagio": "preliminar", "vigente": True, "regra_evento_id": regra.id, "regra_evento_versao": regra.versao}).execute()


def _com_nota(sb, event_id: str) -> bool:
    return bool(sb.table("event_scores").select("id").eq("event_id", event_id).limit(1).execute().data)


def _completar(sb, regra: Regra, ev: dict, reg, a: motor_regras.Avaliacao, mudancas: List[dict], hoje: date) -> str:
    """Evento cuja gravação parou no meio: acrescenta só a prova, a nota ou o vínculo que faltou."""
    provas = frozenset((e["campo_sustentado"], e["hash_evidencia"]) for e in (
        sb.table("evidencias").select("campo_sustentado, hash_evidencia").eq("event_id", ev["id"]).execute().data))
    com_nota = _com_nota(sb, ev["id"])
    novidades.vincular_mesmo_processo(sb, regra.empresa["id"], ev["id"], a.campos_evento.get("processo"), so_o_primeiro=True)
    if com_nota and any(campo == CAMPO_VIGIADO for campo, _ in provas):
        return _acompanhar(sb, regra, ev, reg, a, mudancas, hoje, provas)    # o evento estava inteiro: a falha foi numa atualização
    _provar(sb, regra, ev["id"], reg, a, provas)
    if not com_nota:
        _pontuar(sb, regra, ev["id"], a)
    return "novos"


def _gravar_selecionado(sb, regra: Regra, execucao_id: str, reg, a: motor_regras.Avaliacao, mudancas: List[dict],
                        hoje: date, incompleto: bool = False) -> str:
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
        if incompleto:
            return _completar(sb, regra, ev, reg, a, mudancas, hoje)
        return _acompanhar(sb, regra, ev, reg, a, mudancas, hoje)
    ids = {"regra_evento_id": regra.id, "regra_evento_versao": regra.versao}
    event_id = sb.table("events").insert({
        "id_evento": a.id_evento, "modulo": None, "execucao_criacao_id": execucao_id, "empresa_id": emp, "carteira_id": cart,
        "fonte_id": regra.fonte["id"], "hash_versao": a.hash_novidade, **a.campos_evento, **ids}).execute().data[0]["id"]
    _provar(sb, regra, event_id, reg, a)
    _pontuar(sb, regra, event_id, a)
    novidades.vincular_mesmo_processo(sb, emp, event_id, a.campos_evento.get("processo"), so_o_primeiro=True)
    return "novos"


def _aplicar(sb, regra: Regra, execucao_id: str, captura: adaptadores.Captura, hoje: date, incompletos: frozenset = frozenset()) -> dict:
    """`incompletos`: id_evento dos registros cuja gravação falhou antes e ainda não terminou."""
    n = dict.fromkeys(CONTAGENS, 0)
    motivos: Dict[str, int] = {}
    pendencias, erros, mudancas, selecionados, agrupados = [], [], [], 0, 0
    sem_nota = set()      # parou no meio e agora está fora do filtro: a regra não tem mais como dar a nota
    avaliados = avaliar_registros(regra, captura, hoje)
    seguidos = _eventos_da_regra(sb, regra) if any(a.situacao == "descartado" and a.id_evento for _, a in avaliados) else {}
    for reg, a in avaliados:
        if a.situacao == "descartado" and a.id_evento in seguidos:
            # O registro saiu do filtro (a barragem voltou ao normal, o contrato foi encerrado): o evento já existe e a
            # mudança interessa. Registra como novidade; nota, status e campos do evento ficam como estão.
            a.vigiados, a.hash_novidade = motor_regras.vigiar(regra.config, reg.campos)
            try:
                if a.id_evento in incompletos and not _com_nota(sb, seguidos[a.id_evento]["id"]):
                    sem_nota.add(a.id_evento)
                n[_acompanhar(sb, regra, seguidos[a.id_evento], reg, a, mudancas, hoje)] += 1
            except Exception as e:  # noqa: BLE001
                erros.append({"id_evento": a.id_evento, "erro": f"{type(e).__name__}: {e}"[:300]})
        elif a.situacao == "descartado":
            n["descartados"] += 1
            motivos[a.motivo] = motivos.get(a.motivo, 0) + 1
        elif a.situacao == "duplicata":
            n["duplicatas_bloqueadas"] += 1
        elif a.situacao == "agrupado":
            agrupados += 1
        elif a.situacao == "pendencia":
            pendencias.append({"id_evento": a.id_evento, "motivo": a.motivo})
        else:
            selecionados += 1
            try:
                n[_gravar_selecionado(sb, regra, execucao_id, reg, a, mudancas, hoje, a.id_evento in incompletos)] += 1
            except Exception as e:  # noqa: BLE001 - um registro com erro não impede os demais
                erros.append({"id_evento": a.id_evento, "erro": f"{type(e).__name__}: {e}"[:300]})
    lidos = {a.id_evento for _, a in avaliados}
    sb.table("log_coleta").insert({
        "execucao_id": execucao_id, "source_id": regra.fonte["id"], "empresa_id": regra.empresa["id"],
        "brutos": len(captura.registros), "filtrados": selecionados, "analisados": sum(n.values()) + agrupados,
        "erros": len(erros), **n}).execute()
    return {**n, "brutos": len(captura.registros), "selecionados": selecionados, "agrupados": agrupados,
            "descartes_por_motivo": motivos,
            "pendencias": pendencias, "erros": erros, "novidades": mudancas,
            "gravacao_pendente": sorted({e["id_evento"] for e in erros} | (set(incompletos) - lidos) | sem_nota)}


def _sessoes_anteriores(sb, regra: Regra) -> List[dict]:
    try:
        return sessoes.anteriores(sb, regra.empresa["id"], regra.carteira["id"], regra.chave)
    except Exception as e:  # noqa: BLE001 - sem o retrato anterior a leitura ainda vale; só não há comparação
        print(f"[regras] aviso: sessões anteriores não lidas ({e})")
        return []


def _recuperacao_anterior(sb, regra: Regra) -> Optional[dict]:
    try:
        return recuperacao.anterior(sb, regra.empresa["id"], regra.carteira["id"], regra.chave)
    except Exception as e:  # noqa: BLE001 - sem o retrato anterior a leitura recomeça da primeira etapa
        print(f"[regras] aviso: recuperação anterior não lida ({e})")
        return None


def _minimo(regra: Regra) -> Optional[int]:
    return (regra.config.get("recuperacao") or {}).get("minimo_registros")


def _pendencias_da_regra(aplicado: dict) -> List[dict]:
    """Etapas 4 e 5: o que ficou sem identidade e o que não terminou de gravar."""
    saida = [recuperacao.pendencia(recuperacao.IDENTIDADE, f"{p['id_evento'] or 'registro sem identidade'}: {p['motivo']}", False)
             for p in aplicado["pendencias"]]
    com_erro = {e["id_evento"] for e in aplicado["erros"]}
    saida += [recuperacao.pendencia(recuperacao.EVIDENCIA, f"{e['id_evento']}: {e['erro']}", True) for e in aplicado["erros"]]
    saida += [recuperacao.pendencia(recuperacao.EVIDENCIA, f"{i}: a gravação parou antes e o registro não voltou na leitura ou saiu do filtro", False)
              for i in aplicado["gravacao_pendente"] if i not in com_erro]
    return saida


def _pendencias_da_falha(e: Exception, acessador: acesso.Acessador) -> List[dict]:
    """Onde a leitura parou. O conteúdo que não abriu sai dos originais guardados; o resto fica para a próxima tentativa."""
    ultimo = acessador.registros[-1] if acessador.registros else None
    lido = ultimo if ultimo and ultimo["resultado"] == "ok" else None
    partes = getattr(e, "falhas", None) or [(None, e, lido)]
    for _, erro, reg in partes:
        if not isinstance(erro, acesso.AcessoInterrompido):
            acessador.descartar(reg)
    return [recuperacao.da_falha(erro, url, reg) for url, erro, reg in partes]


def executar(sb, grupo: Grupo, ambiente: str, id_manifesto: str, hoje: date, sessao=None, agora: Optional[datetime] = None,
             retomar: bool = True) -> List[dict]:
    """Lê uma vez e aplica cada regra do grupo. Um resultado por regra.

    Se a última tentativa desta leitura parou numa etapa que dá para retomar, continua dela; `retomar=False` lê tudo de novo."""
    inicio = datetime.now(timezone.utc)
    agora = agora or inicio
    antes = {r.id: _recuperacao_anterior(sb, r) for r in grupo.regras}
    parada = next((antes[r.id] for r in grupo.regras if retomar and recuperacao.para_retomar(
        antes[r.id], grupo.captura, r.config["execucao"], hoje, agora)), None)
    comum = ({k: parada[k] for k in ("id", "captura", "referencia", "inicio")} if parada
             else recuperacao.nova(grupo.captura, hoje, agora))
    recuperacao.limpar_antigos()
    execs = [(r, _criar_execucao(sb, r, ambiente, id_manifesto, inicio)) for r in grupo.regras]
    principal, exec_captura = execs[0]

    def sink(reg):
        try:
            log_busca.gravar(sb, reg, exec_captura, principal.fonte["id"], principal.empresa["id"])
        except Exception as e:  # noqa: BLE001 - o log não pode derrubar a leitura
            print(f"[regras] aviso: log_busca não gravado ({e})")

    base = {"captura": {"id": grupo.captura, "execucao": exec_captura}, "chamadas_ia": 0, "custo_estimado_reais": 0.0}
    saida = []
    acessador = criar_acessador(grupo, sessao, sink, recuperacao.pasta_dos_originais(comum["id"]))

    def retrato(regra: Regra, pendencias: List[dict], parou: bool, gravacao_pendente) -> dict:
        return {**recuperacao.retrato(comum, pendencias, agora, antes[regra.id], parou, gravacao_pendente),
                "pedidos_a_fonte": acessador.n, "originais_reaproveitados": acessador.reaproveitados}

    try:
        captura = ler(grupo, hoje, acessador)
    except Exception as e:  # noqa: BLE001 - a falha é registrada em cada regra que dependia da leitura
        falha = f"{type(e).__name__}: {e}"[:500]
        pendencias = recuperacao.sem_repeticao(_pendencias_da_falha(e, acessador), parada)
        for r, eid in execs:
            rec = retrato(r, pendencias, True, (antes[r.id] or {}).get("gravacao_pendente") or ())
            extra = {"sessoes": sessoes.fonte_fora(_sessoes_anteriores(sb, r), falha)} if r.config.get("sessao") else {}
            _finalizar(sb, eid, {**base, "regra": {"id": r.id, "versao": r.versao}, "falha": falha, **extra, "recuperacao": rec}, "falha", inicio)
            saida.append({"regra": r.rotulo, "execucao_id": eid, "status": "falha", "falha": falha, "recuperacao": rec})
        return saida
    for _, _, reg in captura.falhas:
        acessador.descartar(reg)
    for r, eid in execs:
        totais = {**base, "regra": {"id": r.id, "versao": r.versao}, "leitura_completa": captura.completa,
                  "avisos": captura.avisos}
        incompletos = frozenset((antes[r.id] or {}).get("gravacao_pendente") or ())
        vazia = len(captura.registros) < (_minimo(r) or 0)
        if vazia:
            for reg in list(acessador.registros):
                acessador.descartar(reg)
        pendencias = recuperacao.sem_repeticao(
            recuperacao.da_leitura(captura, _minimo(r), acessador.registros[-1] if acessador.registros else None), parada)
        try:
            aplicado = _aplicar(sb, r, eid, captura, hoje, incompletos)
            totais.update({k: v for k, v in aplicado.items() if k != "gravacao_pendente"})
            pendencias += _pendencias_da_regra(aplicado)
            incompletos = aplicado["gravacao_pendente"]
            if r.config.get("sessao"):
                totais["sessoes"] = sessoes.conferir(r.config["sessao"], [x.campos for x in captura.registros],
                                                     _sessoes_anteriores(sb, r), hoje, captura.completa and not vazia)
            status = "parcial" if pendencias else "concluída"
        except Exception as e:  # noqa: BLE001 - a falha de uma regra não impede as outras
            totais["falha"], status = f"{type(e).__name__}: {e}"[:500], "falha"
            pendencias.append(recuperacao.pendencia(recuperacao.EVIDENCIA, totais["falha"], True))
        totais["recuperacao"] = retrato(r, pendencias, False, incompletos)
        _finalizar(sb, eid, totais, status, inicio)
        saida.append({**totais, "regra": r.rotulo, "execucao_id": eid, "status": status})
    if all(s["recuperacao"]["situacao"] == recuperacao.CONCLUIDA for s in saida):
        recuperacao.limpar(comum["id"])
    return saida


def _id_no_registro(config: dict, ide: Optional[str]) -> Optional[str]:
    """O registro da execução é público. Quando a identidade leva o nome do titular, o que ficou fora do filtro (que
    pode ser pessoa física) sai como código curto, que ainda permite comparar duas leituras."""
    nome = (config["evento"].get("mapa") or {}).get("empresa")
    if not ide or nome not in config["identidade"]["campos"]:
        return ide
    return config["identidade"]["prefixo"] + hashlib.sha256(ide.encode()).hexdigest()[:10]


def simular(grupo: Grupo, hoje: date, sessao=None, captura: Optional[adaptadores.Captura] = None) -> List[dict]:
    """O que cada regra faria com a leitura de agora, e em que etapa ela para. Não escreve no banco."""
    agora = datetime.now(timezone.utc)
    comum, acessador = recuperacao.nova(grupo.captura, hoje, agora), criar_acessador(grupo, sessao)
    try:
        captura = captura or ler(grupo, hoje, acessador)
    except Exception as e:  # noqa: BLE001
        rec = recuperacao.retrato(comum, _pendencias_da_falha(e, acessador), agora, parou=True)
        return [{"regra": r.rotulo, "status": "falha", "falha": f"{type(e).__name__}: {e}"[:500], "recuperacao": rec} for r in grupo.regras]
    saida = []
    for r in grupo.regras:
        avs = [a for _, a in avaliar_registros(r, captura, hoje)]
        pendencias = recuperacao.da_leitura(captura, _minimo(r), acessador.registros[-1] if acessador.registros else None)
        pendencias += _pendencias_da_regra({"pendencias": [{"id_evento": a.id_evento, "motivo": a.motivo} for a in avs if a.situacao == "pendencia"],
                                            "erros": [], "gravacao_pendente": []})
        rec = recuperacao.retrato(comum, pendencias, agora)
        rec["etapas"][-1] = {"etapa": recuperacao.EVIDENCIA, "situacao": "nao_iniciada"}     # a simulação não grava
        cont: Dict[str, int] = {}
        for a in avs:
            cont[a.situacao] = cont.get(a.situacao, 0) + 1
        saida.append({"regra": r.rotulo, "recuperacao": rec, "brutos": len(captura.registros), "leitura_completa": captura.completa,
                      "avisos": captura.avisos, "situacoes": cont,
                      "selecionados": [{"id_evento": a.id_evento, "titulo": a.campos_evento["titulo_fato"], "pontos": a.pontos,
                                        "prioridade": a.prioridade} for a in avs if a.situacao == "selecionado"],
                      "fora": [{"id_evento": _id_no_registro(r.config, a.id_evento), "motivo": a.motivo} for a in avs
                               if a.situacao not in ("selecionado",)][:200]})
    return saida
