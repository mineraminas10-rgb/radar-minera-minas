"""
Módulo 8 — orquestrador do coletor (Carta M8 §5 fluxo técnico obrigatório
completo). Pensado para rodar via GitHub Actions (ver
.github/workflows/coletor_m8.yml), nunca no ambiente do Claude.

IMPORTANTE — leia antes de rodar contra a fonte real:
1. discovery.py (seletores HTML) e signals.py (heurística de palavras-chave)
   NÃO foram validados contra a página/documento reais (sandbox sem acesso
   de rede — ver avisos nos dois arquivos). scoring.py está testado e
   correto; db_writer.py segue os padrões já usados no resto do Radar.
2. Todo evento criado ou atualizado mantém revisao_humana='Pendente'. Só
   casos com vínculo provável/confirmado e prioridade A/B entram na fila
   ativa. Casos C/D e contextuais ficam arquivados; vínculos descartados
   ficam descartados, sempre com score, prioridade e evidências preservados.
   Nada é publicado automaticamente (carta §14).
3. Rodar primeiro em ambiente='piloto' contra uma amostra pequena e revisar
   manualmente antes de apontar para produção de verdade.
"""
import argparse
import hashlib
import os
import re
import sys
import time
from datetime import datetime, timezone
from dataclasses import replace
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))

import acesso
import dados_pessoais
import diagnostico
import log_busca
import pre_ia
import rotas
import discovery
import extractor
import campos_comunicado
import signals
import scoring
import triagem_produto
import checklist_editorial
import db_writer
import criticidade as crit_mod
import criticidade_db
import regua
import carteira_config
import cartas_config
import novidades
import regra_execucao

from dateutil import parser as dateutil_parser


def construir_id_evento(protocolo: str) -> str:
    """Chave de negócio do evento M8 — SEMPRE pelo protocolo do comunicado
    (carta §3: 'identificado prioritariamente por protocolo e endereço
    permanente do documento'), nunca por empresa+data+município.

    Isso não é só estilo: é a trava que impede reproduzir o erro do caso
    Vale apontado pela Carta de Revisão/Calibração de Scores M8/M9A (score
    87 indevidamente combinando dois acidentes distintos do mesmo dia —
    Mina de Fábrica e Mina de Viga, mesma empresa, mesma data, estruturas e
    consequências diferentes). Como cada comunicado da SEMAD tem seu
    próprio protocolo, dois acidentes nunca colapsam no mesmo id_evento
    só por coincidirem em empresa/data/município — ver
    test_identidade_evento.py."""
    return f"semad-m8-{protocolo.replace('/', '-')}"


def _processos_anm_no_municipio(sb, empresa_id):
    """Conta fatos da ANM já guardados para o município. Só leitura; erro vale como "sem indício" e aparece no log."""
    def contar(municipio: str) -> int:
        alvo = triagem_produto.normalizar(municipio)
        try:
            r = (sb.table("events").select("id, municipio").eq("empresa_id", empresa_id).eq("modulo", "M9A_anm_movimentacoes")
                 .like("municipio", f"%{municipio.upper()}%").limit(200).execute())
        except Exception as e:  # noqa: BLE001
            print(f"[M8] aviso: processos da ANM não consultados: {type(e).__name__}")
            return 0
        return sum(alvo in {triagem_produto.normalizar(m) for m in str(x.get("municipio") or "").split(";")} for x in (r.data or []))
    return contar


def _triagem_carta_m8(item, texto):
    """Classifica em shadow; não descarta acidente por falta de evidência."""
    try:
        from comum.portas_editoriais import avaliar_descoberta
    except ImportError:
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from comum.portas_editoriais import avaliar_descoberta
    return avaliar_descoberta({
        "titulo": getattr(item, "titulo", None) or getattr(item, "protocolo", None),
        "texto_documento": texto or "",
        "descricao_evento": getattr(item, "descricao", None),
        "tipo_evento": getattr(item, "tipo_evento", None) or "acidente_minerario",
        "empresa": getattr(item, "empresa", None),
        "municipio": getattr(item, "municipio", None),
    }, modo="shadow")


def _parse_data_segura(texto: str):
    """Tenta interpretar `texto` (data crua de fonte HTML, formato não
    garantido) como data real. Retorna None em vez de arriscar gravar uma
    data errada — nunca deduz "atraso" ou datas a partir de texto ambíguo
    (mesma régua de "não atribuir sem prova" usada no resto do projeto)."""
    try:
        # Data já em ISO (cabeçalho lido por campos_comunicado): dayfirst trocaria dia por mês (2026-12-04 virava 12/04).
        iso = re.match(r"\s*\d{4}-\d{2}-\d{2}", texto)
        return dateutil_parser.parse(texto, dayfirst=not iso, fuzzy=True).date().isoformat()
    except (ValueError, OverflowError, TypeError):
        return None


def resolver_protocolo(sb, item, texto: str, empresa_id: str, execucao_id=None):
    """O protocolo oficial está no texto do comunicado ("Nº Protocolo: 204/2026"). Quando a lista só deu o
    identificador provisório `arq<id>`, troca pelo protocolo lido do texto — sem duplicar eventos já criados
    com o provisório. Leitura ausente/duvidosa ou protocolo de outro arquivo: mantém o provisório (nunca chuta)."""
    if item.protocolo_origem != "id_do_arquivo":
        return item
    achado = discovery.extrair_protocolo_do_comunicado(texto, item.ano)
    if not achado:
        print(f"[M8] aviso: protocolo não lido no texto de {item.protocolo}; mantido o identificador provisório")
        return item
    protocolo, ano = achado
    situacao = db_writer.resolver_protocolo_provisorio(
        sb, empresa_id, item.protocolo, protocolo, ano, item.id_arquivo,
        construir_id_evento(item.protocolo), construir_id_evento(protocolo), execucao_id)
    if situacao == "conflito":
        print(f"[M8] aviso: protocolo {protocolo}/{ano} lido em {item.protocolo} já pertence a outro arquivo; mantido o provisório")
        return item
    print(f"[M8] protocolo {item.protocolo} -> {protocolo}/{ano} ({situacao})")
    return replace(item, protocolo=protocolo, ano=ano, protocolo_origem="texto_do_comunicado")


_SINAL_EM_TEXTO = {
    "atingiu_ou_pode_atingir_curso_dagua": "curso d'água",
    "ultrapassou_limites_operacao": "saída da área da operação",
    "rejeito_ou_produto_perigoso_ou_volume_significativo": "rejeito, produto perigoso ou grande volume",
    "risco_estrutural_ou_interrupcao_abastecimento": "estrutura ou abastecimento de água",
    "vitimas_evacuacao_bloqueio_ou_risco_comunidade": "pessoas ou comunidade",
    "suspeita_rompimento": "suspeita de rompimento",
}


def _impactos_possiveis(sig_gravidade) -> dict:
    return {"impactos_possiveis_a_confirmar": list(sig_gravidade.possiveis)} if sig_gravidade.possiveis else {}


def _texto_dos_possiveis(sig_gravidade) -> str:
    if not sig_gravidade.possiveis:
        return ""
    return " Impacto possível, sem nota, a confirmar: " + "; ".join(_SINAL_EM_TEXTO[c] for c in sig_gravidade.possiveis) + "."


_PARAMETROS_CRIT = None


def _data_do_titulo(titulo: Optional[str]) -> Optional[str]:
    """Data da ocorrência quando o título do comunicado traz uma dd/mm/aaaa; senão None (sem data => teto BAIXA)."""
    m = re.search(r"(\d{2}/\d{2}/\d{4})", titulo or "")
    return m.group(1) if m else None


def _confirmados_por_revisao(sb, event_id: str) -> dict:
    """Fatos confirmados por revisão humana. Tabela ausente/erro => nada confirmado (nunca derruba a coleta)."""
    try:
        return db_writer.revisoes_confirmadas(sb, event_id)
    except Exception as e:  # noqa: BLE001
        print(f"[M8] aviso: revisões humanas não lidas para o evento {event_id}: {type(e).__name__}")
        return {}


def _gravar_criticidade_m8(sb, event_id: str, item, empresa_id, status: str, faixa: str,
                           sig_gravidade=None, score_g=None, tem_evidencia: bool = True,
                           hoje=None, motivo_falha: Optional[str] = None,
                           data_ocorrencia: Optional[str] = None) -> Optional[str]:
    """Régua CRIT-V1.4 (igual à V1.3 no M8; nova versão de score; o score legado SCORE-M8-V1.0 não é apagado). Falha aqui NUNCA
    derruba a coleta: o score legado já está gravado e a criticidade pode ser recalculada depois."""
    global _PARAMETROS_CRIT
    try:
        from datetime import date
        if _PARAMETROS_CRIT is None:
            _PARAMETROS_CRIT = regua.carregar("acidentes-ambientais", "M8")
        sinais = {}
        if sig_gravidade is not None:
            sinais = {
                "curso_dagua": sig_gravidade.atingiu_ou_pode_atingir_curso_dagua,
                "rejeito": sig_gravidade.rejeito_ou_produto_perigoso_ou_volume_significativo,
                "risco_estrutural": sig_gravidade.risco_estrutural_ou_interrupcao_abastecimento,
                "vitimas_ou_comunidade": sig_gravidade.vitimas_evacuacao_bloqueio_ou_risco_comunidade,
                "ultrapassou_limites": sig_gravidade.ultrapassou_limites_operacao,
            }
            if sig_gravidade.possiveis:     # hipótese não soma nota, mas pede confirmação de uma pessoa
                sinais["impacto_possivel_a_confirmar"] = True
        res = crit_mod.classificar_m8({
            "status_processamento": status, "faixa_vinculo": faixa,
            # data lida do cabeçalho do comunicado (campo estruturado) tem preferência sobre a do título
            "data_ocorrencia": data_ocorrencia or _data_do_titulo(item.titulo_fonte) or item.data_publicada,
            # Fato grave/ambiental só vale como confirmado se uma PESSOA o confirmou (revisoes_humanas_criticidade);
            # o texto livre do comunicado nunca confirma (só palavra-chave => MEDIA provisória no máximo)
            "confirmados": _confirmados_por_revisao(sb, event_id), "sinais_textuais": sinais,
            "score_gravidade": score_g, "tem_evidencia": tem_evidencia, "motivo_falha": motivo_falha,
        }, _PARAMETROS_CRIT, hoje or date.today())
        return criticidade_db.gravar_criticidade(sb, event_id, res, empresa_id=empresa_id)
    except Exception as e:  # noqa: BLE001
        print(f"[M8] aviso: criticidade não gravada para {item.protocolo}: {e}")
        return None


def _parou_por_limite(motivo: Optional[str]) -> bool:
    """True se a leitura parou porque o teto de requisições da rodada (Acessador.max_requisicoes) acabou."""
    m = str(motivo or "")
    return m.startswith("limite:") or "limite:limite de" in m


def _retirar_novo_da_fila(sb, id_evento: str, event_id: str, criado: bool,
                          status: str, motivo: str, execucao_id: str, empresa_id: str):
    """Marca apenas evento recém-criado fora da fila; preserva decisões editoriais existentes."""
    if not criado:
        return
    db_writer.upsert_evento(sb, id_evento, {
        "status_editorial": status,
        "status_enriquecimento": motivo,
    }, execucao_id, empresa_id=empresa_id)


def _mudou_de_arquivo(sb, empresa_id: str, evento: dict, item) -> bool:
    return bool(comunicados_republicados(sb, empresa_id, [item]))


def _acrescentar_novidade(sb, evento: dict, item, extracao, empresa_id: str) -> dict:
    """Comunicado de acidente já conhecido que voltou com outro conteúdo: guarda o texto novo como evidência e marco.
    Mesmo conteúdo (mesmo hash) ou documento ilegível não gera novidade; a falha fica visível no resultado."""
    if extracao.status_processamento == "falha_extracao":
        return {"acao": "falha_extracao", "motivo": extracao.motivo_falha}
    if not extracao.texto or extracao.hash_documento == evento.get("hash_versao"):
        return {"acao": "preservado"}
    novas = novidades.registrar(sb, empresa_id, evento, [novidades.Fato(
        tipo="comunicado_atualizado", trecho=extracao.texto[:novidades.MAX_TRECHO],
        data=_parse_data_segura(item.data_publicada) if item.data_publicada else None,
        url=item.url_detalhe, hash_documento=extracao.hash_documento, orgao="SEMAD",
        identidade=extracao.hash_documento)])
    return {"acao": "novidade" if novas else "preservado", "novidades": novas}


TAMANHO_DESCRICAO = 800


def _hash_do_texto(texto: str) -> str:
    return hashlib.sha256(" ".join((texto or "").split()).casefold().encode("utf-8")).hexdigest()


def _texto_ja_registrado(sb, event_id: str, texto: Optional[str]) -> bool:
    """O evento já guarda este comunicado? Compara o texto inteiro pelo hash; nas leituras antigas, que não têm o hash,
    compara o começo guardado como evidência."""
    if not texto:
        return False
    linhas = (sb.table("evidencias").select("trecho_literal, hash_evidencia").eq("event_id", event_id)
              .eq("campo_sustentado", "descricao_literal").execute().data) or []
    com_hash = {x["hash_evidencia"] for x in linhas if x.get("hash_evidencia")}
    if com_hash:
        return _hash_do_texto(texto) in com_hash
    inicio = " ".join(dados_pessoais.sem_cpf(texto)[:TAMANHO_DESCRICAO].split())
    return any(" ".join((x.get("trecho_literal") or "").split()) == inicio for x in linhas)


def processar_item(sb, execucao_id: str, source_id: str, item: discovery.ItemInventario,
                    empresa_id: Optional[str] = None, acessador=None, config_carteira=None,
                    refazer: bool = False) -> dict:
    """Processa um item novo/alterado do inventário. Retorna um resumo da
    ação tomada para o relatório de execução. `refazer`: recálculo pedido por alguém; regrava mesmo sem texto novo."""
    t0 = time.monotonic()
    preservado = {"protocolo": item.protocolo, "acao": "preservado", "criado": False, "paginas_ocr": 0}
    evento_antigo = (novidades.evento_existente(sb, empresa_id, construir_id_evento(item.protocolo))
                     if regra_execucao.preservar_existentes() else None)
    if evento_antigo and not _mudou_de_arquivo(sb, empresa_id, evento_antigo, item):
        return preservado
    resultado_extracao = extractor.extrair(item.url_detalhe, acessador=acessador)

    if acessador is None:
        # caminho legado (sem Acessador): registro mínimo. Com Acessador, cada requisição já foi
        # registrada por completo em log_busca (status, MIME, tamanho, hash, URL final, resultado).
        db_writer.registrar_log_busca(
            sb, execucao_id, source_id, item.url_detalhe,
            codigo_http=200 if resultado_extracao.status_processamento != "falha_extracao" else None,
            hash_conteudo=resultado_extracao.hash_documento,
            erro=resultado_extracao.motivo_falha,
            empresa_id=empresa_id,
        )

    id_evento = construir_id_evento(item.protocolo)

    if resultado_extracao.status_processamento == "falha_extracao" and _parou_por_limite(resultado_extracao.motivo_falha):
        # O teto de requisições da rodada acabou antes de o documento ser aberto: isto NÃO é falha de extração.
        # Não cria evento nem registra "falha"; o item continua pendente e volta na próxima rodada.
        return {"protocolo": item.protocolo, "acao": "adiado_por_limite", "motivo": resultado_extracao.motivo_falha,
                "criado": False, "paginas_ocr": 0}

    if evento_antigo:
        return {**preservado, **_acrescentar_novidade(sb, evento_antigo, item, resultado_extracao, empresa_id),
                "paginas_ocr": resultado_extracao.paginas_processadas or 0}

    if resultado_extracao.status_processamento == "falha_extracao":
        # Carta §16: documento não abre -> preservar alerta básico, não
        # descartar o evento, encaminhar à fila manual.
        event_id, criado = db_writer.upsert_evento(sb, id_evento, {
            "titulo_fato": item.titulo_fonte,
            "municipio": item.municipio,
            "status_editorial": "em_apuracao",
            "revisao_humana": "Pendente",
            "status_enriquecimento": f"[falha de extração] {resultado_extracao.motivo_falha}",
        }, execucao_id, empresa_id=empresa_id, fonte_id=source_id)
        db_writer.upsert_m8_detalhe(sb, event_id, item.protocolo, item.ano, {
            "url_lista": (config_carteira.get("url_base") or config_carteira.get("url_secundaria")),
            "url_detalhe": item.url_detalhe,
            "status_processamento": "falha_extracao",
            "motivo_descarte": resultado_extracao.motivo_falha,
            "score_vinculo": 0,
            "faixa_vinculo": "contextual",
        }, empresa_id=empresa_id)
        # Checklist: documento não abriu -> as 12 perguntas ficam todas
        # 'requer_apuracao_humana' (nunca "não localizado" — não chegamos
        # nem a procurar no texto; checklist §Regra central). Nenhuma é
        # 'confirmado'/'nao_localizado', então não precisa de evidencia_id/
        # observacao aqui.
        _gravar_criticidade_m8(sb, event_id, item, empresa_id, "falha_extracao", "contextual", tem_evidencia=False,
                               motivo_falha=resultado_extracao.motivo_falha)
        respostas = checklist_editorial.derivar_checklist_m8(extracao_falhou=True, faixa_vinculo="contextual")
        db_writer.gravar_checklist_editorial(sb, event_id, respostas, empresa_id=empresa_id)
        # grau_completude explícito: 'Baixa' sempre que a extração falhou —
        # não pode nascer do tamanho do texto (não há texto nenhum aqui).
        db_writer.upsert_evento(sb, id_evento, {"grau_completude": "Baixa"}, execucao_id, empresa_id=empresa_id)
        db_writer.gravar_job_enriquecimento(
            sb, event_id, hash_entrada=item.hash_linha, status="pendente_revisao",
            tempo_gasto_segundos=time.monotonic() - t0,
            erro=resultado_extracao.motivo_falha, empresa_id=empresa_id,
        )
        return {"protocolo": item.protocolo, "acao": "falha_extracao", "criado": criado,
                "paginas_ocr": resultado_extracao.paginas_processadas or 0}

    item = resolver_protocolo(sb, item, resultado_extracao.texto, empresa_id, execucao_id)
    id_evento = construir_id_evento(item.protocolo)
    if regra_execucao.deve_preservar(sb, empresa_id, id_evento):  # só agora o protocolo real ficou conhecido
        evento_antigo = novidades.evento_existente(sb, empresa_id, id_evento)
        return {**preservado, "protocolo": item.protocolo, "paginas_ocr": resultado_extracao.paginas_processadas or 0,
                **_acrescentar_novidade(sb, evento_antigo, item, resultado_extracao, empresa_id)}

    if not refazer:     # a Semad devolve o mesmo comunicado com outro hash a cada leitura: quem decide é o texto
        conhecido = novidades.evento_existente(sb, empresa_id, id_evento) if empresa_id else None
        if conhecido and _texto_ja_registrado(sb, conhecido["id"], resultado_extracao.texto):
            return {**preservado, "protocolo": item.protocolo, "paginas_ocr": resultado_extracao.paginas_processadas or 0}

    if not item.municipio:      # título fora do padrão: vale o campo MUNICÍPIO do próprio comunicado
        item = replace(item, municipio=campos_comunicado.municipio_do_comunicado(resultado_extracao.texto))

    sig_vinculo = signals.extrair_signais_vinculo(resultado_extracao.texto, item.municipio or "")
    score_v, faixa_v, justificativa_v = scoring.score_vinculo(sig_vinculo)

    # Regra utilizada (proveniência) — só leitura, não decide o score:
    # se já existir uma regras_evento cadastrada para esta fonte+tipo de
    # evento, event_scores registra qual foi usada. Tipo de evento deste
    # módulo é sempre "comunicado_acidente_ambiental" (não varia por item,
    # diferente do M9A onde cada ato tem seu próprio tipo textual do SCM).
    regra = db_writer.buscar_regra_evento(sb, source_id, "comunicado_acidente_ambiental")

    campos_evento = {
        "titulo_fato": item.titulo_fonte,
        "municipio": item.municipio,
        "status_editorial": "em_apuracao",
        "revisao_humana": "Pendente",  # nunca automático — carta §14, reforçado aqui
        "url_oficial": item.url_detalhe,
        "hash_versao": resultado_extracao.hash_documento,
        "tipo_evento": "comunicado_acidente_ambiental",
    }

    detalhe_m8 = {
        "url_lista": (config_carteira.get("url_base") or config_carteira.get("url_secundaria")),
        "url_detalhe": item.url_detalhe,
        "hash_documento": resultado_extracao.hash_documento,
        "score_vinculo": score_v,
        "faixa_vinculo": faixa_v,
        "justificativa_vinculo": "; ".join(justificativa_v),
        "metodo_extracao": resultado_extracao.metodo_extracao,
        "qualidade_ocr": resultado_extracao.qualidade_ocr,
        "status_processamento": "processado" if faixa_v != "descartado" else "descartado",
        "versao_regra_score": scoring.VERSAO_REGRA_SCORE,
        "data_ultima_verificacao": datetime.now(timezone.utc).isoformat(),
    }
    # Campos estruturados do cabeçalho do comunicado (determinístico, sem IA). Só preenche o que foi lido e validado;
    # a narrativa livre não vira fato confirmado.
    campos = campos_comunicado.extrair_campos(resultado_extracao.texto)
    # Triagem pelo produto (parâmetros da carteira). Só para comunicado NOVO: evento que já existe segue o caminho de
    # antes, sem mudança de status, score ou histórico.
    parametros_triagem = triagem_produto.carregar(config_carteira)
    triagem = None
    if parametros_triagem and not novidades.evento_existente(sb, empresa_id, id_evento):
        triagem = triagem_produto.decidir(parametros_triagem, campos, resultado_extracao.texto or "", item.municipio,
                                          _processos_anm_no_municipio(sb, empresa_id))
    sem_pontos = bool(triagem and triagem.sem_pontos)      # causa e vínculo desconhecidos: nenhuma nota por presunção
    detalhe_m8.update(campos_comunicado.para_detalhe(campos))
    data_oc = campos["data_hora_ocorrencia"]
    # data_evento = data da OCORRÊNCIA (cabeçalho do comunicado; senão a dd/mm/aaaa do título). Antes só ia para a
    # criticidade e o evento ficava sem data. Data ilegível => não grava (nunca chuta).
    data_ev = _parse_data_segura(data_oc or _data_do_titulo(item.titulo_fonte) or "")
    if data_ev:
        campos_evento["data_evento"] = data_ev

    # Checklist §Inventário de documentos: um `documentos` por comunicado,
    # com proveniência própria (URL, hash, páginas) — não só o hash solto
    # dentro do detalhe do M8. Só dá pra gravar depois que o evento existe
    # (documentos.event_id referencia events.id), por isso vira uma função
    # chamada depois de cada upsert_evento abaixo, não uma linha solta aqui.
    def _finalizar_evidencias_e_checklist(event_id: str) -> str:
        """Grava documento + evidências, escreve a timeline (achado da
        auditoria: M8 nunca gravava timeline_processual) e devolve o id da
        evidência "geral" (descricao_literal) para o checklist poder
        satisfazer chk_confirmado_exige_evidencia sem inventar vínculo por
        campo específico (ver docstring de gravar_checklist_editorial)."""
        documento_id = db_writer.gravar_documento(
            sb, event_id, url=item.url_detalhe, hash_documento=resultado_extracao.hash_documento,
            status="processado", paginas_ocr=resultado_extracao.paginas_processadas,
            empresa_id=empresa_id,
        )
        evidencias = signals.extrair_evidencias_vinculo(resultado_extracao.texto, item.municipio or "")
        if faixa_v in scoring.FAIXAS_COM_GRAVIDADE:
            evidencias += signals.extrair_evidencias_gravidade(resultado_extracao.texto)
        if resultado_extracao.texto:
            evidencias.append({
                "campo": "descricao_literal",
                "trecho_literal": dados_pessoais.sem_cpf(resultado_extracao.texto)[:TAMANHO_DESCRICAO],
                "hash_evidencia": _hash_do_texto(resultado_extracao.texto),
                "palavra_gatilho": None,
            })
        gravadas = db_writer.gravar_evidencias_campo(sb, event_id, documento_id, evidencias,
                                                       metodo_extracao=resultado_extracao.metodo_extracao,
                                                       empresa_id=empresa_id)
        evidencia_geral = next((g for g in gravadas if g["campo"] == "descricao_literal"), None)
        evidencia_padrao_id = evidencia_geral["id"] if evidencia_geral else (
            gravadas[0]["id"] if gravadas else None
        )

        # Timeline (marco 'documento' — ver TIPOS_MARCO_TIMELINE em
        # db_writer.py). item.data_publicada é texto cru "como aparece na
        # página" (discovery.py), não garantidamente um formato de data
        # parseável — nunca grava um valor que não conseguimos interpretar
        # com confiança como data real (evita `date` inválido silencioso
        # no banco).
        if item.data_publicada:
            data_marco = _parse_data_segura(item.data_publicada)
            if data_marco:
                db_writer.gravar_marco_timeline(
                    sb, event_id, tipo_marco="documento", data_marco=data_marco,
                    trecho_literal=(dados_pessoais.sem_cpf(resultado_extracao.texto)[:500] if resultado_extracao.texto else None),
                    evidencia_id=evidencia_padrao_id, empresa_id=empresa_id,
                )

        return evidencia_padrao_id

    def _gravar_score_de_revisao(event_id: str, sig_gravidade, score_g, nivel_g, motivo: str):
        """Caso que vai para a revisão humana sem vínculo minerário confirmado precisa de um SCORE-M8 vigente (correção
        de 22/12/2026: a fila mostrava o score vazio). O score é só o de gravidade e o caso NÃO fica selecionável para a
        fila da IA: quem decide é a revisão humana."""
        score_norm_rev = scoring.calcular_score_normalizado(score_g)
        memoria_vinculo_rev = scoring.montar_memoria_calculo_vinculo(sig_vinculo, justificativa_v)
        memoria_gravidade_rev = scoring.montar_memoria_calculo_gravidade(sig_gravidade)
        db_writer.gravar_score(
            sb, event_id, score_bruto=score_g,
            prioridade=carteira_config.prioridade_por_score(score_norm_rev, config_carteira),
            componentes={"score_vinculo": score_v, "faixa_vinculo": faixa_v,
                         "score_gravidade": score_g, "nivel_gravidade": nivel_g,
                         "dano_risco": round(score_norm_rev, 2),
                         "score_dano_risco": round(score_norm_rev, 2),
                         "vinculo_minerario_confirmado": False,
                         **_impactos_possiveis(sig_gravidade),
                         "elegibilidade_fila_editorial": {"selecionavel": False, "motivo": motivo}},
            empresa_id=empresa_id,
            score_normalizado=score_norm_rev,
            regra_evento_id=regra["id"] if regra else None,
            regra_evento_versao=regra["versao"] if regra else None,
            gatilhos_aplicados={**memoria_vinculo_rev["gatilhos_aplicados"],
                                **memoria_gravidade_rev["gatilhos_aplicados"]},
            redutores_aplicados=memoria_vinculo_rev["redutores_aplicados"],
            piso_aplicado=memoria_vinculo_rev["piso_aplicado"],
            teto_aplicado=memoria_vinculo_rev["teto_aplicado"],
        )

    if faixa_v == "descartado":
        # O vínculo minerário fraco não deve apagar um sinal relevante de
        # dano ambiental/social. Calcular a gravidade antes de descartar para
        # encaminhar ocorrências com evidência textual de impacto à revisão
        # humana, sem afirmar que a mineração foi responsável pelo acidente.
        sig_gravidade = signals.extrair_signais_gravidade(resultado_extracao.texto)
        score_g, nivel_g = scoring.score_gravidade(sig_gravidade)
        impacto_sinalizado = any((
            sig_gravidade.atingiu_ou_pode_atingir_curso_dagua,
            sig_gravidade.ultrapassou_limites_operacao,
            sig_gravidade.rejeito_ou_produto_perigoso_ou_volume_significativo,
            sig_gravidade.risco_estrutural_ou_interrupcao_abastecimento,
            sig_gravidade.vitimas_evacuacao_bloqueio_ou_risco_comunidade,
            sig_gravidade.suspeita_rompimento,
            sig_gravidade.possiveis,
        ))
        # Com a triagem da carteira, gravidade ambiental sozinha não leva o caso à fila: é preciso vínculo minerário,
        # comprovado ou a confirmar. Sem a triagem configurada, vale o encaminhamento por impacto.
        encaminhar_revisao = triagem.encaminhar if triagem else impacto_sinalizado
        if sem_pontos:
            pass        # nem nota de gravidade nem motivo de descarte: o motivo de apurar fica no evento
        elif encaminhar_revisao:
            detalhe_m8.update({"score_gravidade": score_g, "nivel_gravidade": nivel_g})
        else:
            detalhe_m8["motivo_descarte"] = "; ".join(justificativa_v) or "score de vínculo abaixo de 2"
            if triagem:
                detalhe_m8["motivo_descarte"] += f"; {triagem.texto} Gravidade ambiental lida no texto: {score_g:g} ({nivel_g})."

        campos_evento_saida = dict(campos_evento)
        status_saida = "em_apuracao" if encaminhar_revisao else "descartado"
        if triagem:
            # O status só é aceito na CRIAÇÃO (depois ele é da pessoa que revisa, ver upsert_evento). Mudá-lo em seguida
            # não tinha efeito: o comunicado novo sem vínculo nascia e ficava "em_apuracao", na fila.
            campos_evento_saida["status_editorial"] = status_saida
        if encaminhar_revisao:
            campos_evento_saida["status_enriquecimento"] = triagem.texto if triagem else (
                "Revisão humana: sinal de impacto ambiental/social; vínculo minerário não confirmado."
            )
        event_id, criado = db_writer.upsert_evento(
            sb, id_evento, campos_evento_saida, execucao_id, empresa_id=empresa_id, fonte_id=source_id
        )
        motivo_saida = triagem.texto if triagem else (
            "Sinal de impacto ambiental/social identificado; confirmar natureza do impacto e vínculo minerário."
            if encaminhar_revisao else
            "Vínculo minerário abaixo do piso do M8; score e evidências preservados no histórico."
        )
        _retirar_novo_da_fila(sb, id_evento, event_id, criado, status_saida,
                              motivo_saida, execucao_id, empresa_id)
        db_writer.upsert_m8_detalhe(sb, event_id, item.protocolo, item.ano, detalhe_m8, empresa_id=empresa_id)
        if encaminhar_revisao and not sem_pontos:
            _gravar_score_de_revisao(event_id, sig_gravidade, score_g, nivel_g,
                                     "revisao_humana_vinculo_nao_confirmado")
        _gravar_criticidade_m8(sb, event_id, item, empresa_id, "descartado", faixa_v,
                               sig_gravidade=None if sem_pontos else sig_gravidade, score_g=None if sem_pontos else score_g,
                               data_ocorrencia=data_oc)
        evidencia_padrao_id = _finalizar_evidencias_e_checklist(event_id)
        respostas = checklist_editorial.derivar_checklist_m8(
            extracao_falhou=False, faixa_vinculo=faixa_v,
            empresa_citada=None, local_descrito=item.municipio, municipio=item.municipio,
            descricao_literal=(resultado_extracao.texto or None),
        )
        db_writer.gravar_checklist_editorial(sb, event_id, respostas, empresa_id=empresa_id,
                                              evidencia_padrao_id=evidencia_padrao_id)
        db_writer.upsert_evento(sb, id_evento, {
            "grau_completude": checklist_editorial.calcular_grau_completude(respostas),
        }, execucao_id, empresa_id=empresa_id)
        db_writer.gravar_job_enriquecimento(
            sb, event_id, hash_entrada=resultado_extracao.hash_documento, status="concluido",
            tempo_gasto_segundos=time.monotonic() - t0, empresa_id=empresa_id,
        )
        return {"protocolo": item.protocolo,
                "acao": "revisao_humana" if encaminhar_revisao else "descartado",
                "faixa": faixa_v, "impacto_sinalizado": impacto_sinalizado, "criado": criado,
                "triagem_produto": triagem.motivo if triagem else None,
                "paginas_ocr": resultado_extracao.paginas_processadas or 0}

    # faixa 'contextual' fica no histórico sem alerta automático (carta §8);
    # 'provavel'/'confirmado' seguem para score de gravidade (carta §5 passo 9).
    if faixa_v in scoring.FAIXAS_COM_GRAVIDADE:
        sig_gravidade = signals.extrair_signais_gravidade(resultado_extracao.texto)
        score_g, nivel_g = scoring.score_gravidade(sig_gravidade)
        detalhe_m8["score_gravidade"] = score_g
        detalhe_m8["nivel_gravidade"] = nivel_g
        score_norm_base = scoring.calcular_score_normalizado(score_g)
        # A gravidade do acidente é o componente observável de dano/risco neste
        # coletor. As demais dimensões da carteira não são inferidas a partir
        # desse score agregado.
        score_carteira, pesos_nao_aplicados = carteira_config.score_ponderado(
            score_norm_base, {"score_gravidade": score_norm_base,
                              "dano_risco": score_norm_base,
                              "score_dano_risco": score_norm_base}, config_carteira)
        if pesos_nao_aplicados:
            print(f"[M8] componentes ponderados não disponíveis: {pesos_nao_aplicados}; caso fica fora da fila ativa")
        prioridade = carteira_config.prioridade_por_score(score_carteira, config_carteira)
        criterio_ok, criterios_pendentes = carteira_config.criterios_atendidos({
            "titulo_fato": item.titulo_fonte,
            "municipio": item.municipio,
            "tipo_evento": "comunicado_acidente_ambiental",
        }, config_carteira)
        elegivel_fila = (faixa_v in scoring.FAIXAS_COM_GRAVIDADE and prioridade in scoring.PRIORIDADES_FILA
                         and criterio_ok and not pesos_nao_aplicados)
        if faixa_v not in scoring.FAIXAS_COM_GRAVIDADE:
            motivo_fila = "vinculo_nao_suficiente"
        elif not criterio_ok:
            motivo_fila = "criterio_da_carteira_nao_atendido:" + ",".join(criterios_pendentes)
        elif prioridade not in scoring.PRIORIDADES_FILA:
            motivo_fila = "abaixo_das_bandas_A_B_da_carteira"
        elif pesos_nao_aplicados:
            motivo_fila = "componentes_ponderados_indisponiveis:" + ",".join(pesos_nao_aplicados)
        else:
            motivo_fila = "prioridade_A_B_pelas_bandas_da_carteira"
        detalhe_m8.update({"score_normalizado_carteira": round(score_carteira, 2),
                           "prioridade_carteira": prioridade,
                           "criterios_carteira_atendidos": criterio_ok,
                           "criterios_carteira_pendentes": criterios_pendentes,
                           "pesos_carteira_nao_aplicados": pesos_nao_aplicados})
        detalhe_m8["elegibilidade_fila_editorial"] = {"selecionavel": elegivel_fila, "motivo": motivo_fila}

        event_id, criado = db_writer.upsert_evento(sb, id_evento, campos_evento, execucao_id, empresa_id=empresa_id,
                                                   fonte_id=source_id)
        # Com a triagem, vínculo provável ou confirmado fica fora da seleção automática, mas na revisão humana, com o
        # motivo escrito. Filtro de verdade da carteira (município, por exemplo) segue o caminho de antes.
        revisar_vinculo = bool(not elegivel_fila and criterio_ok and (triagem or sig_gravidade.possiveis))
        if revisar_vinculo:
            motivo_revisao = (triagem.texto if triagem and triagem.encaminhar else f"Revisão humana: vínculo minerário {faixa_v} pela régua do M8.") \
                + _texto_dos_possiveis(sig_gravidade)
            _retirar_novo_da_fila(sb, id_evento, event_id, criado, "em_apuracao", motivo_revisao, execucao_id, empresa_id)
        elif not elegivel_fila:
            _retirar_novo_da_fila(sb, id_evento, event_id, criado, "arquivado",
                                  f"Fora da fila ativa: {motivo_fila}. Score de gravidade={score_g}; prioridade={prioridade}.",
                                  execucao_id, empresa_id)
        triagem_carta = _triagem_carta_m8(item, resultado_extracao.texto or "")
        db_writer.upsert_m8_detalhe(sb, event_id, item.protocolo, item.ano, detalhe_m8, empresa_id=empresa_id)

        memoria_vinculo = scoring.montar_memoria_calculo_vinculo(sig_vinculo, justificativa_v)
        memoria_gravidade = scoring.montar_memoria_calculo_gravidade(sig_gravidade)
        db_writer.gravar_score(
            sb, event_id, score_bruto=score_g, prioridade=prioridade,
            componentes={"triagem_carta": triagem_carta, "score_vinculo": score_v, "faixa_vinculo": faixa_v,
                         "score_gravidade": score_g, "nivel_gravidade": nivel_g,
                         "dano_risco": round(score_norm_base, 2),
                         "score_dano_risco": round(score_norm_base, 2),
                         "pesos_carteira_nao_aplicados": pesos_nao_aplicados,
                         **_impactos_possiveis(sig_gravidade),
                         "elegibilidade_fila_editorial": {"selecionavel": elegivel_fila, "motivo": motivo_fila}},
            empresa_id=empresa_id,
            score_normalizado=score_carteira,
            regra_evento_id=regra["id"] if regra else None,
            regra_evento_versao=regra["versao"] if regra else None,
            # gatilhos/redutores/piso/teto: gravidade não tem redutor/piso/teto
            # próprio (Carta §9), então combino os dois blocos de memória —
            # gatilhos_aplicados junta vínculo+gravidade (as duas pontuações
            # que compõem esta decisão), o resto vem só de gravidade.
            gatilhos_aplicados={**memoria_vinculo["gatilhos_aplicados"], **memoria_gravidade["gatilhos_aplicados"]},
            redutores_aplicados=memoria_vinculo["redutores_aplicados"],
            piso_aplicado=memoria_vinculo["piso_aplicado"],
            teto_aplicado=memoria_vinculo["teto_aplicado"],
        )
        _gravar_criticidade_m8(sb, event_id, item, empresa_id, "processado", faixa_v,
                                        sig_gravidade=sig_gravidade, score_g=score_g, data_ocorrencia=data_oc)
        evidencia_padrao_id = _finalizar_evidencias_e_checklist(event_id)

        antecedentes = db_writer.buscar_antecedentes_m8(
            sb, event_id, empresa_citada=None, mina_unidade=None,
        )  # TODO: empresa_citada/mina_unidade ainda não vêm de discovery/signals — ver aviso no topo de discovery.py
        if antecedentes:
            db_writer.gravar_eventos_relacionados(sb, event_id, antecedentes, empresa_id=empresa_id)

        respostas = checklist_editorial.derivar_checklist_m8(
            extracao_falhou=False, faixa_vinculo=faixa_v,
            empresa_citada=None, local_descrito=item.municipio, municipio=item.municipio,
            descricao_literal=(resultado_extracao.texto or None),
            score_gravidade_calculado=True, teve_antecedentes=bool(antecedentes),
        )
        db_writer.gravar_checklist_editorial(sb, event_id, respostas, prioridade=prioridade, empresa_id=empresa_id,
                                              evidencia_padrao_id=evidencia_padrao_id)
        db_writer.upsert_evento(sb, id_evento, {
            "grau_completude": checklist_editorial.calcular_grau_completude(respostas),
        }, execucao_id, empresa_id=empresa_id)
        db_writer.gravar_job_enriquecimento(
            sb, event_id, hash_entrada=resultado_extracao.hash_documento, status="concluido",
            tempo_gasto_segundos=time.monotonic() - t0, empresa_id=empresa_id,
        )
        return {"protocolo": item.protocolo, "acao": "processado" if elegivel_fila else "revisao_humana" if revisar_vinculo else "arquivado",
                "faixa": faixa_v, "triagem_produto": triagem.motivo if triagem else None,
                "score_vinculo": score_v, "score_gravidade": score_g, "score_normalizado_carteira": score_carteira, "prioridade": prioridade,
                "selecionavel_fila": elegivel_fila, "motivo_fila": motivo_fila, "criado": criado,
                "paginas_ocr": resultado_extracao.paginas_processadas or 0}

    # contextual
    revisar_vinculo = bool(triagem and triagem.encaminhar)
    if triagem and not revisar_vinculo:
        campos_evento["status_editorial"] = "arquivado"   # só vale na criação, como no descarte acima
    event_id, criado = db_writer.upsert_evento(sb, id_evento, campos_evento, execucao_id, empresa_id=empresa_id,
                                               fonte_id=source_id)
    sig_gravidade = score_g = None
    if revisar_vinculo:
        sig_gravidade = signals.extrair_signais_gravidade(resultado_extracao.texto)
        score_g, nivel_g = scoring.score_gravidade(sig_gravidade)
        if not sem_pontos:
            detalhe_m8.update({"score_gravidade": score_g, "nivel_gravidade": nivel_g})
        _retirar_novo_da_fila(sb, id_evento, event_id, criado, "em_apuracao", triagem.texto, execucao_id, empresa_id)
        if sem_pontos:
            sig_gravidade = score_g = None
        else:
            _gravar_score_de_revisao(event_id, sig_gravidade, score_g, nivel_g, "revisao_humana_" + triagem.motivo)
    else:
        _retirar_novo_da_fila(sb, id_evento, event_id, criado, "arquivado",
                              "Vínculo contextual (score abaixo do piso provável do M8); mantido no histórico.",
                              execucao_id, empresa_id)
    db_writer.upsert_m8_detalhe(sb, event_id, item.protocolo, item.ano, detalhe_m8, empresa_id=empresa_id)
    _gravar_criticidade_m8(sb, event_id, item, empresa_id, "processado", faixa_v,
                           sig_gravidade=sig_gravidade, score_g=score_g, data_ocorrencia=data_oc)
    evidencia_padrao_id = _finalizar_evidencias_e_checklist(event_id)
    respostas = checklist_editorial.derivar_checklist_m8(
        extracao_falhou=False, faixa_vinculo=faixa_v,
        empresa_citada=None, local_descrito=item.municipio, municipio=item.municipio,
        descricao_literal=(resultado_extracao.texto or None),
    )
    db_writer.gravar_checklist_editorial(sb, event_id, respostas, empresa_id=empresa_id,
                                          evidencia_padrao_id=evidencia_padrao_id)
    db_writer.upsert_evento(sb, id_evento, {
        "grau_completude": checklist_editorial.calcular_grau_completude(respostas),
    }, execucao_id, empresa_id=empresa_id)
    db_writer.gravar_job_enriquecimento(
        sb, event_id, hash_entrada=resultado_extracao.hash_documento, status="concluido",
        tempo_gasto_segundos=time.monotonic() - t0, empresa_id=empresa_id,
    )
    return {"protocolo": item.protocolo, "acao": "revisao_humana" if revisar_vinculo else "contextual", "faixa": faixa_v,
            "score_vinculo": score_v, "selecionavel_fila": False,
            "triagem_produto": triagem.motivo if triagem else None,
            "motivo_fila": "vinculo_contextual", "criado": criado,
            "paginas_ocr": resultado_extracao.paginas_processadas or 0}


PROCESSADOS_FINAIS = ("processado", "descartado")


def carregar_processados(sb, empresa_id: str) -> set:
    """(protocolo, ano) já processados com documento e hash gravados. Esses itens NÃO são baixados nem
    reanalisados de novo (zero requisição, zero OCR, zero IA) — só falhas/pendências voltam à fila."""
    # só o que foi processado PARA ESTA EMPRESA conta: o que outra empresa já processou não dispensa a coleta daqui
    r = sb.table("m8_acidentes_detalhe").select("protocolo_semad, ano, status_processamento, hash_documento, url_detalhe").eq("empresa_id", empresa_id).execute()
    saida = set()
    for x in (r.data or []):
        if str(x.get("protocolo_semad") or "").startswith("arq"):
            continue    # protocolo ainda provisório: volta à fila para o protocolo real ser lido do texto
        if x.get("status_processamento") in PROCESSADOS_FINAIS and x.get("hash_documento"):
            saida.add((x["protocolo_semad"], x["ano"]))
            # a lista pode continuar oferecendo o comunicado só pelo id do arquivo (identificador provisório):
            # o id está na url_detalhe, então o item continua reconhecido como já processado
            m_id = re.search(r"view_file/(\d+)", x.get("url_detalhe") or "")
            if m_id:
                saida.add((f"arq{m_id.group(1)}", x["ano"]))
    return saida


def carregar_existentes(sb, empresa_id: str) -> set:
    """(protocolo, ano) de TODOS os comunicados M8 que já existem no banco para esta empresa, em qualquer status
    (inclusive falha de extração). Serve ao modo --somente-existentes: atualizar o que já está lá, sem criar evento
    novo. Como em carregar_processados, o id do arquivo na url_detalhe também vale (identificador provisório arq<id>)."""
    if not empresa_id:
        raise RuntimeError("carregar_existentes exige empresa_id (isolamento por empresa).")
    r = sb.table("m8_acidentes_detalhe").select("protocolo_semad, ano, url_detalhe").eq("empresa_id", empresa_id).execute()
    saida = set()
    for x in (r.data or []):
        if x.get("protocolo_semad") is not None and x.get("ano") is not None:
            saida.add((str(x["protocolo_semad"]), x["ano"]))
        m_id = re.search(r"view_file/(\d+)", x.get("url_detalhe") or "")
        if m_id and x.get("ano") is not None:
            saida.add((f"arq{m_id.group(1)}", x["ano"]))
    return saida


def comunicados_republicados(sb, empresa_id: str, conhecidos: list) -> list:
    """Comunicado já processado que a Semad passou a oferecer em OUTRO arquivo (retificação, complemento). Só estes
    são abertos de novo; o que continua no mesmo arquivo segue sem requisição. Sem arquivo anterior conhecido não há
    como comparar, e o item fica como está."""
    r = (sb.table("m8_acidentes_detalhe").select("protocolo_semad, ano, url_detalhe").eq("empresa_id", empresa_id).execute())
    arquivos: dict = {}
    for x in r.data or []:
        m_id = re.search(r"view_file/(\d+)", x.get("url_detalhe") or "")
        if m_id:
            arquivos.setdefault((str(x["protocolo_semad"]), x["ano"]), set()).add(m_id.group(1))
    r = (sb.table("documentos").select("url").eq("empresa_id", empresa_id).eq("tipo", "novidade_material").execute())
    todos = set().union(*arquivos.values()) if arquivos else set()
    todos |= {m.group(1) for x in r.data or [] if (m := re.search(r"view_file/(\d+)", x.get("url") or ""))}
    return [it for it in conhecidos if it.id_arquivo and (it.protocolo, it.ano) in arquivos and str(it.id_arquivo) not in todos]


def separar_conhecidos(itens, processados: set):
    novos, conhecidos = [], []
    for it in itens:
        (conhecidos if (it.protocolo, it.ano) in processados else novos).append(it)
    return novos, conhecidos


def _flags_do_resultado(r: dict) -> dict:
    return pre_ia.flags_m8(extracao_falhou=(r["acao"] == "falha_extracao"), faixa_vinculo=r.get("faixa") or "contextual",
                           hash_documento=None, hash_documento_anterior=None)


def contagens_log_coleta(resumo: dict, resultados: list, filtrados: int) -> dict:
    """Linha do log_coleta. O banco exige (chk_analisados_soma): analisados = identicos + atualizados + novos
    + duplicatas + descartados. Por isso os baldes são DISJUNTOS, calculados do resultado de cada item
    (falha/erro ficam só em `erros`, fora de `analisados`; `resumo["novos"]/["atualizados"]` não servem
    porque também contam descartados e falhas de extração)."""
    novos = atualizados = descartados = 0
    for r in resultados:
        acao = r.get("acao")
        if acao in ("falha_extracao", "erro") or "erro" in r:
            continue
        if acao == "descartado":
            descartados += 1
        elif r.get("criado"):
            novos += 1
        else:
            atualizados += 1
    identicos = resumo["identicos"]
    return {"brutos": resumo["brutos"], "filtrados": filtrados,
            "analisados": identicos + atualizados + novos + descartados,
            "novos": novos, "atualizados": atualizados, "identicos": identicos,
            "descartados": descartados, "erros": resumo["erros"]}


def run(ambiente: str = "piloto", limite: int = None, reverificar: bool = False, sb=None,
        sessao_http=None, env=None, empresa_id: str = None, carteira_id: str = None,
        max_requisicoes: Optional[int] = None, janela_dias: Optional[int] = None, hoje=None,
        somente_existentes: bool = False, somente_protocolos: Optional[list] = None):
    """somente_protocolos: lista de "NNN/AAAA"; se dada, só esses comunicados são abertos (recálculo pontual).
    somente_existentes: só atualiza comunicados que JÁ existem no banco; comunicado novo da lista é ignorado
    (contado em `ignorados_por_nao_existirem`) e nenhum evento é criado."""
    etapas = diagnostico.Etapas("M8")
    contador = pre_ia.ContadorPreIa()
    resumo = {"brutos": 0, "novos": 0, "atualizados": 0, "identicos": 0,
              "descartados": 0, "erros": 0, "processados": 0, "adiados_por_limite": 0, "fora_da_janela": 0, "ignorados_por_nao_existirem": 0,
              # Custo/processamento — este coletor não chama IA (classificação por sinais/regex);
              # os contadores pre_ia_* dizem quantos registros SERIAM elegíveis e por que os demais foram dispensados.
              "documentos_processados": 0, "paginas_ocr_total": 0,
              "chamadas_ia": 0, "tokens_ia": 0, "custo_estimado_reais": 0.0}
    resultados = []
    execucao_id = None
    acessador = None

    def finalizar(status):
        nonlocal execucao_id
        resumo.update(contador.resumo())
        resumo["diagnostico_etapas"] = etapas.registro
        resumo["barreiras_de_acesso"] = acessador.barreiras if acessador is not None else []
        if execucao_id:
            try:
                db_writer.finalizar_execucao(sb, execucao_id, totais=resumo, status_final=status)
            except Exception as e:   # não esconde a causa original
                print(f"[M8] aviso: não consegui finalizar a execução: {e}")
        etapas.gravar_resumo_job()

    try:
        with etapas.etapa("ambiente"):
            print("[M8] ambiente:", diagnostico.checar_ambiente(env))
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
            print(f"[M8] escopo: empresa={empresa_id} carteira={carteira_id}")
            triagem = triagem_produto.carregar(config_carteira)   # parâmetro inválido para a coleta aqui, antes de ler a fonte
            print(f"[M8] triagem por produto: {triagem['versao'] if triagem else 'não configurada nesta carteira'}")
            descritivos = [c for c in carteira_config.criterios_descritivos(config_carteira) if c != triagem_produto.CHAVE]
            if descritivos:
                resumo["criterios_da_carteira_para_triagem_humana"] = descritivos
            print(f"[M8] regras da carteira={config_carteira['nome']!r}; bandas={config_carteira['bandas']}; pesos={len(config_carteira['pesos'])}")
            print("[M8] rota:", rotas.descricao_da_rota("M8"))
        with etapas.etapa("criar_execucao"):
            id_execucao = f"M8-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
            execucao_id = db_writer.criar_execucao(sb, id_execucao, ambiente=ambiente, empresa_id=empresa_id, carteira_id=carteira_id)

        def sink(reg):
            reg["versao_rotas"] = rotas.VERSAO_ROTAS
            try:
                log_busca.gravar(sb, reg, execucao_id, source_id, empresa_id)
            except Exception as e:
                print(f"[M8] aviso: log_busca não gravado ({e})")

        acessador = acesso.Acessador("M8", source_id=source_id, sink=sink, session=sessao_http,
                                     **({"max_requisicoes": max_requisicoes} if max_requisicoes else {}))

        with etapas.etapa("descoberta"):
            url_cadastrada = config_carteira.get("url_base") or config_carteira.get("url_secundaria")
            from datetime import date as _date
            urls_anuais = discovery.urls_paginas_anuais(url_cadastrada, hoje or _date.today())
            print(f"[M8] páginas anuais a ler: {urls_anuais}")
            inventario, outras, falhas = [], [], []
            for url_lista in urls_anuais:
                # Com mais de uma página (virada do ano), uma página que falhe não derruba a outra; a etapa
                # só falha se NENHUMA página trouxer comunicados. Com uma página só, o erro sobe como antes.
                try:
                    resp = acessador.get(url_lista, metodo_acesso="m8_descoberta")
                    print(f"[M8] página anual: status={resp.status} mime={resp.content_type} bytes={len(resp.corpo)} url_final={resp.url_final}")
                    inv_ano = discovery.parse_inventario(resp.texto, base_url=resp.url_final)
                    if not inv_ano:
                        trecho = " ".join(resp.texto[:600].split())[:200]
                        raise diagnostico.ErroEtapa(
                            "descoberta", "a página foi aberta mas nenhum comunicado (cartão com protocolo/link) foi reconhecido",
                            f"a estrutura da página mudou ou a resposta não é a lista; discovery.py precisa ser revisto. Início da página: {trecho!r}")
                except Exception as e:
                    if len(urls_anuais) == 1:
                        raise
                    falhas.append(e)
                    print(f"[M8] aviso: página anual {url_lista} sem comunicados ({e}); sigo com as demais")
                    continue
                vistos_ano = {(it.protocolo, it.ano) for it in inventario}
                inventario.extend(it for it in inv_ano if (it.protocolo, it.ano) not in vistos_ano)
                total = discovery.total_informado(resp.texto)
                outras_ano = discovery.urls_outras_paginas(resp.texto, base_url=resp.url_final)
                outras.extend(outras_ano)
                print(f"[M8] página 1 de {url_lista}: {len(inv_ano)} comunicados; a SEMAD informa {total} no total; {len(outras_ano)} outras páginas")
            if not inventario:
                raise falhas[0]
            # Com `limite` (piloto) não percorre a lista inteira: abre mais páginas só enquanto faltarem itens
            # ainda não processados para completar o limite. Sem limite, percorre todas (a lista é pequena).
            processados_previos = set() if reverificar else carregar_processados(sb, empresa_id)
            def pendentes(inv):
                return sum(1 for it in inv if (it.protocolo, it.ano) not in processados_previos)
            vistos_chaves = {(it.protocolo, it.ano) for it in inventario}
            for url_p in outras:
                if limite and pendentes(inventario) >= limite:
                    break
                try:
                    rp = acessador.get(url_p, metodo_acesso="m8_descoberta")
                except Exception as e:
                    print(f"[M8] aviso: página da lista não abriu ({e}); sigo com o que já foi lido")
                    break
                novos_p = [it for it in discovery.parse_inventario(rp.texto, base_url=rp.url_final)
                           if (it.protocolo, it.ano) not in vistos_chaves]
                vistos_chaves.update((it.protocolo, it.ano) for it in novos_p)
                inventario.extend(novos_p)
            resumo["brutos"] = len(inventario)
            print(f"[M8] inventário: {len(inventario)} comunicados lidos ({pendentes(inventario)} ainda não processados)")

        with etapas.etapa("comparacao_e_deduplicacao"):
            comparacao = discovery.comparar_com_inventario_anterior(inventario, {})
            processados = processados_previos
            a_proc, conhecidos = separar_conhecidos(comparacao["novos"] + comparacao["alterados"], processados)
            if regra_execucao.preservar_existentes() and conhecidos:
                republicados = comunicados_republicados(sb, empresa_id, conhecidos)
                a_proc += republicados
                conhecidos = [it for it in conhecidos if it not in republicados]
                resumo["republicados"] = len(republicados)
            for _ in conhecidos:
                contador.registrar(pre_ia.flags_m8(extracao_falhou=False, faixa_vinculo="provavel", hash_documento=None,
                                                   hash_documento_anterior=None, ja_processado=True))
            if somente_existentes:
                existentes = carregar_existentes(sb, empresa_id)
                mantidos = [it for it in a_proc if (it.protocolo, it.ano) in existentes]
                resumo["ignorados_por_nao_existirem"] = len(a_proc) - len(mantidos)
                a_proc = mantidos
                print(f"[M8] somente existentes: {len(mantidos)} comunicados já no banco serão atualizados; "
                      f"{resumo['ignorados_por_nao_existirem']} novos ignorados (nenhum evento será criado)")
            if somente_protocolos:
                alvo, ids_arquivo = alvos_protocolos(sb, empresa_id, somente_protocolos)
                antes = len(a_proc)
                a_proc = [it for it in a_proc
                          if _chave_protocolo(f"{it.protocolo}/{it.ano}") in alvo
                          or (it.id_arquivo and str(it.id_arquivo) in ids_arquivo)]
                print(f"[M8] somente protocolos {sorted(alvo)} (arquivos {sorted(ids_arquivo)}): "
                      f"{len(a_proc)} de {antes} comunicados serão abertos")
            if janela_dias:
                # Opcional (--janela-dias): não gasta requisições abrindo comunicados mais velhos que a janela
                # (a régua CRIT já os deixaria abaixo de MEDIA). Item sem data legível é mantido. Nada é apagado.
                from datetime import date, timedelta
                corte = (hoje or date.today()) - timedelta(days=janela_dias)
                dentro = []
                for it in a_proc:
                    d = crit_mod._para_data(_data_do_titulo(it.titulo_fonte) or it.data_publicada)
                    if d is None or d >= corte:
                        dentro.append(it)
                resumo["fora_da_janela"] = len(a_proc) - len(dentro)
                a_proc = dentro
                print(f"[M8] janela de {janela_dias} dias: {resumo['fora_da_janela']} comunicados mais antigos que {corte} não serão abertos")
            itens_a_processar = a_proc[:limite] if limite else a_proc
            resumo["identicos"] = len(comparacao["identicos"]) + len(conhecidos)

        with etapas.etapa("processamento"):
            for item in itens_a_processar:
                try:
                    r = processar_item(sb, execucao_id, source_id, item, empresa_id=empresa_id,
                                       acessador=acessador, config_carteira=config_carteira,
                                       **({"refazer": True} if reverificar or somente_existentes or somente_protocolos else {}))
                    if r["acao"] == "adiado_por_limite":
                        # sem requisições sobrando: os demais também ficariam sem abrir. Para a rodada sem criar
                        # "falhas" falsas; o restante entra na próxima (ver --max-requisicoes).
                        resumo["adiados_por_limite"] = 1 + sum(1 for _ in itens_a_processar[itens_a_processar.index(item) + 1:])
                        print(f"[M8] teto de {acessador.max_requisicoes} requisições da rodada atingido; "
                              f"{resumo['adiados_por_limite']} comunicados ficam para a próxima rodada (nenhum marcado como falha)")
                        break
                    if r["acao"] == "preservado":
                        resumo["identicos"] += 1
                        resumo["preservados"] = resumo.get("preservados", 0) + 1
                        continue
                    if r["acao"] == "novidade":
                        resumo.setdefault("novidades", []).extend(r["novidades"])
                    resultados.append(r)
                    contador.registrar(_flags_do_resultado(r))
                    if r["acao"] == "falha_extracao":
                        resumo["erros"] += 1
                    elif r["acao"] in ("descartado", "arquivado"):
                        resumo["descartados"] += 1
                    else:
                        resumo["processados"] += 1
                    resumo["novos" if r.get("criado") else "atualizados"] += 1
                    resumo["documentos_processados"] += 1
                    if r.get("paginas_ocr"):
                        resumo["paginas_ocr_total"] += r["paginas_ocr"]
                except Exception as e:
                    resumo["erros"] += 1
                    resultados.append({"protocolo": item.protocolo, "acao": "erro", "erro": str(e)})
                if acessador.barreiras and acessador.barreiras[-1]["status_http"] in (401, 403, 429):
                    # barreira em requisição desta rodada: não insistir nos demais itens da mesma fonte
                    print("[M8] barreira de acesso detectada; interrompendo a rodada sem contornar")
                    break

        with etapas.etapa("registro_final"):
            db_writer.registrar_log_coleta(sb, execucao_id, source_id,
                                           contagens_log_coleta(resumo, resultados, len(itens_a_processar)),
                                           empresa_id=empresa_id)
        finalizar("concluída")

    except Exception as e:
        resumo["falha"] = str(e)
        finalizar("falha")
        print(f"[M8] FALHA: {e}")
        raise

    return {"id_execucao": id_execucao, "resumo": resumo, "resultados": resultados}


# Quantos comunicados com falha de leitura a rodada tolera sem ficar vermelha. Acima disso (ou se nenhum
# comunicado foi lido, ou se houve erro inesperado), a rodada falha: pode ser mudança no site da SEMAD.
MAX_FALHAS_EXTRACAO_TOLERADAS = 2
MAX_FALHAS_EXTRACAO_TOLERADAS = cartas_config.valor("acidentes-ambientais", "modulos.M8.execucao.max_falhas_extracao_toleradas", MAX_FALHAS_EXTRACAO_TOLERADAS)


def codigo_saida(resumo: dict, resultados: list) -> tuple:
    """Decide se a rodada termina vermelha. Devolve (codigo, avisos).

    Um ou dois comunicados que não abrem (PDF ilegível, arquivo quebrado na origem) NÃO derrubam a rodada:
    viram aviso no resumo do GitHub, com o protocolo, e continuam marcados como falha_extracao no banco.
    Fica vermelha quando: houve erro inesperado (exceção) em algum item; mais de MAX_FALHAS_EXTRACAO_TOLERADAS
    comunicados falharam na leitura; ou todos os comunicados abertos falharam."""
    falhas = [r.get("protocolo") for r in resultados if r.get("acao") == "falha_extracao"]
    inesperados = [r.get("protocolo") for r in resultados if r.get("acao") == "erro"]
    abertos = len(resultados)
    if not falhas and not inesperados and resumo.get("erros", 0) == 0:
        return 0, []
    avisos = []
    if falhas:
        avisos.append(f"{len(falhas)} comunicado(s) sem leitura (falha_extracao): {', '.join(map(str, falhas))}")
    if inesperados:
        avisos.append(f"{len(inesperados)} erro(s) inesperado(s): {', '.join(map(str, inesperados))}")
    if inesperados or len(falhas) > MAX_FALHAS_EXTRACAO_TOLERADAS or (abertos and len(falhas) == abertos):
        return 1, avisos
    return 0, avisos


def alvos_protocolos(sb, empresa_id: str, protocolos) -> tuple:
    """Para o recálculo pontual: chaves 'NNN/AAAA' pedidas e os ids de arquivo (view_file/<id>) que o banco já
    tem para esses protocolos. Na lista da SEMAD o cartão pode vir sem o protocolo (identificador provisório
    arq<id>), então o id do arquivo também identifica o comunicado."""
    alvo = {_chave_protocolo(p) for p in protocolos}
    ids = set()
    if empresa_id:
        r = sb.table("m8_acidentes_detalhe").select("protocolo_semad, ano, url_detalhe").eq("empresa_id", empresa_id).execute()
        for x in (r.data or []):
            if x.get("protocolo_semad") is None or x.get("ano") is None:
                continue
            if _chave_protocolo(f"{x['protocolo_semad']}/{x['ano']}") in alvo:
                m_id = re.search(r"view_file/(\d+)", x.get("url_detalhe") or "")
                if m_id:
                    ids.add(m_id.group(1))
    return alvo, ids


def _chave_protocolo(texto) -> str:
    """'257/2026', ' 0257 / 2026 ' -> '257/2026'."""
    num, _, ano = str(texto).strip().partition("/")
    num = num.strip().lstrip("0") or "0"
    return f"{num}/{ano.strip()}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Coletor M8 — Acidentes SEMAD")
    parser.add_argument("--ambiente", default="piloto", choices=["piloto", "homologacao", "producao"])
    parser.add_argument("--limite", type=int, default=None, help="processar só os N primeiros itens novos/alterados (teste)")
    parser.add_argument("--reverificar", action="store_true", help="reabrir também os comunicados já processados")
    parser.add_argument("--somente-existentes", action="store_true",
                        help="só atualiza comunicados que já existem no banco; não cria nenhum evento novo")
    parser.add_argument("--janela-dias", type=int, default=None,
                        help="só abre comunicados dos últimos N dias (ex.: 90 = limite de MEDIA do M8); padrão: sem filtro")
    parser.add_argument("--max-requisicoes", type=int, default=None,
                        help="teto de requisições HTTP desta rodada (padrão 200 ≈ 37 comunicados; cada comunicado usa ~5)")
    parser.add_argument("--empresa-id", default=os.environ.get("RADAR_EMPRESA_ID"), help="empresa dona desta coleta (obrigatório se a fonte existir em mais de uma)")
    parser.add_argument("--carteira-id", default=os.environ.get("RADAR_CARTEIRA_ID"), help="carteira da empresa (padrão: a única que usa a fonte)")
    parser.add_argument("--somente-protocolos", default=None,
                        help='só abre estes comunicados, separados por vírgula (ex.: "257/2026,262/2026"); use com --reverificar')
    args = parser.parse_args()

    resultado = run(ambiente=args.ambiente, limite=args.limite, reverificar=args.reverificar,
                    empresa_id=args.empresa_id, carteira_id=args.carteira_id,
                    max_requisicoes=args.max_requisicoes, janela_dias=args.janela_dias,
                    somente_existentes=args.somente_existentes,
                    somente_protocolos=[p for p in (args.somente_protocolos or "").split(",") if p.strip()] or None)
    print(f"Execução {resultado['id_execucao']}: {resultado['resumo']}")
    for r in resultado["resultados"]:
        print(" -", r)
    codigo, avisos = codigo_saida(resultado["resumo"], resultado["resultados"])
    for a in avisos:
        print(f"::warning::[M8] {a}")
    if avisos and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### Avisos do M8\n" + "".join(f"- {a}\n" for a in avisos))
    sys.exit(codigo)

