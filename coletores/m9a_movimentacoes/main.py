"""
Módulo 9A — orquestrador do coletor (Carta M9A §16 ordem de implementação).
Pensado para rodar via GitHub Actions (ver .github/workflows/coletor_m9a.yml).

IMPORTANTE — leia antes de rodar contra a fonte real:
1. ingestao_scm.py (nomes de coluna do SCM) e signals.py (mapeamento
   evento_tipo -> sinais) NÃO foram validados contra um arquivo real do
   SCM (sandbox sem acesso de rede). scoring.py e consolidacao.py estão
   testados e corretos contra a lógica da carta.
2. Todo caso criado/atualizado entra com revisao_humana='Pendente' — nada
   é publicado automaticamente. estado_editorial em
   m9a_movimentacao_estado é um dos três estados da carta §9, nunca
   'Liberado para pré-release' automaticamente sem que
   empreendimento_confirmado passe por enriquecimento (que este coletor
   não faz sozinho — carta §8 é uma etapa separada, de enriquecimento
   obrigatório, não coberta neste primeiro pacote).
3. Rodar primeiro em ambiente='piloto' contra um recorte pequeno (ex.: só
   os 5 casos de controle, se a Rapha conseguir isolar essas linhas no
   arquivo real) antes de apontar para produção de verdade.
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))

import acesso
import diagnostico
import documentos_processo
import log_busca
import pre_ia
import rotas
import ingestao_scm
import consolidacao
import signals
import scoring
import checklist_editorial
import db_writer
import criticidade as crit_mod
import criticidade_db
import criticidade_caso
import cruzamento_geografico
import regua
import recalcular_criticidade
import carteira_config
import novidades
import regra_execucao
from datetime import date



# 22/12/2026 (cards "ocos", FI-20261222-05): na ANM, o OBEvento às vezes traz só a nota de carga em lote do sistema
# ("Arquivo: rel_226-2024_COCAU.txt - Data 07/08/2024 ..."), sem nenhum fato. Usado como título, o card fica oco.
# Nesses casos o título vem do nome do evento no dicionário (DSEvento), que sempre diz o que aconteceu.
_RE_NOTA_DE_ARQUIVO = re.compile(r"^\s*Arquivo:\s*\S[^\r\n]{0,150}?\.(txt|csv|pdf|xml|zip)(?=\s*(?:$|-\s*Data\b))", re.IGNORECASE)


def narrativa_util(texto) -> bool:
    t = (texto or "").strip()
    return bool(t) and not _RE_NOTA_DE_ARQUIVO.match(t)


def titulo_do_ato(ato) -> str:
    """Título do card: o texto narrativo do ato quando ele diz algo; senão o nome do evento (DSEvento)."""
    return ato.texto_narrativo.strip() if narrativa_util(ato.texto_narrativo) else ato.descricao

def gerar_id_evento(chave_caso: str) -> str:
    return f"anm-m9a-{chave_caso[:16]}"


def _preclassificar_carteira(atos: list, config: dict, crit=None) -> dict:
    """Pré-score sem escrita para ordenar o lote pelo score/bandas da carteira."""
    primeiro = atos[0]
    municipios = len({a.municipio for a in atos if a.municipio})
    sinais = scoring.SignaisM9A()
    for ato in atos:
        linha = {"processo": ato.processo, "evento_tipo": titulo_do_ato(ato),
                 "descricao_tipo_evento": ato.descricao, "id_tipo_evento": ato.id_tipo_evento,
                 "substancia": ato.substancia, "titular": ato.empresa,
                 "municipio": ato.municipio, "data_evento": ato.data_evento, "area_ha": ato.area_ha}
        achados = signals.extrair_signais_m9a(linha, contagem_municipios_processo=municipios)
        for campo in sinais.__dataclass_fields__:
            if getattr(achados, campo):
                setattr(sinais, campo, True)
    bruto, faixa, _ = scoring.score_m9a(sinais)
    base = scoring.calcular_score_normalizado(bruto)
    score = base
    pesos_nao_aplicados = []  # M9A usa sua rubrica nativa; pesos genéricos não têm mapeamento aprovado.
    pesos_externos_nao_aplicados = [p["componente"] for p in (config.get("pesos") or [])]
    processos = sorted({a.processo for a in atos})
    contexto = {"processo": "; ".join(processos),
                "titulo_fato": titulo_do_ato(primeiro),
                "empresa": primeiro.empresa,
                "municipio": "; ".join(sorted({a.municipio for a in atos if a.municipio})),
                "tipo_evento": "movimentacao_scm_anm"}
    criterio_ok, _ = carteira_config.criterios_atendidos(contexto, config)
    # Ordenação de lote pela faixa M9A, sem apresentá-la como prioridade da carteira.
    prioridade = faixa
    por_contexto = _nota_por_contexto(crit)
    if por_contexto:    # indício a apurar tem nota zero, mas precisa entrar no lote para alguém conferir
        score = scoring.calcular_score_normalizado(por_contexto[0])
        prioridade = min(scoring.PRIORIDADES_FILA) if crit.contexto["entra_na_fila"] else "D"
    elif signals.titularidade_sem_impacto_publico(atos):
        # A carteira já excluiu o ato: não disputar o lote pela nota legada.
        score, prioridade = 0, "D"
    if criterio_ok and signals.titularidade_sem_impacto_publico(atos) and signals.a_apurar(crit, atos):
        # Transferência da lista a apurar segue com nota zero, mas tem vaga no lote: alguém precisa conferir.
        prioridade = min(scoring.PRIORIDADES_FILA)
    return {"score": score, "prioridade": prioridade, "criterio_ok": criterio_ok,
            "componentes_disponiveis": not pesos_nao_aplicados,
            "pesos_nao_aplicados": pesos_externos_nao_aplicados}


def _registrar_busca(sb, registro: dict, execucao_id, source_id, empresa_id) -> None:
    try:
        log_busca.gravar(sb, registro, execucao_id, source_id, empresa_id)
    except Exception as e:  # noqa: BLE001 - o registro da consulta nunca derruba a coleta
        print(f"[M9A] aviso: log_busca do cruzamento não gravado ({e})")


def _entra_por_porte(crit) -> bool:
    """CRIT-V1.4: alvará ou servidão já concedidos a empresa grande, com matéria relevante, entram na fila mesmo
    abaixo das bandas A/B da carteira. Sem isso o caso novo nasceria arquivado e a criticidade MEDIA não teria efeito
    na seleção. Só o porte da empresa não leva ninguém à fila. Na régua da carteira (V2.0), quem decide é
    entra_na_fila de cada situação de relevância."""
    return crit is not None and crit.selecionavel and (
        crit_mod.MOTIVO_PORTE_E_MATERIA in crit.motivos or bool((crit.relevancia or {}).get("entra_na_fila")))


def _nota_por_contexto(crit) -> Optional[tuple]:
    """Ato que a carteira avalia por causa e consequência (m9a.contexto): a nota de sinais do módulo, que pontua a natureza do
    ato, a área e o porte, não vale para ele. Devolve (nota 0-10, faixa, justificativa) tirada só da régua da carteira."""
    if crit is None or not crit.contexto:
        return None
    nota = round(crit.pontuacao / 10, 2)
    faixa = next((f for f in ("A", "B", "C") if nota >= scoring.LIMITES_FAIXA[f]), "D")
    return nota, faixa, [f"avaliado por causa e consequência: {crit.contexto['resultado']}"]


def processar_caso(sb, execucao_id: str, atos: list, empresa_id=None, fonte_id=None,
                    universo_atos: Optional[list] = None, crit=None, config_carteira=None,
                    atos_novos: Optional[list] = None) -> dict:
    """atos_novos: posições, em `atos`, do que o evento ainda não conhece; só elas ganham evidência e marco. None = todas."""
    t0 = time.monotonic()
    primeiro = atos[0]
    contagem_municipios = len({a.municipio for a in atos if a.municipio})

    # sinais agregados do caso: OR entre os atos (se qualquer ato do caso
    # dispara um sinal, o caso todo carrega esse sinal — ex.: um dos dois
    # processos Kinross ter 'dimensao_objetiva' vale para o caso inteiro)
    sig_agregado = scoring.SignaisM9A()
    # Uma lista de evidências POR ato (não uma lista achatada única) —
    # achado/correção de 28/09/2026: quando um caso agrupa mais de um ato
    # (ex.: emissão 2023 + prorrogação 2026 da mesma guia, ver regra 4b em
    # consolidacao.py), cada marco de timeline precisa apontar para a
    # evidência DO SEU PRÓPRIO ato, não para uma evidência genérica do
    # primeiro ato do caso — senão o ato histórico (2023) ficaria só com o
    # trecho_literal do ato central (2026) como "prova", o que seria
    # fundir os fatos, exatamente o que não queríamos.
    evidencias_por_ato = []
    for ato in atos:
        # ACHADO/correção de 28/09/2026: `evento_tipo` (narrativa livre,
        # OBEvento/DSPublicacaoDOU) só entra aqui como evidência/trecho
        # literal. Classificação (signals.py) usa `descricao_tipo_evento`
        # (nome do dicionário Evento.txt = ato.descricao, desde a correção
        # em consolidacao.py) + `id_tipo_evento` — nunca a narrativa. Ver
        # classificacao_scm.py.
        linha = {
            "processo": ato.processo,
            "evento_tipo": titulo_do_ato(ato),
            "descricao_tipo_evento": ato.descricao,
            "id_tipo_evento": ato.id_tipo_evento,
            "substancia": ato.substancia,
            "titular": ato.empresa,
            "municipio": ato.municipio,
            "data_evento": ato.data_evento,
            "area_ha": ato.area_ha,
        }
        sig_ato = signals.extrair_signais_m9a(linha, contagem_municipios_processo=contagem_municipios)
        for campo in sig_agregado.__dataclass_fields__:
            if getattr(sig_ato, campo):
                setattr(sig_agregado, campo, True)
        evidencias_por_ato.append(signals.extrair_evidencias_campo(linha))
    a_gravar = list(range(len(atos))) if atos_novos is None else atos_novos
    evidencias_por_ato = [evidencias_por_ato[i] for i in a_gravar]
    evidencias_caso = [ev for grupo in evidencias_por_ato for ev in grupo]

    por_contexto = _nota_por_contexto(crit)
    if por_contexto:
        sig_agregado = scoring.SignaisM9A()
    score, faixa, justificativa = por_contexto or scoring.score_m9a(sig_agregado)
    score_norm_base = scoring.calcular_score_normalizado(score)
    score_carteira = score_norm_base
    # O módulo M9A segue SCORE-M9A-V0.3 (incidente primeiro; relevância da empresa é fator secundário).
    # Os oito pesos genéricos da carteira não têm mapeamento M9A aprovado; não inventar equivalências.
    pesos_externos_nao_aplicados = [p["componente"] for p in (config_carteira or {}).get("pesos", [])]
    pesos_nao_aplicados = []
    if pesos_nao_aplicados:
        print(f"[M9A] componentes ponderados não disponíveis: {pesos_nao_aplicados}; caso fica fora da fila ativa")
    prioridade_carteira = (None if pesos_nao_aplicados else
                           carteira_config.prioridade_por_score(score_carteira, config_carteira))
    processos_envolvidos = sorted({a.processo for a in atos})
    contexto_carteira = {
        "processo": "; ".join(processos_envolvidos),
        "titulo_fato": titulo_do_ato(primeiro),
        "empresa": primeiro.empresa,
        "municipio": "; ".join(sorted({a.municipio for a in atos if a.municipio})),
        "tipo_evento": "movimentacao_scm_anm",
    }
    criterio_ok, criterios_pendentes = carteira_config.criterios_atendidos(contexto_carteira, config_carteira)
    titularidade = signals.titularidade_sem_impacto_publico(atos)
    # Se a carteira avaliou causa e consequência, sua decisão prevalece sobre a busca textual legada.
    ato_titularidade_sem_impacto = titularidade and not por_contexto
    na_banda = prioridade_carteira in scoring.PRIORIDADES_FILA
    entra = crit.contexto["entra_na_fila"] if por_contexto else (na_banda or _entra_por_porte(crit))
    elegivel_fila = entra and criterio_ok and not pesos_nao_aplicados and not ato_titularidade_sem_impacto
    if not criterio_ok or ato_titularidade_sem_impacto:
        motivo_fila = ("ato_de_titularidade_sem_impacto_publico_explicito" if ato_titularidade_sem_impacto else "criterio_da_carteira_nao_atendido:" + ",".join(criterios_pendentes))
    elif pesos_nao_aplicados:
        motivo_fila = "score_ponderado_pendente:" + ",".join(pesos_nao_aplicados)
    elif por_contexto:
        motivo_fila = "avaliado_por_causa_e_consequencia:" + crit.contexto["resultado"]
    elif not na_banda and elegivel_fila:
        motivo_fila = ((crit.relevancia or {}).get("principal") or "empresa_de_grande_porte_com_materia_relevante")
    elif not na_banda:
        motivo_fila = "abaixo_das_bandas_A_B_da_carteira"
    else:
        motivo_fila = "prioridade_A_B_pelas_bandas_da_carteira"
    prioridade_final = prioridade_carteira
    # o motivo da nota não muda: continua "sem impacto público explícito". Só o destino muda, de arquivo para apuração.
    # Vale também na régua por contexto: sem prova o ato continua com zero, e a lista só evita o arquivo.
    vai_apurar = titularidade and not elegivel_fila and criterio_ok and signals.a_apurar(crit, atos)
    cessao_pequena = titularidade and not elegivel_fila and criterio_ok and signals.cessao_pequena(atos)

    chave_caso = consolidacao.chave_caso_editorial(primeiro)
    id_evento = gerar_id_evento(chave_caso)

    # "movimentacao_scm_anm" é um tipo_evento genérico do módulo — ver
    # docstring de buscar_regra_evento em db_writer.py sobre por que não
    # há um valor único natural por ato aqui ainda.
    regra = db_writer.buscar_regra_evento(sb, fonte_id, "movimentacao_scm_anm") if fonte_id else None

    campos_evento = {
        "processo": "; ".join(processos_envolvidos),
        "titulo_fato": titulo_do_ato(primeiro),
        "empresa": primeiro.empresa,
        "municipio": "; ".join(sorted({a.municipio for a in atos if a.municipio})),
        "status_editorial": "em_apuracao",
        "revisao_humana": "Pendente",
        "tipo_evento": "movimentacao_scm_anm",
    }
    # data do ato que abre o caso (mesma usada no checklist); antes o caso consolidado ficava sem data_evento
    if primeiro.data_evento:
        campos_evento["data_evento"] = primeiro.data_evento

    event_id, criado = db_writer.upsert_caso_editorial(sb, id_evento, campos_evento, execucao_id,
                                                         empresa_id=empresa_id, fonte_id=fonte_id)

    # Checklist Completo de Enriquecimento — evidências por campo (achado
    # de 28/09/2026: passam a usar campo_sustentado e retornar os ids
    # gravados, para linkar evidencia_id específica na timeline e no
    # checklist, mesma extensão feita no M8).
    evidencias_gravadas = db_writer.gravar_evidencias_caso(sb, event_id, evidencias_caso, empresa_id=empresa_id)
    evidencia_padrao_id = evidencias_gravadas[0]["id"] if evidencias_gravadas else None

    # Reconstituir, por ato, o id da evidência de 'evento_tipo' (narrativa)
    # que pertence especificamente a ELE — gravar_evidencias_caso devolve
    # na mesma ordem em que evidencias_caso foi montado (achatamento de
    # evidencias_por_ato), então dá para recortar por offset.
    evidencia_id_por_ato = []
    _offset = 0
    for grupo in evidencias_por_ato:
        fatia = evidencias_gravadas[_offset:_offset + len(grupo)]
        _offset += len(grupo)
        ev_evento_tipo = next((e["id"] for e in fatia if e["campo"] == "evento_tipo"), None)
        evidencia_id_por_ato.append(ev_evento_tipo or evidencia_padrao_id)

    for ato, evidencia_id_ato in zip([atos[i] for i in a_gravar], evidencia_id_por_ato):
        tipo_marco = db_writer.mapear_tipo_marco(ato.descricao, ato.id_tipo_evento)
        db_writer.gravar_ato_na_timeline(
            sb, event_id, tipo_marco=tipo_marco, data_marco=ato.data_evento,
            trecho_literal=ato.texto_narrativo or ato.descricao,
            evidencia_id=evidencia_id_ato, empresa_id=empresa_id,
        )

    # Carta §9: por padrão o caso fica travado para documento até
    # enriquecimento confirmar empreendimento/vínculo geográfico — este
    # coletor não faz o enriquecimento (etapa separada, carta §8), então
    # o estado inicial conservador é sempre 'Travado para documento',
    # nunca 'Liberado para pré-release' automaticamente.
    efeito_operacional = None  # carta §10 — só vira comprovado/não comprovado no enriquecimento §8
    db_writer.upsert_m9a_estado(sb, event_id, familia_chave=chave_caso, estado={
        "estado_editorial": "Travado para documento",
        "efeito_operacional": efeito_operacional,
        "pendencia_apuracao": "Enriquecimento obrigatório da carta §8 ainda não executado por este coletor.",
        "versao_regra_score": scoring.VERSAO_REGRA_SCORE,
    })

    memoria = scoring.montar_memoria_calculo(sig_agregado, justificativa)
    try:
        from comum.portas_editoriais import avaliar_descoberta
    except ImportError:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from comum.portas_editoriais import avaliar_descoberta
    texto_caso = " ".join(str(getattr(a, campo, None) or "") for a in atos for campo in ("texto_narrativo", "descricao", "documento_url"))
    triagem_carta = avaliar_descoberta({
        "titulo": primeiro.descricao,
        "texto_documento": texto_caso,
        "descricao_evento": primeiro.descricao,
        "tipo_evento": "movimentacao_scm_anm",
        "empresa": primeiro.empresa,
        "municipio": ", ".join(sorted({a.municipio for a in atos if a.municipio})),
        "processo": ", ".join(processos_envolvidos),
    }, modo="shadow")
    nota_gravacao = db_writer.gravar_score(
        sb, event_id, score_bruto=score, prioridade=faixa,
        componentes={"triagem_carta": triagem_carta, "score_m9a": score,
                     "score_normalizado_carteira": (round(score_carteira, 2) if not pesos_nao_aplicados else None),
                     "prioridade_m9a": faixa, "prioridade_carteira": prioridade_carteira, "criterios_carteira_atendidos": criterio_ok,
                     "criterios_carteira_pendentes": criterios_pendentes,
                     "pesos_carteira_nao_aplicados": pesos_externos_nao_aplicados,
                     "modelo_score_carteira": "SCORE-M9A-V0.3 nativo; relevância da empresa é fator secundário",
                     "faixa": faixa, "justificativa": justificativa,
                     "processos": processos_envolvidos,
                     "elegibilidade_fila_editorial": {"selecionavel": elegivel_fila, "motivo": motivo_fila},
                     **({"a_apurar": True} if vai_apurar else {}),
                     **({"cessao_pequena": True} if cessao_pequena else {})},
        empresa_id=empresa_id,
        score_normalizado=(score_carteira if not pesos_nao_aplicados else None),
        regra_evento_id=regra["id"] if regra else None,
        regra_evento_versao=regra["versao"] if regra else None,
        gatilhos_aplicados=memoria["gatilhos_aplicados"],
        redutores_aplicados=memoria["redutores_aplicados"],
        piso_aplicado=memoria["piso_aplicado"],
        teto_aplicado=memoria["teto_aplicado"],
    )
    if ato_titularidade_sem_impacto:
        # A escrita já normalizou a nota; os retornos e a fila devem mostrar o mesmo valor.
        score, faixa, prioridade_final = 0, "D", "D"
    # Régua de criticidade CRIT: NOVA versão de score (a linha legada acima NÃO é apagada; só deixa de
    # ser a vigente). A prioridade A-D passa a ser derivada da criticidade.
    crit_gravacao = None
    if crit is not None:
        crit_gravacao = criticidade_db.gravar_criticidade(sb, event_id, crit, empresa_id=empresa_id)
    # Registros novos C/D continuam com score, prioridade e evidências no histórico,
    # mas não ocupam a fila ativa. Em atualizações, preserva o status decidido pelo editor.
    if criado and vai_apurar:
        db_writer.upsert_caso_editorial(sb, id_evento, {"status_enriquecimento": signals.LISTA_A_APURAR["texto"]},
                                        execucao_id, empresa_id=empresa_id, recem_criado=True)
    elif criado and not elegivel_fila:
        db_writer.upsert_caso_editorial(sb, id_evento, {
            "status_editorial": "arquivado",
            "status_enriquecimento": signals.CESSAO_PEQUENA["texto"] if cessao_pequena else f"Fora da fila ativa: {motivo_fila}. Score bruto M9A={score}/10; faixa M9A={faixa}; prioridade da carteira={prioridade_final or 'PENDENTE'}.",
        }, execucao_id, empresa_id=empresa_id, recem_criado=True)

    # Pergunta 11 do checklist ('histórico relevante') — achado/correção de
    # 28/09/2026: busca em DUAS camadas, não só na tabela `events` (que só
    # tem o que já foi processado e publicado antes). Registrada com
    # critério distinto por camada, para o `eventos_relacionados` deixar
    # claro qual busca achou o quê.
    antecedentes_editorial = db_writer.buscar_antecedentes_m9a(sb, id_evento, titular=primeiro.empresa)
    if antecedentes_editorial:
        db_writer.gravar_eventos_relacionados(sb, event_id, antecedentes_editorial,
                                               criterio_vinculo="mesma_empresa_editorial", empresa_id=empresa_id)

    processos_antecedentes_universo = []
    if universo_atos:
        processos_antecedentes_universo = consolidacao.buscar_processos_por_titular_no_universo(
            universo_atos, titular=primeiro.empresa, processo_atual=primeiro.processo,
        )
        # gravar_eventos_relacionados espera IDs de `events`, e um processo
        # do universo pode ainda não ter virado evento — aqui só contamos
        # para o checklist (teve_antecedentes) e deixamos registrado; ligar
        # em eventos_relacionados só é possível para os que já têm event_id.
    antecedentes = antecedentes_editorial or processos_antecedentes_universo

    respostas = checklist_editorial.derivar_checklist_m9a(
        titular=primeiro.empresa, municipio=primeiro.municipio, data_evento=primeiro.data_evento,
        descricao=primeiro.descricao, efeito_operacional=efeito_operacional,
        quantidade_processos_no_caso=len(processos_envolvidos), teve_antecedentes=bool(antecedentes),
    )
    respostas_finais = db_writer.gravar_checklist_editorial(
        sb, event_id, respostas, prioridade=faixa, empresa_id=empresa_id,
        evidencia_padrao_id=evidencia_padrao_id,
    )

    grau = checklist_editorial.calcular_grau_completude(respostas)
    db_writer.upsert_caso_editorial(sb, id_evento, {"grau_completude": grau}, execucao_id, empresa_id=empresa_id)

    hash_entrada = consolidacao.chave_caso_editorial(primeiro)  # muda só quando o caso muda de identidade
    db_writer.gravar_job_enriquecimento(
        sb, event_id, hash_entrada=hash_entrada, status="concluido",
        tempo_gasto_segundos=time.monotonic() - t0, empresa_id=empresa_id,
    )

    if criado and regra_execucao.preservar_existentes():  # fato novo em processo antigo: relaciona, sem mexer no antigo
        novidades.vincular_mesmo_processo(sb, empresa_id, event_id, campos_evento["processo"])

    return {"id_evento": id_evento, "processos": processos_envolvidos, "score": score,
            "faixa": faixa, "criado": criado, "grau_completude": grau,
            "prioridade": prioridade_final, "selecionavel_fila": elegivel_fila, "a_apurar": vai_apurar, "motivo_fila": motivo_fila,
            "criticidade": crit.nivel if crit is not None else None, "criticidade_gravacao": crit_gravacao, "nota_gravacao": nota_gravacao,
            "checklist_respostas_finais": respostas_finais}


def _fatos(atos: list) -> list:
    return [novidades.Fato(
        tipo="ato_anm", trecho=ato.texto_narrativo or ato.descricao, data=str(ato.data_evento or "")[:10] or None,
        tipo_marco=db_writer.mapear_tipo_marco(ato.descricao, ato.id_tipo_evento), orgao="ANM",
        tipo_oficial=ato.descricao, processo=ato.processo) for ato in atos]


def _acrescentar_novidades(sb, evento: dict, atos: list, empresa_id: str) -> list:
    """Caso que já está no banco: só atos posteriores ao último marco conhecido entram, na linha do tempo do caso."""
    return novidades.registrar(sb, empresa_id, evento, _fatos(atos))


def _flags_caso(atos_do_caso, processo_ja_conhecido: bool = False) -> dict:
    """Pré-IA do M9A: a classificação por dicionário (classificacao_scm) já decide sem IA. Aqui só se marca
    o que SERIA dispensado de qualquer chamada futura: ato genérico/não material sem delta."""
    import classificacao_scm as clsf
    from signals import EVENTOS_MUDANCA_MATERIAL, EVENTOS_AUTORIZACAO_EXTRACAO, EVENTOS_AVANCO_PESQUISA_APROVADO
    material = False
    for a in atos_do_caso:
        t = clsf.classificar(a.id_tipo_evento, a.descricao)
        if t.contem(*EVENTOS_MUDANCA_MATERIAL, *EVENTOS_AUTORIZACAO_EXTRACAO, *EVENTOS_AVANCO_PESQUISA_APROVADO):
            material = True
            break
    return pre_ia.flags_m9a(ato_generico_nao_material=not material, ja_enriquecido=processo_ja_conhecido)


def _limpo(v):
    """Valor de célula do SCM -> None quando ausente (NaN/NA/None/vazio/'nan'); senão o próprio valor."""
    try:
        import pandas as pd
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, str) and v.strip().lower() in ("", "nan", "none", "<na>"):
        return None
    return v


def run(caminho_microdados: str, ambiente: str = "piloto", limite_casos: int = None,
        max_linhas_evento: int = None, tamanho_bloco: int = 500_000, registro_download: dict = None,
        sb=None, env=None, empresa_id: str = None, carteira_id: str = None,
        janela_dias: Optional[int] = None, piso_criticidade: Optional[str] = "PADRAO", hoje: Optional[date] = None,
        parametros: Optional[dict] = None, recalcular_pendentes: bool = True, somente_existentes: bool = False,
        offset_casos: int = 0, limite_ineditos: int = None):
    """janela_dias: None = parâmetro versionado (m9a.janela_leitura_dias); 0 = sem filtro de data.
    limite_ineditos: com a rodada que preserva o que já existe, substitui o limite_casos e conta só casos fora do banco. Os
    que já estão são conferidos à parte (só ganham ato novo na linha do tempo) e não ocupam a vaga de um fato novo.
    piso_criticidade: PADRAO/NENHUM = calcula e registra criticidade para todos, mas deixa bandas e critérios da
    carteira decidirem a fila. Um nível explícito ('ROTINA', 'BAIXA'...) restringe o lote a esse nível ou acima.
    recalcular_pendentes: ao final, reclassifica deterministicamente (mesma régua, sem IA) os M9A provisórios/pendentes
    de evidência cujo tipo oficial/evidência estruturada já entrou; os que passam migram sozinhos para SELECIONAVEL_AGORA.
    somente_existentes: só atualiza casos que JÁ existem no banco (mesma chave id_evento); caso novo é ignorado e
    contado em `ignorados_por_nao_existirem`. Nenhum evento é criado nesse modo."""
    if limite_casos is not None and limite_casos <= 0:
        raise ValueError("limite_casos precisa ser maior que zero")
    if offset_casos < 0:
        raise ValueError("offset_casos não pode ser negativo")
    if offset_casos and limite_casos is None:
        raise ValueError("offset_casos exige limite_casos para formar lotes")
    par = parametros or regua.carregar("direitos-minerarios", "M9A")
    referencia = hoje or date.today()
    if somente_existentes:
        # Atualizar o que já existe NÃO depende da idade nem da criticidade de hoje: sem janela de data e sem piso
        # (a leitura é limitada aos processos dos casos existentes, então continua rápida). Valores explícitos valem.
        if janela_dias is None:
            janela_dias = 0
    # A régua técnica continua calculada e registrada para ordenação/evidência,
    # mas seu piso global não descarta casos antes das bandas da carteira.
    # Só um piso explicitamente solicitado pela CLI/API pode estreitar o recorte.
    aplica_regua = True
    if piso_criticidade and piso_criticidade not in ("PADRAO", "NENHUM"):
        niveis_aceitos = set(par["niveis"][par["niveis"].index(piso_criticidade):])
    else:
        niveis_aceitos = set(par["niveis"])
    etapas = diagnostico.Etapas("M9A")
    contador = pre_ia.ContadorPreIa()
    resumo = {"brutos": 0, "dentro_recorte": 0, "casos_consolidados": 0,
              "novos": 0, "atualizados": 0, "erros": 0,
              "chamadas_ia": 0, "tokens_ia": 0, "custo_estimado_reais": 0.0,
              "versao_regra_criticidade": par["versao_regra"] if aplica_regua else None,
              "versao_parametros_criticidade": par["versao_parametros"] if aplica_regua else None,
              "criticidade_dos_casos": {}, "dispensados_por_criticidade": {}}
    resultados = []
    execucao_id = None

    def finalizar(status):
        resumo.update(contador.resumo())
        resumo["diagnostico_etapas"] = etapas.registro
        if execucao_id:
            try:
                db_writer.finalizar_execucao(sb, execucao_id, totais=resumo, status_final=status)
            except Exception as e:
                print(f"[M9A] aviso: não consegui finalizar a execução: {e}")
        etapas.gravar_resumo_job()

    try:
        with etapas.etapa("ambiente"):
            print("[M9A] ambiente:", diagnostico.checar_ambiente(env))
        with etapas.etapa("conexao_supabase"):
            if sb is None:
                try:
                    sb = db_writer.get_client()
                except Exception as e:
                    dica = " (a versão antiga do pacote 'supabase' recusa chaves sb_secret_; usar supabase>=2.15)" if "Invalid API key" in str(e) else ""
                    raise RuntimeError(f"{e}{dica}")
        with etapas.etapa("cadastro_de_fontes"):
            fonte = db_writer.buscar_fonte(sb, empresa_id=empresa_id, carteira_id=carteira_id)
            source_id, empresa_id, carteira_id = fonte["id"], fonte["empresa_id"], fonte["carteira_id"]
            config_carteira = carteira_config.carregar(sb, empresa_id=empresa_id, carteira_id=carteira_id,
                                                       source_id=source_id)
            print(f"[M9A] escopo: empresa={empresa_id} carteira={carteira_id}")
            descritivos = carteira_config.criterios_descritivos(config_carteira)
            if descritivos:
                resumo["criterios_da_carteira_para_triagem_humana"] = descritivos
            print(f"[M9A] regras da carteira={config_carteira['nome']!r}; bandas={config_carteira['bandas']}; pesos={len(config_carteira['pesos'])}")
            print("[M9A] rota:", rotas.descricao_da_rota("M9A"))
        with etapas.etapa("criar_execucao"):
            id_execucao = f"M9A-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
            execucao_id = db_writer.criar_execucao(sb, id_execucao, ambiente=ambiente, empresa_id=empresa_id, carteira_id=carteira_id)
        if registro_download:
            registro_download["versao_rotas"] = rotas.VERSAO_ROTAS
            try:
                log_busca.gravar(sb, registro_download, execucao_id, source_id, empresa_id)
            except Exception as e:
                print(f"[M9A] aviso: log_busca do download não gravado ({e})")

        with etapas.etapa("leitura_em_blocos_e_recorte"):
            data_minima = criticidade_caso.janela_data_minima(par, referencia, janela_dias) if aplica_regua else None
            processos_permitidos = None
            if somente_existentes:
                processos_permitidos = db_writer.listar_processos_eventos_m9a(sb, empresa_id)
                resumo["processos_dos_existentes"] = len(processos_permitidos)
                print(f"[M9A] somente existentes: lendo só {len(processos_permitidos)} processo(s) dos casos já no banco "
                      f"(janela de data: {data_minima or 'sem filtro'})")
            df_recorte, est = ingestao_scm.carregar_recorte_m9a_em_blocos(
                caminho_microdados, tamanho_bloco=tamanho_bloco, max_linhas_evento=max_linhas_evento,
                data_minima=data_minima, processos_permitidos=processos_permitidos,
                **par["m9a"].get("recorte_territorial", {}))
            resumo["brutos"], resumo["dentro_recorte"] = est["brutos"], est["dentro_recorte"]
            resumo["ingestao"] = est
            print(f"[M9A] eventos lidos={est['brutos']} fora da janela de data (>= {data_minima})={est.get('fora_por_data', 0)} fora de MG={est['fora_de_mg']} "
                  f"família fora do escopo={est['fora_por_familia']} no recorte={est['dentro_recorte']}"
                  + (" (AMOSTRA)" if est["amostra"] else ""))

        with etapas.etapa("consolidacao"):
            # ACHADO/correção de 28/09/2026: `descricao` vem de `descricao_tipo_evento` (DSEvento) e a
            # narrativa vira `texto_narrativo` (só evidência). `row.get` porque colunas opcionais podem faltar.
            atos, descartados = [], 0
            for _, row in df_recorte.iterrows():
                processo, data_evento = _limpo(row.get("processo")), _limpo(row.get("data_evento"))
                if not processo or not data_evento:     # sem processo/data não há como identificar o ato
                    descartados += 1
                    continue
                atos.append(consolidacao.Ato(
                    processo=processo,
                    # Valor ausente no SCM chega do pandas como NaN (float, e NaN é "verdadeiro" em Python):
                    # `nan or x` devolvia NaN e quebrava a normalização de texto. `_limpo` troca por None.
                    descricao=_limpo(row.get("descricao_tipo_evento")) or _limpo(row.get("evento_tipo")) or "",
                    data_evento=data_evento, empresa=_limpo(row.get("titular")),
                    substancia=_limpo(row.get("substancia")), municipio=_limpo(row.get("municipio")),
                    id_tipo_evento=_limpo(row.get("id_tipo_evento")),
                    texto_narrativo=_limpo(row.get("evento_tipo")),
                    area_ha=_limpo(row.get("area_ha")),
                ))
            resumo["atos_descartados_sem_chave"] = descartados
            casos = consolidacao.consolidar_atos(atos)
            resumo["casos_consolidados"] = len(casos)
            itens = list(casos.values())
            crits = {}
            if aplica_regua:
                # Ordem determinística ANTES do limite: criticidade (maior primeiro) > ato mais recente >
                # primeira chave do caso (estável). Sem isso, --limite-casos pegaria os casos na ordem do arquivo.
                # Caso que já existe é reclassificado na versão em que nasceu; a versão vigente vale só para caso novo.
                versoes = db_writer.listar_versoes_criticidade_m9a(sb, empresa_id)
                par_por_versao = {v: crit_mod.parametros_do_evento(v, par) for v in {None, *versoes.values()}}
                cruzador = cruzamento_geografico.cruzador_da_regua(par, acesso.Acessador(
                    "M9A", source_id=source_id, sink=lambda reg: _registrar_busca(sb, reg, execucao_id, source_id, empresa_id)))
                preservar = regra_execucao.preservar_existentes()     # evento que não será tocado não gasta consulta ao mapa
                outros = (((par["m9a"].get("relevancia") or {}).get("situacoes") or {}).get("impacto_comprovado") or {}).get("outros_documentos") or {}

                def documentos(processo):
                    try:
                        return documentos_processo.trechos(sb, empresa_id, processo, outros["tipos_afirmacao"])
                    except Exception as e:  # noqa: BLE001 - sem os outros documentos o caso segue só com o ato, e a falha fica contada
                        print(f"[M9A] aviso: não li outros documentos do processo {processo}: {e}")
                        resumo["documentos_do_processo_nao_lidos"] = resumo.get("documentos_do_processo_nao_lidos", 0) + 1
                        return []
                resumo["casos_na_regua_do_acervo"] = 0
                for i, a_caso in enumerate(itens):
                    id_caso = gerar_id_evento(consolidacao.chave_caso_editorial(a_caso[0]))
                    do_acervo = id_caso in versoes and versoes[id_caso] != par["versao_regra"]
                    resumo["casos_na_regua_do_acervo"] += do_acervo
                    intocado = do_acervo or (preservar and id_caso in versoes)
                    crits[i] = criticidade_caso.criticidade_do_caso(
                        a_caso, par_por_versao[versoes[id_caso]] if do_acervo else par, referencia,
                        None if intocado else cruzador, documentos if outros.get("usar") and not intocado else None)
                resumo["situacoes_de_relevancia"] = dict(Counter(
                    s for c in crits.values() if c.relevancia for s in (c.relevancia["situacoes"] or ["nenhuma"])))
                resumo["avaliados_por_contexto"] = dict(Counter(c.contexto["resultado"] for c in crits.values() if c.contexto))
                resumo["resultados_de_impacto"] = dict(Counter(
                    c.relevancia["resultado"] for c in crits.values() if c.relevancia and c.relevancia["resultado"]))
                resumo["cruzamento_geografico"] = dict(Counter(
                    r["cruzamento"]["situacao"] for c in crits.values() for r in (c.relevancia or c.contexto,) if r and r.get("cruzamento")))
                ordem = sorted(range(len(itens)), key=lambda i: (
                    -criticidade_caso._ordem(crits[i], par["niveis"]), -crits[i].pontuacao,
                    (crits[i].idade_dias if crits[i].idade_dias is not None else 10 ** 9),
                    consolidacao.chave_caso_editorial(itens[i][0])))
                itens_ord, crits_ord = [itens[i] for i in ordem], [crits[i] for i in ordem]
                dist, dispensados, aceitos, aceitos_crit = {}, {}, [], []
                for a_caso, c in zip(itens_ord, crits_ord):
                    dist[c.nivel] = dist.get(c.nivel, 0) + 1
                    # indício a apurar não tem nível, mas entra: é o caso que alguém precisa conferir
                    if c.nivel in niveis_aceitos or (c.contexto or {}).get("entra_na_fila"):
                        aceitos.append(a_caso)
                        aceitos_crit.append(c)
                    else:
                        dispensados[c.nivel] = dispensados.get(c.nivel, 0) + 1
                resumo["criticidade_dos_casos"], resumo["dispensados_por_criticidade"] = dist, dispensados
                itens, crits_lista = aceitos, aceitos_crit
                print(f"[M9A] criticidade dos casos consolidados={dist} dispensados abaixo do piso={dispensados}")
            else:
                crits_lista = [None] * len(itens)
            if somente_existentes:
                existentes = db_writer.listar_ids_evento_m9a(sb, empresa_id)
                ids_casos = [gerar_id_evento(consolidacao.chave_caso_editorial(a_caso[0])) for a_caso in itens]
                resumo["existentes_no_banco"] = len(existentes)
                try:    # diagnóstico: para 4 eventos antigos, mostra os atos de hoje do MESMO processo e a chave que cada um gera
                    amostra = db_writer.amostra_processos_eventos_m9a(sb, empresa_id, sorted(existentes)[:4])
                    for id_antigo, procs in amostra.items():
                        for proc in procs[:1]:
                            do_proc = [a for a in atos if a.processo == proc][:3]
                            print(f"[M9A] diag evento antigo {id_antigo} processo={proc}: {len(do_proc)} ato(s) de hoje (até 3)")
                            for a in do_proc:
                                print(f"[M9A]   ato: desc={a.descricao[:60]!r} data={a.data_evento!r} empresa={a.empresa!r} "
                                      f"subst={a.substancia!r} mun={a.municipio!r} chave_hoje={consolidacao.chave_caso_editorial(a)[:16]}")
                except Exception as exc:    # diagnóstico nunca derruba a coleta
                    print(f"[M9A] diag evento antigo: falhou ({type(exc).__name__}: {exc})")
                resumo["existentes_com_id_atual"] = len(existentes & set(ids_casos))
                print(f"[M9A] diagnóstico: empresa={empresa_id}; eventos M9A listados no banco={len(existentes)}; "
                      f"exemplos no banco={sorted(existentes)[:3]}; exemplos de id gerado={ids_casos[:3]}")
                manter = [i for i, a_caso in enumerate(itens)
                          if gerar_id_evento(consolidacao.chave_caso_editorial(a_caso[0])) in existentes]
                resumo["ignorados_por_nao_existirem"] = len(itens) - len(manter)
                itens, crits_lista = [itens[i] for i in manter], [crits_lista[i] for i in manter]
                print(f"[M9A] somente existentes: {len(manter)} casos já no banco serão atualizados; "
                      f"{resumo['ignorados_por_nao_existirem']} casos novos ignorados (nenhum evento será criado)")
            resumo["lote"] = {"total_candidatos": len(itens), "offset": offset_casos,
                              "limite": limite_casos, "selecionados": len(itens)}
            so_ineditos = limite_ineditos is not None and regra_execucao.preservar_existentes()
            if limite_casos is not None or so_ineditos:
                # Ordenação determinística: critérios configurados, componentes disponíveis,
                # faixa M9A e score-base; o offset permite retomar lotes sem repetir casos.
                # A criticidade global deixa de ordenar a fila deste cliente.
                pre = [_preclassificar_carteira(caso, config_carteira, c) for caso, c in zip(itens, crits_lista)]
                ordem = sorted(range(len(itens)), key=lambda i: (
                    not pre[i]["criterio_ok"],
                    not pre[i]["componentes_disponiveis"],
                    pre[i]["prioridade"] not in scoring.PRIORIDADES_FILA,
                    -pre[i]["score"],
                    consolidacao.chave_caso_editorial(itens[i][0])))
                itens = [itens[i] for i in ordem]
                crits_lista = [crits_lista[i] for i in ordem]
                fim_lote = offset_casos + (limite_casos or 0)
                conhecidos = []
                if so_ineditos:
                    fim_lote = offset_casos + limite_ineditos
                    no_banco = db_writer.listar_ids_evento_m9a(sb, empresa_id)
                    ja_existe = [gerar_id_evento(consolidacao.chave_caso_editorial(caso[0])) in no_banco for caso in itens]
                    conhecidos = [i for i, e in enumerate(ja_existe) if e]
                    ineditos = [i for i, e in enumerate(ja_existe) if not e]
                    resumo["lote"].update(ja_no_banco=len(conhecidos), ineditos=len(ineditos))
                else:
                    ineditos = list(range(len(itens)))
                escolhidos = conhecidos + ineditos[offset_casos:fim_lote]
                itens, crits_lista = [itens[i] for i in escolhidos], [crits_lista[i] for i in escolhidos]
                resumo["lote"]["selecionados"] = len(itens)

        with etapas.etapa("processamento"):
            por_processo = None
            for atos_do_caso, crit_caso in zip(itens, crits_lista):
                # O lote é escolhido como sempre; o caso que já está no banco só não é regravado.
                antigo = (novidades.evento_existente(sb, empresa_id, gerar_id_evento(consolidacao.chave_caso_editorial(atos_do_caso[0])))
                          if regra_execucao.preservar_existentes() else None)
                if antigo:
                    try:
                        novas = _acrescentar_novidades(sb, antigo, atos_do_caso, empresa_id)
                    except Exception as e:  # noqa: BLE001 - um caso com erro não impede os demais
                        resumo["erros"] += 1
                        resultados.append({"erro": f"novidade em {antigo['id_evento']}: {e}"})
                        continue
                    if novas:
                        resumo["atualizados"] += 1
                        resumo.setdefault("novidades", []).extend(novas)
                    else:
                        resumo["preservados"] = resumo.get("preservados", 0) + 1
                    continue
                # Fora do recálculo pedido por alguém, caso conhecido só é regravado quando a ANM publicou ato novo nele.
                atos_novos = None
                if not somente_existentes:
                    id_caso = gerar_id_evento(consolidacao.chave_caso_editorial(atos_do_caso[0]))
                    try:
                        if id_caso in versoes:
                            conhecido = novidades.evento_existente(sb, empresa_id, id_caso)
                            if conhecido:
                                atos_novos = novidades.atos_novos(sb, conhecido, _fatos(atos_do_caso))
                        else:       # o mesmo ato pode já estar no banco com outra identidade
                            if por_processo is None:
                                por_processo = db_writer.listar_eventos_por_processo(sb, empresa_id)
                            candidatos = por_processo.get(atos_do_caso[0].processo, [])
                            repetido = novidades.evento_do_mesmo_ato(sb, candidatos, _fatos(atos_do_caso)) if candidatos else None
                            if repetido:
                                resumo.setdefault("atos_ja_em_outro_evento", []).append({"caso": id_caso, "evento": repetido["id_evento"]})
                                atos_novos = []
                    except Exception as e:  # noqa: BLE001 - na dúvida o caso não é regravado, e o erro fica contado
                        resumo["erros"] += 1
                        resultados.append({"erro": f"conferência de {id_caso}: {e}"})
                        continue
                    if atos_novos == []:
                        resumo["preservados"] = resumo.get("preservados", 0) + 1
                        continue
                contador.registrar(_flags_caso(atos_do_caso))
                try:
                    r = processar_caso(sb, execucao_id, atos_do_caso, empresa_id=empresa_id, fonte_id=source_id,
                                        universo_atos=atos, crit=crit_caso, config_carteira=config_carteira,
                                        **({"atos_novos": atos_novos} if atos_novos else {}))
                    resultados.append(r)
                    resumo["novos" if r.get("criado") else "atualizados"] += 1
                except Exception as e:
                    resumo["erros"] += 1
                    resultados.append({"erro": str(e)})

        # O recálculo reclassifica eventos antigos; não roda quando a rodada preserva o que já existe.
        if aplica_regua and recalcular_pendentes and sb is not None and not regra_execucao.preservar_existentes():
            with etapas.etapa("recalculo_pendentes"):
                try:
                    rec = recalcular_criticidade.recalcular_pendentes(sb, par, referencia)
                    resumo["recalculo_pendentes"] = {k: rec[k] for k in ("examinados", "gravados", "inalterados", "erros")}
                    resumo["recalculo_pendentes"]["mudancas"] = rec.get("mudancas", [])
                except Exception as e:  # o recálculo nunca derruba a coleta; o erro fica visível no resumo
                    resumo["recalculo_pendentes"] = {"erro": str(e)}
                    print(f"[M9A] recálculo de pendentes não executado: {e}")

        with etapas.etapa("registro_final"):
            db_writer.registrar_log_coleta(sb, execucao_id, source_id, {
                "brutos": resumo["brutos"], "filtrados": resumo["dentro_recorte"],
                # Regra do banco (chk_analisados_soma): analisados = identicos + atualizados + novos + duplicatas
                # + descartados. Aqui só contam os casos EFETIVAMENTE processados (com --limite-casos são menos que
                # os consolidados; o total consolidado fica em `execucoes.totais.casos_consolidados`). Erros ficam à parte.
                "analisados": resumo["novos"] + resumo["atualizados"] + resumo.get("preservados", 0),
                "identicos": resumo.get("preservados", 0), "novos": resumo["novos"],
                "atualizados": resumo["atualizados"], "erros": resumo["erros"],
            }, empresa_id=empresa_id)
        finalizar("concluída")

    except Exception as e:
        resumo["falha"] = str(e)
        finalizar("falha")
        print(f"[M9A] FALHA: {e}")
        raise

    return {"id_execucao": id_execucao, "resumo": resumo, "resultados": resultados}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Coletor M9A — Movimentações ANM")
    parser.add_argument("--microdados", required=True,
                         help="diretório com os .txt do dump relacional do SCM já descompactado "
                              "(Processo.txt, ProcessoEvento.txt, Evento.txt etc. — ver ingestao_scm.py)")
    parser.add_argument("--ambiente", default="piloto", choices=["piloto", "homologacao", "producao"])
    parser.add_argument("--limite-casos", type=int, default=None)
    parser.add_argument("--offset-casos", type=int, default=0,
                         help="índice inicial do lote após ordenação determinística; exige --limite-casos")
    parser.add_argument("--max-linhas-evento", type=int, default=None,
                         help="modo amostra: lê só as N primeiras linhas de ProcessoEvento.txt (primeiro teste pequeno)")
    parser.add_argument("--tamanho-bloco", type=int, default=500_000)
    parser.add_argument("--janela-dias", type=int, default=None,
                         help="só lê eventos dos últimos N dias (padrão: parâmetro versionado, 1095; 0 = sem filtro de data)")
    parser.add_argument("--piso-criticidade", default="PADRAO", choices=["PADRAO", "ROTINA", "BAIXA", "MEDIA", "ALTA", "CRITICO", "NENHUM"],
                         help="PADRAO/NENHUM = registra criticidade sem piso global; um nível explícito restringe o lote")
    parser.add_argument("--somente-existentes", action="store_true",
                        help="só atualiza casos que já existem no banco; não cria nenhum evento novo")
    parser.add_argument("--limite-ineditos", type=int, default=None,
                        help="limite que conta só casos fora do banco (vale quando a rodada preserva os existentes)")
    parser.add_argument("--hoje", default=None, help="data de referência AAAA-MM-DD (padrão: hoje; útil em testes)")
    parser.add_argument("--registro-download", default=None, help="JSON do baixar_scm.py (vai para o log_busca)")
    parser.add_argument("--empresa-id", default=os.environ.get("RADAR_EMPRESA_ID"), help="empresa dona desta coleta (obrigatório se a fonte existir em mais de uma)")
    parser.add_argument("--carteira-id", default=os.environ.get("RADAR_CARTEIRA_ID"), help="carteira da empresa (padrão: a única que usa a fonte)")
    args = parser.parse_args()

    reg = None
    if args.registro_download and os.path.exists(args.registro_download):
        with open(args.registro_download) as f:
            reg = json.load(f)
    resultado = run(args.microdados, ambiente=args.ambiente, limite_casos=args.limite_casos,
                    max_linhas_evento=args.max_linhas_evento, tamanho_bloco=args.tamanho_bloco, registro_download=reg,
                    empresa_id=args.empresa_id, carteira_id=args.carteira_id,
                    janela_dias=args.janela_dias,
                    piso_criticidade=None if args.piso_criticidade == "NENHUM" else args.piso_criticidade,
                    somente_existentes=args.somente_existentes,
                    offset_casos=args.offset_casos, limite_ineditos=args.limite_ineditos,
                    hoje=date.fromisoformat(args.hoje) if args.hoje else None)
    print(f"Execução {resultado['id_execucao']}: {resultado['resumo']}")
    for r in resultado["resultados"]:
        print(" -", r)
    if resultado["resumo"]["erros"] > 0:
        sys.exit(1)
