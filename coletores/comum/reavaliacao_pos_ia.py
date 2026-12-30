"""RAD-108: consumidor PROSPECTIVO da fila pós-IA. Sem rede de fontes, IA ou coletores.

Somente lê o evento reservado, a regra exata, fonte e provas documentais já cadastradas.
A IA não fornece valores ao motor; não se lê resposta_texto. Sem regra ou prova, falha
fechado. Gravação atômica por RPC; nunca usa os CLIs de backfill.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import motor_regras
import nota_estavel

CAMPO_PROVA = "campos_pontuacao_regra"
MAX_ITENS = 200
MAX_PROVAS = 300
TRAVADOS = {"publicado", "pronto_para_publicar", "arquivado", "descartado"}
# O M9A lê a planilha oficial de microdados (SCM/ANM): o valor da coluna é a prova e não há documento aberto por evento.
METODO_REGISTRO_ANM = "planilha_scm"
# Fatos do M8 que uma pessoa confirma; a mesma lista de m8_acidentes/db_writer.CAMPOS_CONFIRMAVEIS_POR_REVISAO, para a
# coleta seguinte e a reavaliação chegarem à mesma nota.
CAMPOS_M8 = ("atingiu_curso_agua", "vitimas", "risco_estrutura", "risco_abastecimento", "saiu_limite_operacao")


def impressao(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def campos_necessarios(cfg):
    """Só identidade, filtros e campos efetivamente usados pela pontuação da regra."""
    nomes = set(cfg["identidade"]["campos"])
    for c in (cfg.get("filtros") or {}).get("incluir", []) + (cfg.get("filtros") or {}).get("excluir", []) + (cfg.get("recuperacao") or {}).get("conferir", []):
        nomes.update(c.get("campos") or [c["campo"]])
    jan = (cfg.get("filtros") or {}).get("janela")
    if jan:
        nomes.add(jan["campo"])
    p = cfg["pontuacao"]
    for bloco in ("gatilhos", "redutores", "tetos", "pisos"):
        for g in p.get(bloco, []):
            c = g["quando"]
            nomes.update(c.get("campos") or [c["campo"]])
    nomes.update((p.get("impacto") or {}).get("campos", []))
    return nomes


def prova_campos(cfg, regra_id, versao, campos, id_evento, hash_documento):
    """Snapshot dos campos LIDOS de uma captura individual, sem texto gerado pela IA."""
    return {"regra_id": regra_id, "versao": versao, "config_hash": impressao(cfg),
            "id_evento": id_evento, "hash_documento": hash_documento,
            "campos": {n: campos[n] for n in sorted(campos_necessarios(cfg)) if n in campos}}


def _resultado(situacao, motivo, ids=(), nota=None):
    return {"situacao": situacao, "motivo": motivo, "ids": sorted(set(ids)), "nota": nota}


def _host(url):
    try:
        u = urlsplit(str(url or ""))
        return u.hostname.lower() if u.scheme in ("http", "https") and u.hostname and not u.username and not u.password else None
    except ValueError:
        return None


def nota_base(notas):
    """(nota de partida, ambígua). Um evento do M8 e do M9A tem duas notas vigentes de famílias diferentes: a de sinais do
    módulo (SCORE-*) e a da régua da carteira (CRIT-*). A mesma ordem de app_private.ordem_da_nota: decisão de uma pessoa,
    régua da carteira, demais. Duas notas na mesma posição são ambíguas: nada é escolhido sozinho."""
    if not notas:
        return None, False
    def ordem(n):
        return 0 if n.get("score_relevancia") is not None else 1 if str(n.get("versao_score") or "").startswith("CRIT-") else 2
    menor = min(map(ordem, notas))
    primeiras = [n for n in notas if ordem(n) == menor]
    return (primeiras[0], False) if len(primeiras) == 1 else (None, True)


def _hosts(fonte):
    return {_host(fonte.get(k)) for k in ("url_base", "url_secundaria")} - {None}


def _registros_anm(evidencias, evento):
    """Colunas da planilha oficial da ANM gravadas pelo próprio M9A. Quem chama já conferiu que a fonte do evento é da
    empresa, está ativa e pode comprovar."""
    if str(evento.get("modulo")) != "M9A_anm_movimentacoes":
        return []
    return [v for v in evidencias if v.get("event_id") == evento["id"] and v.get("empresa_id") == evento["empresa_id"]
            and not v.get("superseded") and v.get("tipo_afirmacao") == "fato" and not v.get("documento_id")
            and v.get("metodo_extracao") == METODO_REGISTRO_ANM and str(v.get("trecho_literal") or "").strip()]


def _provas_oficiais(evidencias, docs, evento, fonte, outros_hosts=()):
    """`outros_hosts`: sites das demais fontes ativas da MESMA empresa que podem comprovar (só M8 e M9A usam: a causa de um
    ato da ANM costuma estar no Diário Oficial ou no SEI, não na planilha)."""
    hosts = _hosts(fonte) | set(outros_hosts)
    validas = []
    for v in evidencias:
        d = docs.get(v.get("documento_id")) or {}
        if (v.get("event_id") == evento["id"] and v.get("empresa_id") == evento["empresa_id"]
                and not v.get("superseded") and v.get("tipo_afirmacao") == "fato"
                and isinstance(v.get("trecho_literal"), str) and v["trecho_literal"].strip()
                and d.get("empresa_id") == evento["empresa_id"] and not d.get("superseded")
                and d.get("hash_documento") and d.get("status") == "processado"
                and _host(d.get("url")) in hosts):
            validas.append(v)
    return validas



def _campos_genericos(cfg, regra, evento, provas, docs):
    if cfg.get("agrupar") or (cfg.get("captura") or {}).get("expandir"):
        return None, [], "captura agrupada/expandida exige prova de todos os membros"
    campos = campos_necessarios(cfg)
    coletados, leituras = [], {}
    metodo = "regra:" + cfg["adaptador"]
    for v in provas:
        if v.get("metodo_extracao") != metodo or v.get("campo_sustentado") not in (CAMPO_PROVA, "registro_da_fonte"):
            continue
        d = docs[v["documento_id"]]
        leituras[d["id"]] = max(leituras.get(d["id"], ""), str(v.get("created_at") or ""))
        try:
            x = json.loads(v["trecho_literal"])
            if v["campo_sustentado"] == CAMPO_PROVA:
                if (x.get("regra_id") != regra["id"] or x.get("versao") != regra["versao"]
                        or x.get("config_hash") != impressao(cfg) or x.get("id_evento") != evento["id_evento"]
                        or x.get("hash_documento") != d["hash_documento"]):
                    continue
                valores = x["campos"]
            elif v["campo_sustentado"] == "registro_da_fonte" and isinstance(x, dict):
                # Reconstitui registros JSON/CSV completos já existentes. Não usa campos do texto da IA.
                mapa = cfg.get("captura", {}).get("campos") or {}
                from adaptadores import no_caminho
                valores = {n: no_caminho(x, mapa[n]) for n in campos}
                valores = {n: v.strip() if isinstance(v, str) else v for n, v in valores.items()}
            else:
                continue
            if not isinstance(valores, dict) or not campos.issubset(valores):
                continue
            valores = {n: valores[n] for n in campos}
            # Ausência não vira prova de que não há impacto. Valor nulo é pendência.
            if any(v is None or (isinstance(v, str) and not v.strip()) or isinstance(v, (dict, list))
                   or (isinstance(v, float) and not math.isfinite(v)) for v in valores.values()):
                continue
            if motor_regras.id_evento(cfg, valores) != evento["id_evento"]:
                continue
            coletados.append((valores, v["id"], d["id"]))
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
    if not coletados:
        return None, [], "faltam campos rastreáveis da régua na fonte oficial"
    # O registro da fonte muda com o tempo e cada mudança entra como prova nova: vale a leitura mais recente, para cima ou
    # para baixo. Se ela não traz os campos da régua, a anterior não serve de substituta.
    ultima = max(leituras.values())
    atuais = [x for x in coletados if leituras[x[2]] == ultima]
    if not atuais:
        return None, [], "a leitura mais recente da fonte não traz todos os campos da régua"
    if len({impressao(c) for c, _, _ in atuais}) != 1:
        return None, [], "campos divergentes: validar versão e identidade documental"
    return atuais[0][0], [v for _, v, _ in atuais], ""


def avaliar(q, evento, regra, carteira, fonte, score, evidencias, docs, duplicidade=False, hoje=None, detalhe_m8=None, revisoes_m8=(), outros_hosts=()):
    """Avaliação pura; somente a RPC consome o resultado, jamais um agente."""
    if not evento or evento.get("empresa_id") != q["empresa_id"] or evento.get("carteira_id") != q["carteira_id"]:
        return _resultado("aguardando_regra", "escopo do evento alterado")
    if evento.get("status_editorial") in TRAVADOS or (score or {}).get("score_relevancia") is not None:
        return _resultado("sem_alteracao", "decisão editorial ou nota manual preservada")
    if duplicidade:
        return _resultado("aguardando_evidencia", "identidade de ato duplicada: conciliar documentos antes da nota")
    if not regra or not carteira or not fonte or not q.get("regra_evento_id") or not q.get("regra_evento_versao"):
        return _resultado("aguardando_regra", "sem vínculo inequívoco com a versão da régua da carteira")
    cfg = regra.get("config_json") or {}
    if (regra.get("id") != q["regra_evento_id"] or regra.get("versao") != q["regra_evento_versao"]
            or regra.get("carteira_id") != q["carteira_id"] or regra.get("status_homologacao") != "homologada"
            or regra.get("ativo") is not True or cfg != q.get("configuracao_regra")
            or evento.get("regra_evento_id") != regra["id"] or evento.get("regra_evento_versao") != regra["versao"]
            or carteira.get("id") != q["carteira_id"] or carteira.get("empresa_id") != q["empresa_id"]
            or carteira.get("ativa") is not True or fonte.get("id") != regra.get("fonte_id")
            or fonte.get("id") != evento.get("fonte_id") or fonte.get("empresa_id") != q["empresa_id"]
            or fonte.get("ativa") is not True or fonte.get("pode_comprovar") is not True):
        return _resultado("aguardando_regra", "régua/fonte/carteira não homologada, inativa ou versão divergente")
    if (score or {}).get("id") != q.get("score_anterior_id"):
        return _resultado("aguardando_regra", "baseline da nota mudou; não trocar score de origem")
    if score and (score.get("regra_evento_id") != regra["id"] or score.get("regra_evento_versao") != regra["versao"]):
        return _resultado("aguardando_regra", "nota anterior sem versão compatível")
    try:
        bandas = {letra: float(carteira[f"banda_{letra.lower()}_min"]) for letra in "ABC"}
        if not (100 >= bandas["A"] > bandas["B"] > bandas["C"] >= 0) or bandas != q["bandas"]:
            raise ValueError("bandas")
    except (KeyError, TypeError, ValueError):
        return _resultado("aguardando_regra", "bandas inválidas ou alteradas após IA")
    por_modulo = not cfg.get("pontuacao")
    validas = _provas_oficiais(evidencias, docs, evento, fonte, outros_hosts if por_modulo else ())
    if por_modulo:
        validas += _registros_anm(evidencias, evento)
    if not validas:
        return _resultado("aguardando_evidencia", "não há documento oficial válido vinculado ao fato")
    # Não fazer fallback às cartas de arquivo, nem aplicar a régua genérica ao M8/M9A.
    if por_modulo:
        return _avaliar_crit(q, evento, regra, score, validas, docs, hoje or date.today(), detalhe_m8, revisoes_m8)
    if not cfg["pontuacao"].get("impacto"):
        return _resultado("aguardando_regra", "regra genérica sem critério explícito de impacto comprovado")
    if motor_regras.erros_regra_generica(cfg):
        return _resultado("aguardando_regra", "configuração genérica inválida")
    campos, ids, motivo = _campos_genericos(cfg, regra, evento, validas, docs)
    if campos is None:
        return _resultado("aguardando_evidencia", motivo)
    a = motor_regras.avaliar(cfg, campos, bandas, hoje or date.today())
    if a.situacao != "selecionado":
        return _resultado("sem_alteracao", "fato não elegível pela regra vigente na avaliação: " + a.motivo.split(":")[0])
    m = a.componentes
    if (m.get("impacto") or {}).get("resultado") != "comprovado":
        return _resultado("aguardando_evidencia", "causa/consequência material ainda não comprovada", ids)
    versao = f"REGRA-{regra['chave']}-v{regra['versao']}"
    if score and score["versao_score"] != versao:
        return _resultado("aguardando_regra", "versão do score não corresponde ao motor original")
    nota = {"score_bruto": a.pontos, "score_normalizado": a.pontos, "prioridade": a.prioridade,
            "versao_score": versao, "regra_evento_id": regra["id"], "regra_evento_versao": regra["versao"],
            "estagio": "final", "componentes": {**m, "evidencia_suficiente": True, "provisoria": False},
            "gatilhos_aplicados": m["gatilhos"], "redutores_aplicados": m["redutores"],
            "teto_aplicado": min(m["tetos"].values(), default=None), "piso_aplicado": max(m["pisos"].values(), default=None),
            "calculador": "motor_regras"}
    # mesma_nota é o contrato existente. Mantém a confirmação e o rastro no banco; o RPC
    # compara também componentes materiais, evitando duplicidade de score.
    motivo = ("resultado determinístico igual: verificar componentes materiais no banco"
              if score and nota_estavel.mesma_nota(score, nota)
              else "impacto comprovado nos campos oficiais; cálculo pela versão da carteira")
    return _resultado("recalculado", motivo, ids, nota)


def _avaliar_crit(q, evento, regra, score, provas, docs, hoje, detalhe_m8, revisoes_m8):
    """Via M9A com contexto comprovado. M8 exige as confirmações humanas de sua régua.
    Não reusa termos citados como fatos confirmados nem reclassifica notas de arquivo."""
    import contexto
    import criticidade
    import criticidade_db
    cfg = regra["config_json"]
    mod = str(evento.get("modulo") or "").split("_")[0]
    if mod not in {"M8", "M9A"}:
        return _resultado("aguardando_regra", "módulo sem adaptador de reavaliação compatível com a versão")
    bloco = (cfg.get("modulos") or {}).get(mod) or (cfg.get("modulos") or {}).get(mod.lower()) or {}
    par = (bloco.get("criticidade") or {}).get("parametros") or {}
    if mod == "M8":
        return _avaliar_m8(evento, regra, score, provas, docs, hoje, par, detalhe_m8, revisoes_m8)
    if not par or not (par.get("m9a") or {}).get("contexto") or not score or score.get("versao_score") != par.get("versao_regra"):
        return _resultado("aguardando_regra", "M9A: falta versão de criticidade contextual vinculada")
    def valores(c):
        return sorted({v["trecho_literal"].strip() for v in provas if v.get("campo_sustentado") == c})
    tipos, titulares, subst, areas, municipios = (valores(c) for c in ("descricao_tipo_evento", "titular", "substancia", "area_ha", "municipio"))
    municipios = sorted({m.strip() for x in municipios for m in x.split(";") if m.strip()})
    # Mais de um ato no mesmo caso: a planilha não diz qual coluna é de qual ato, então ninguém escolhe um deles aqui.
    if len(tipos) != 1 or len(titulares) != 1 or len(areas) != 1 or not subst or not municipios:
        return _resultado("aguardando_evidencia", "M9A: ato, titular, área, substância e município exigem prova estruturada inequívoca")
    # Só documento/trecho literal identificado como conteúdo do ato ou consequência, não
    # título, classificação, resposta de IA, área do mapa ou a descrição de um mineral.
    textos = [(v, contexto.ORIGEM_DO_ATO if v["campo_sustentado"] != "consequencia_comprovada" else "")
              for v in provas if v.get("campo_sustentado") in {"texto_oficial_ato", "consequencia_comprovada", "fundamento_decisao"}
              and v.get("metodo_extracao") in {"validacao_editorial", "documento_oficial"}]
    # O texto que a própria ANM publicou para o ato. A régua retira a frase padrão e só pontua impacto escrito.
    textos += [(v, contexto.ORIGEM_DO_ATO) for v in provas if v.get("metodo_extracao") == METODO_REGISTRO_ANM
               and v.get("campo_sustentado") in {"evento_tipo", "descricao_tipo_evento"}]
    if not textos or not evento.get("data_evento"):
        return _resultado("aguardando_evidencia", "M9A: faltam documento oficial da causa/consequência e data material")
    try:
        area = float(areas[0].replace(",", "."))
        if not math.isfinite(area) or area <= 0:
            raise ValueError
        r = criticidade.classificar_m9a({"tipo_scm": tipos[0], "titular": titulares[0],
            "substancia": "; ".join(subst), "area_ha": area, "n_municipios": len(municipios),
            "data_ato": evento["data_evento"], "tem_evidencia": True,
            "documentos": [{"texto": v["trecho_literal"], "origem": f"{v.get('documento_id') or 'registro da ANM'} {de}".strip()} for v, de in textos],
            "cruzamento": None}, par, hoje)
        if (r.contexto or {}).get("resultado") != "comprovado" or criticidade_db.estagio_da_classificacao(r) != "final":
            return _resultado("aguardando_evidencia", "M9A: causa e consequência não consolidadas")
        nota = criticidade_db.linha_score(evento["id"], r, evento["empresa_id"])
        nota.update(regra_evento_id=regra["id"], regra_evento_versao=regra["versao"], calculador="criticidade")
        nota["componentes"][criticidade_db.MARCA_REAVALIACAO] = True
        return _resultado("recalculado", "M9A: contexto comprovado, mesma versão da criticidade", [v["id"] for v in provas], nota)
    except (KeyError, TypeError, ValueError):
        return _resultado("aguardando_regra", "M9A: parâmetros de criticidade incompatíveis")


def _avaliar_m8(evento, regra, score, provas, docs, hoje, par, detalhe, revisoes):
    """Reusa CRIT M8 com as decisões humanas já gravadas, sem nova revisão/IA."""
    import criticidade
    import criticidade_db
    if not par or not score or score.get("versao_score") != par.get("versao_regra"):
        return _resultado("aguardando_regra", "M8: falta versão de criticidade vinculada")
    if not detalhe or detalhe.get("status_processamento") != "processado" or detalhe.get("faixa_vinculo") != "confirmado":
        return _resultado("aguardando_evidencia", "M8: comunicado e vínculo minerário ainda não confirmados")
    provas = [v for v in provas if (docs.get(v.get("documento_id")) or {}).get("hash_documento") == detalhe.get("hash_documento")]
    if not provas or not detalhe.get("data_hora_ocorrencia"):
        return _resultado("aguardando_evidencia", "M8: falta documento correspondente à ocorrência")
    ultimas = {}
    for rev in sorted(revisoes, key=lambda x: (x.get("created_at") or "", x["id"])):
        if rev.get("event_id") == evento["id"] and rev.get("empresa_id") == evento["empresa_id"] and rev.get("campo") in CAMPOS_M8:
            ultimas[rev["campo"]] = rev
    confirmadas = {c: True for c,v in ultimas.items() if v.get("decisao") == "confirmado" and str(v.get("justificativa") or "").strip()}
    if not confirmadas:
        return _resultado("aguardando_evidencia", "M8: sinais textuais não equivalem à confirmação estruturada humana")
    try:
        r = criticidade.classificar_m8({"status_processamento": detalhe["status_processamento"],
            "faixa_vinculo": detalhe["faixa_vinculo"], "data_ocorrencia": str(detalhe["data_hora_ocorrencia"])[:10],
            "confirmados": confirmadas,"sinais_textuais": {}, "score_gravidade": detalhe.get("score_gravidade"),
            "tem_evidencia": True}, par, hoje)
        if criticidade_db.estagio_da_classificacao(r) != "final":
            return _resultado("aguardando_evidencia", "M8: criticidade ainda provisória")
        nota = criticidade_db.linha_score(evento["id"], r, evento["empresa_id"])
        nota.update(regra_evento_id=regra["id"], regra_evento_versao=regra["versao"], calculador="criticidade")
        nota["componentes"][criticidade_db.MARCA_REAVALIACAO] = True
        nota["componentes"]["revisoes_m8"] = sorted(v["id"] for v in ultimas.values())
        return _resultado("recalculado", "M8: comunicado oficial e revisão humana existente; mesma régua", [v["id"] for v in provas], nota)
    except (KeyError, TypeError, ValueError):
        return _resultado("aguardando_regra", "M8: parâmetros incompatíveis")


def _uma(sb, tabela, **filtros):
    q = sb.table(tabela).select("*")
    for k, v in filtros.items():
        if v is None:
            return None
        q = q.eq(k, v)
    rows = q.limit(2).execute().data or []
    if len(rows) > 1:
        raise RuntimeError("identidade ambígua")
    return rows[0] if rows else None


def consumir(sb, empresa_id, limite=MAX_ITENS, agora=None):
    """A reserva e a conclusão são RPCs restritas. Leitura limitada a um evento por vez.
    O log é agregado: não expõe documentos, nomes, IDs ou credenciais nos Actions."""
    total, hosts_da_empresa = Counter(), None
    for _ in range(min(max(0, limite), MAX_ITENS)):
        q = sb.rpc("reavaliacao_pos_ia_reservar", {"p_empresa": empresa_id}).execute().data
        if not q:
            break
        try:
            if q["empresa_id"] != empresa_id:
                raise RuntimeError("escopo da reserva")
            e = _uma(sb, "events", id=q["event_id"], empresa_id=empresa_id)
            cart = _uma(sb, "carteiras", id=q.get("carteira_id"), empresa_id=empresa_id)
            regra = _uma(sb, "regras_evento", id=q.get("regra_evento_id"), carteira_id=q.get("carteira_id"))
            fonte = _uma(sb, "sources", id=(e or {}).get("fonte_id"), empresa_id=empresa_id)
            notas = (sb.table("event_scores").select("*").eq("event_id", q["event_id"]).eq("empresa_id", empresa_id)
                     .eq("vigente", True).limit(20).execute().data or [])
            evid = (sb.table("evidencias").select("id,event_id,empresa_id,documento_id,trecho_literal,campo_sustentado,tipo_afirmacao,metodo_extracao,superseded,created_at")
                    .eq("event_id", q["event_id"]).eq("empresa_id", empresa_id).limit(MAX_PROVAS+1).execute().data or [])
            if len(evid) > MAX_PROVAS:
                # Não concluir com um subconjunto desconhecido; reserva expira e limite controla.
                raise RuntimeError("excesso de evidências; revisão direcionada necessária")
            snapshot = sorted(v["id"] for v in evid if not v.get("superseded"))
            docs = {}
            doc_ids = sorted({v["documento_id"] for v in evid if v.get("documento_id") and not v.get("superseded")})
            if doc_ids:
                docs = {d["id"]: d for d in sb.table("documentos").select("id,empresa_id,url,hash_documento,status,superseded")
                        .eq("empresa_id", empresa_id).in_("id", doc_ids).execute().data or []}
            duplicidade = False
            if e and str(e.get("modulo")) == "M9A_anm_movimentacoes":
                duplicidade = bool(sb.table("v_m9a_duplicidades_pos_ia").select("ids").eq("empresa_id", empresa_id)
                                   .eq("carteira_id", q["carteira_id"]).contains("ids", [q["event_id"]]).limit(1).execute().data)
            detalhe_m8, revisoes_m8 = None, []
            if e and str(e.get("modulo")) == "M8_acidentes_ambientais" and regra and q.get("regra_evento_id"):
                detalhe_m8 = _uma(sb, "m8_acidentes_detalhe", event_id=q["event_id"], empresa_id=empresa_id)
                revisoes_m8 = sb.table("revisoes_humanas_criticidade").select("id,empresa_id,event_id,campo,decisao,justificativa,created_at").eq("event_id",q["event_id"]).eq("empresa_id",empresa_id).limit(301).execute().data or []
                if len(revisoes_m8)>300:
                    raise RuntimeError("revisões excedem limite; revisar evento")
            nota_atual, ambigua = nota_base(notas)
            if ambigua:
                r = _resultado("aguardando_regra", "múltiplas notas vigentes da mesma família; validar baseline sem substituir")
            else:
                if hosts_da_empresa is None:
                    hosts_da_empresa = set().union(*(_hosts(f) for f in sb.table("sources").select("url_base,url_secundaria")
                                                     .eq("empresa_id", empresa_id).eq("ativa", True).eq("pode_comprovar", True).execute().data or []))
                r = avaliar(q, e, regra, cart, fonte, nota_atual, evid, docs, duplicidade, agora, detalhe_m8, revisoes_m8, hosts_da_empresa)
            nota = r["nota"]
            if nota is not None:
                nota["evidencias_snapshot"] = snapshot
            sb.rpc("reavaliacao_pos_ia_concluir", {"p_execucao": q["api_execucao_id"], "p_reserva": q["reserva"],
                   "p_situacao": r["situacao"], "p_motivo": r["motivo"], "p_evidencias": r["ids"],
                   "p_resultado": nota, "p_snapshot": snapshot}).execute()
            # O RPC pode deduplicar uma nota; registrar o estado efetivo, não presumir gravação.
            estado = _uma(sb, "reavaliacoes_pos_ia", api_execucao_id=q["api_execucao_id"], empresa_id=empresa_id)
            total[(estado or {}).get("situacao", r["situacao"])] += 1
        except Exception as exc:
            # Não repete a IA, a captura ou a carteira; lease expira e a mesma tarefa pode ser retomada.
            total["erro_" + type(exc).__name__] += 1
    return dict(total)


def main():
    empresa = os.environ.get("RADAR_EMPRESA_ID")
    if not empresa:
        print("[pos-ia] empresa não configurada; nenhuma tarefa lida.")
        return 0
    if os.environ.get("RADAR_REAVALIACAO_POS_IA") != "ligada":
        print("[pos-ia] desligada; nenhuma tarefa lida.")
        return 0
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    try:
        r = consumir(sb, empresa, agora=datetime.now(timezone.utc).date())
    except Exception as e:
        # Migration and feature enablement are separate; do not invoke any fallback.
        print("[pos-ia] fila indisponível ou erro:", type(e).__name__)
        return 1
    print("[pos-ia]", json.dumps(r, sort_keys=True))
    return int(any(k.startswith("erro_") for k in r))


if __name__ == "__main__":
    sys.exit(main())
