"""Enriquecimento em duas etapas do que o Radar já capturou. Sem rede e sem IA.

    reanalise               lê de novo o que está no evento: datas, versões dos campos vigiados, repetição de atores
    fontes_complementares   procura, no que outras regras da MESMA empresa já capturaram, o que se liga ao evento

"Novo é gatilho; histórico é enriquecimento; cruzamento produz descoberta; relevância decide pauta."

As perguntas são configuração da regra (seção `enriquecimento` de radar-regra/1), nunca código:
    familias   rótulos livres do protocolo da empresa, ex.: ["G01"]
    trilhas    [{chave, pergunta, etapa, e UMA forma de responder}]
        operacao: cronologia | mudancas | recorrencia        conta feita aqui, com a memória
        regras: [chaves], por: cnpj | processo | municipio   o que essas regras capturaram com a mesma chave
        fonte: "onde procurar"                               fica pendente até alguém responder (`respostas`)
    manifestacoes   opcional: critérios para falas, respostas, posições coletivas e atos (manifestacoes.py)

Cada trilha termina num estado: achado_comprovado, busca_sem_achado, pendente, fonte_indisponivel, vinculo_incerto ou
nao_aplicavel. Fonte fora do ar nunca vira "sem achado", e trilha omitida não some: fica pendente.

O dossiê (radar-dossie/1) só ganha versões. O evento, a nota, o status e o texto não são tocados. O fato principal com
prova segue para a redação sem esperar as trilhas (`factual_pode_seguir`).
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import manifestacoes as falas
import novidades
from emendas import LancamentoInvalido, centavos
from registro_modulos import MODULOS

SCHEMA = "radar-dossie/1"
ETAPAS = ("reanalise", "fontes_complementares")
ESTADOS = ("achado_comprovado", "busca_sem_achado", "pendente", "fonte_indisponivel", "vinculo_incerto", "nao_aplicavel")
EXIGEM_MOTIVO = ("fonte_indisponivel", "vinculo_incerto", "nao_aplicavel")
CHAVES_FORTES = ("cnpj", "processo")            # identificam; município só aproxima
POR = CHAVES_FORTES + ("municipio",)
OPERACOES = ("cronologia", "mudancas", "recorrencia")
CAMPO_VIGIADO = "campos_vigiados"
FORA = ("descartado", "arquivado")
PADRAO = [{"chave": "cronologia", "etapa": "reanalise", "operacao": "cronologia", "pergunta": "Quanto tempo separa os atos registrados?"},
          {"chave": "mudancas", "etapa": "reanalise", "operacao": "mudancas", "pergunta": "O que mudou entre as leituras da fonte?"},
          {"chave": "recorrencia", "etapa": "reanalise", "operacao": "recorrencia", "pergunta": "Quem aparece aqui já apareceu em outros eventos?"}]
_VOLATEIS = ("consultado_em", "gerado_em")


# -- configuração ------------------------------------------------------------------------------------------
def erros(cfg: Any) -> List[str]:
    """Erros da seção `enriquecimento` da regra. Espelhado em assets/regras-motor.js."""
    if not isinstance(cfg, dict):
        return ["enriquecimento: precisa ser um objeto"]
    saida = []
    if set(cfg) - {"familias", "trilhas", "manifestacoes"}:
        saida.append(f"enriquecimento: chaves desconhecidas {sorted(set(cfg) - {'familias', 'trilhas', 'manifestacoes'})}")
    if "manifestacoes" in cfg:
        saida += falas.erros(cfg["manifestacoes"])
    familias, trilhas = cfg.get("familias", []), cfg.get("trilhas", [])
    if not isinstance(familias, list) or any(not isinstance(f, str) or not f.strip() for f in familias):
        saida.append("enriquecimento.familias: lista de textos")
    if not isinstance(trilhas, list):
        return saida + ["enriquecimento.trilhas: precisa ser uma lista"]
    vistas = set()
    for i, t in enumerate(trilhas):
        onde = f"enriquecimento.trilhas[{i}]"
        if not isinstance(t, dict) or set(t) - {"chave", "pergunta", "etapa", "operacao", "regras", "por", "fonte"}:
            saida.append(f"{onde}: aceita chave, pergunta, etapa e operacao, regras/por ou fonte")
            continue
        if any(not isinstance(t.get(k), str) or not t[k].strip() for k in ("chave", "pergunta")):
            saida.append(f"{onde}: chave e pergunta são obrigatórias")
        elif t["chave"] in vistas:
            saida.append(f"{onde}: chave repetida")
        else:
            vistas.add(t["chave"])
        if t.get("etapa") not in ETAPAS:
            saida.append(f"{onde}.etapa: reanalise ou fontes_complementares")
        if sum(k in t for k in ("operacao", "regras", "fonte")) != 1:
            saida.append(f"{onde}: informe operacao, regras ou fonte, só uma")
        if "operacao" in t and t["operacao"] not in OPERACOES:
            saida.append(f"{onde}.operacao: cronologia, mudancas ou recorrencia")
        if "regras" in t and (not isinstance(t["regras"], list) or not t["regras"] or any(not isinstance(r, str) or not r for r in t["regras"])):
            saida.append(f"{onde}.regras: lista de chaves de regra")
        if ("regras" in t) != ("por" in t) or ("por" in t and t["por"] not in POR):
            saida.append(f"{onde}.por: cnpj, processo ou municipio, junto com regras")
        if "fonte" in t and (not isinstance(t["fonte"], str) or not t["fonte"].strip()):
            saida.append(f"{onde}.fonte: diga onde procurar")
    return saida


# -- etapa 1: ler de novo -----------------------------------------------------------------------------------
def cronologia(evento: dict, marcos: Iterable[dict]) -> List[dict]:
    """Intervalo entre atos datados, com as duas datas. Dois marcos dizem quanto passou, não que houve atraso."""
    datas: Dict[str, dict] = {}
    if evento.get("data_evento"):
        datas[str(evento["data_evento"])[:10]] = {"ato": evento.get("tipo_evento") or "evento", "evidencia_id": None}
    for m in marcos:
        if m.get("data_marco"):
            datas[str(m["data_marco"])[:10]] = {"ato": m.get("tipo_marco"), "evidencia_id": m.get("evidencia_id")}
    ordem = sorted(datas)
    pares = list(zip(ordem, ordem[1:])) + ([(ordem[0], ordem[-1])] if len(ordem) > 2 else [])
    return [{"tipo": "intervalo", "valor": (date.fromisoformat(b) - date.fromisoformat(a)).days, "unidade": "dias", "formula": "data final - data inicial",
             "entradas": [{"data": a, **datas[a]}, {"data": b, **datas[b]}],
             "limite": "Intervalo entre os atos observados; não prova demora nem que nada ocorreu no meio."} for a, b in pares]


def _numero(v: Any) -> Optional[int]:
    """Centavos, só quando o valor tem cara de quantia: ano, código e data não entram em conta."""
    if isinstance(v, float) or (isinstance(v, str) and "," in v):
        try:
            return centavos(v)
        except LancamentoInvalido:
            return None
    return None


def mudancas(evidencias: Iterable[dict]) -> List[dict]:
    """O que mudou de uma leitura da fonte para a seguinte, campo a campo."""
    leituras = []
    for e in evidencias:
        if e.get("campo_sustentado") == CAMPO_VIGIADO:
            try:
                leituras.append((e["id"], dict(json.loads(e["trecho_literal"]))))
            except (TypeError, ValueError):       # trecho cortado no limite de tamanho: não há como comparar
                continue
    saida = []
    for (ea, a), (eb, b) in zip(leituras, leituras[1:]):
        for campo in sorted(set(a) & set(b)):     # campo que a regra passou a vigiar depois não é mudança do fato
            if a[campo] == b[campo]:
                continue
            m = {"tipo": "mudanca", "campo": campo, "antes": a[campo], "depois": b[campo], "evidencias": [ea, eb]}
            x, y = _numero(a[campo]), _numero(b[campo])
            if x is not None and y is not None:
                m.update(valor=(y - x) / 100, formula="depois - antes", percentual=round((y - x) * 100 / x, 2) if x else None)
            saida.append(m)
    return saida


def recorrencia(evento: dict, outros: Iterable[dict], universo: int) -> List[dict]:
    """Quantos eventos da empresa repetem o CNPJ ou o processo, com o denominador."""
    outros, saida = list(outros), []
    for campo in CHAVES_FORTES:
        v = str(evento.get(campo) or "").strip()
        iguais = sorted({o["id_evento"] for o in outros if v and str(o.get(campo) or "").strip() == v} - {evento["id_evento"]})
        if iguais:
            saida.append({"tipo": "recorrencia", "campo": campo, "valor": len(iguais) + 1, "universo": universo, "eventos": iguais[:50],
                          "formula": f"eventos do Radar com o mesmo {campo}, contando este",
                          "limite": "Conta o que o Radar capturou, não tudo o que existe na fonte."})
    return saida


# -- etapa 2: procurar em volta ------------------------------------------------------------------------------
def _de_modulo(regra: dict) -> Optional[str]:
    """Prefixo dos eventos e das execuções do módulo ("M9A"), quando a regra é de módulo. Os eventos anteriores às regras
    por carteira não apontam para regra nenhuma, e são o acervo mais rico para cruzar."""
    a = regra["config_json"].get("adaptador")
    return a if a in MODULOS else None


def _ultima_leitura(sb, empresa_id: str, regras: List[dict]) -> Dict[str, dict]:
    """Última execução de cada regra: diz se dá para confiar num 'não achei'."""
    saida = {}
    for r in regras:
        linhas = (sb.table("execucoes").select("status_final, inicio").eq("empresa_id", empresa_id).eq("carteira_id", r["carteira_id"])
                  .like("id_execucao", f"{_de_modulo(r)}-%" if _de_modulo(r) else f"REGRA-{r['config_json']['chave']}-v%").order("inicio", desc=True).limit(1).execute().data)
        if linhas:
            saida[r["config_json"]["chave"]] = linhas[0]
    return saida


def cruzar(sb, evento: dict, trilha: dict, regras: List[dict]) -> dict:
    """Responde a trilha com o que as regras citadas já gravaram. Só devolve ligação provada pela mesma chave."""
    v = str(evento.get(trilha["por"]) or "").strip()
    if not v:
        return {"estado": "nao_aplicavel", "motivo": f"o evento não tem {trilha['por']}"}
    alvo = [r for r in regras if (r.get("config_json") or {}).get("chave") in trilha["regras"]]
    if not alvo:
        return {"estado": "pendente", "motivo": "nenhuma das regras citadas existe nesta empresa"}
    achados = (sb.table("events").select("id, id_evento, titulo_fato, data_evento, url_oficial, regra_evento_id, modulo").eq("empresa_id", evento["empresa_id"])
               .eq(trilha["por"], v).order("data_evento", desc=True).limit(500).execute().data)
    ids, modulos = {r["id"] for r in alvo}, {_de_modulo(r) for r in alvo} - {None}
    achados = [a for a in achados if a["id"] != evento["id"]
               and (a.get("regra_evento_id") in ids or str(a.get("modulo") or "").split("_")[0] in modulos)][:20]
    if achados:
        itens = [{k: a.get(k) for k in ("id_evento", "titulo_fato", "data_evento", "url_oficial")} for a in achados]
        if trilha["por"] in CHAVES_FORTES:
            return {"estado": "achado_comprovado", "resultado": itens, "vinculo": {"campo": trilha["por"], "valor": v}}
        return {"estado": "vinculo_incerto", "resultado": itens, "vinculo": {"campo": trilha["por"], "valor": v},
                "motivo": "só o município coincide: confirmar objeto, local e período antes de usar"}
    leituras = _ultima_leitura(sb, evento["empresa_id"], alvo)
    sem_leitura = sorted({r["config_json"]["chave"] for r in alvo} - set(leituras))
    if sem_leitura:
        return {"estado": "pendente", "motivo": "regra ainda não coletada: " + ", ".join(sem_leitura)}
    ruins = sorted(k for k, x in leituras.items() if x["status_final"] != "concluída")
    if ruins:
        return {"estado": "fonte_indisponivel", "motivo": "última leitura incompleta ou com falha: " + ", ".join(ruins)}
    return {"estado": "busca_sem_achado", "leituras": {k: str(x["inicio"])[:10] for k, x in sorted(leituras.items())}}


# -- dossiê -------------------------------------------------------------------------------------------------
def erros_do_dossie(d: dict) -> List[str]:
    """O que impede gravar. Fato sem prova, conta sem memória e descarte sem motivo não entram."""
    saida = [] if d.get("schema") == SCHEMA else [f"schema precisa ser {SCHEMA}"]
    provas = {e["id"] for e in d.get("evidencias", [])}
    for f in d.get("fatos_confirmados", []):
        if not f.get("evidencias") or set(f["evidencias"]) - provas:
            saida.append(f"fato sem evidência do dossiê: {str(f.get('texto'))[:80]}")
    for c in d.get("calculos", []):
        if not c.get("formula") or "valor" not in c:
            saida.append(f"cálculo sem fórmula ou valor: {c.get('tipo')}")
    for h in d.get("hipoteses", []):
        if not h.get("texto") or not h.get("alternativa"):
            saida.append("hipótese exige a melhor explicação alternativa")
    for x in d.get("descartes", []):
        if not x.get("texto") or not x.get("motivo"):
            saida.append("descarte exige motivo")
    for t in d.get("trilhas", []):
        if t.get("estado") not in ESTADOS:
            saida.append(f"trilha {t.get('chave')}: estado desconhecido {t.get('estado')!r}")
        elif t["estado"] in EXIGEM_MOTIVO and not t.get("motivo"):
            saida.append(f"trilha {t['chave']}: {t['estado']} exige motivo")
        elif t["estado"] == "achado_comprovado" and not t.get("resultado"):
            saida.append(f"trilha {t['chave']}: achado sem resultado")
    return saida


def _responder(trilha: dict, resposta: dict) -> dict:
    """Resposta de uma pessoa (ou de IA assistida já conferida por ela)."""
    extra = set(resposta) - {"estado", "resultado", "motivo", "url", "localizador", "respondido_por", "consultado_em"}
    if extra:
        raise ValueError(f"trilha {trilha['chave']}: resposta com chaves desconhecidas {sorted(extra)}")
    if resposta.get("estado") == "achado_comprovado" and not resposta.get("url"):
        raise ValueError(f"trilha {trilha['chave']}: achado comprovado exige o endereço da prova")
    return {**trilha, **resposta, "origem": "pessoa"}


def montar(sb, evento: dict, cfg: Optional[dict], regras: List[dict], anterior: Optional[dict] = None, etapas: Iterable[str] = ETAPAS,
           respostas: Optional[Dict[str, dict]] = None, descartes: Iterable[dict] = (), manifestacoes: Optional[dict] = None) -> dict:
    """Conteúdo do dossiê. Resposta de pessoa, manifestação e descarte de versões anteriores são sempre levados adiante."""
    etapas, respostas, anterior, agora = tuple(etapas), respostas or {}, anterior or {}, datetime.now(timezone.utc).isoformat(timespec="seconds")
    ev = sorted(novidades._linhas(sb, "evidencias", "*", evento["id"]), key=lambda x: str(x.get("created_at") or ""))
    marcos = novidades._linhas(sb, "timeline_processual", "*", evento["id"])
    docs = novidades._linhas(sb, "documentos", "*", evento["id"])
    outros = []
    for campo in CHAVES_FORTES:
        if str(evento.get(campo) or "").strip():
            outros += (sb.table("events").select("id_evento, cnpj, processo").eq("empresa_id", evento["empresa_id"])
                       .eq(campo, evento[campo]).limit(1000).execute().data)
    contas = {"cronologia": cronologia(evento, marcos), "mudancas": mudancas(ev),
              "recorrencia": recorrencia(evento, outros, _universo(sb, evento) if outros else 0)}
    antes = {t["chave"]: t for t in anterior.get("trilhas", [])}
    trilhas = []
    for t in (cfg or {}).get("trilhas") or PADRAO:
        velha = antes.get(t["chave"])
        if t["chave"] in respostas:
            t = _responder(t, {"consultado_em": agora, **respostas[t["chave"]]})
        elif velha and velha.get("origem") == "pessoa":
            t = velha
        elif t["etapa"] not in etapas:
            t = velha or {**t, "estado": "pendente", "motivo": "etapa ainda não executada"}
        elif "operacao" in t:
            r = contas[t["operacao"]]
            t = {**t, "estado": "achado_comprovado" if r else "busca_sem_achado", "resultado": r, "consultado_em": agora}
        elif "regras" in t:
            t = {**t, **cruzar(sb, evento, t, regras), "consultado_em": agora}
        else:
            t = {**t, "estado": "pendente", "motivo": f"procurar em: {t['fonte']}"}
        trilhas.append(t)
    sobrou = set(respostas) - {t["chave"] for t in trilhas}
    if sobrou:
        raise ValueError(f"resposta para trilha que a regra não tem: {sorted(sobrou)}")
    fatos = [{"texto": x["trecho_literal"][:500], "campo": x.get("campo_sustentado"), "evidencias": [x["id"]]}
             for x in ev if x.get("tipo_afirmacao") in (None, "fato") and x.get("trecho_literal") and x.get("campo_sustentado") != CAMPO_VIGIADO]
    hipoteses = [{"texto": f"Pode haver relação com {len(t['resultado'])} evento(s) de {t['vinculo']['valor']}.", "trilha": t["chave"],
                  "alternativa": "Coincidência de lugar entre assuntos diferentes."} for t in trilhas if t["estado"] == "vinculo_incerto" and t.get("vinculo")]
    lacunas = [{"trilha": t["chave"], "pergunta": t["pergunta"], "estado": t["estado"], "motivo": t.get("motivo")}
               for t in trilhas if t["estado"] in ("pendente", "fonte_indisponivel", "vinculo_incerto")]
    if evento.get("lacunas_criticas"):
        lacunas.append({"trilha": None, "pergunta": evento["lacunas_criticas"], "estado": "pendente", "motivo": "registrada no evento"})
    memoria = {(x["texto"], x["motivo"]): x for x in [*anterior.get("descartes", []), *descartes]}
    d = {"schema": SCHEMA, "id_evento": evento["id_evento"], "gerado_em": agora, "versao_anterior": anterior.get("impressao"),
         "familias": (cfg or {}).get("familias") or [], "gatilho": {"titulo": evento.get("titulo_fato"), "data": evento.get("data_evento"),
                                                                  "url": evento.get("url_oficial")},
         "fatos_confirmados": fatos, "hipoteses": hipoteses, "lacunas": lacunas,
         "calculos": [c for r in contas.values() for c in r if c.get("formula")], "trilhas": trilhas,
         "fontes": [{"url": x.get("url"), "orgao": x.get("orgao"), "hash": x.get("hash_documento")} for x in docs],
         "evidencias": [{"id": x["id"], "campo": x.get("campo_sustentado"), "hash": x.get("hash_evidencia"), "documento_id": x.get("documento_id")} for x in ev],
         "contraditorio": evento.get("contraditorio_disponivel") or "Não registrado: ouvir os citados antes de publicar afirmação sobre eles.",
         "descartes": list(memoria.values()), "factual_pode_seguir": bool(fatos and evento.get("url_oficial"))}
    criterios, secao = (cfg or {}).get("manifestacoes"), anterior.get("manifestacoes")
    if manifestacoes and not criterios:
        raise ValueError("a regra não tem critérios para manifestações")
    if criterios and manifestacoes:
        _conferir_relacionados(sb, evento, manifestacoes.get("relacionados", []))
        secao = falas.montar(criterios, manifestacoes, secao)
    if secao:                                     # sem manifestação registrada, o dossiê fica idêntico ao de antes
        d["manifestacoes"] = secao
    ruins = erros_do_dossie(d)
    if ruins:
        raise ValueError("; ".join(ruins))
    return d


def _conferir_relacionados(sb, evento: dict, ids: List[str]) -> None:
    """Só se liga ao dossiê acontecimento que existe na mesma empresa."""
    achados = {x["id_evento"] for x in sb.table("events").select("id_evento").eq("empresa_id", evento["empresa_id"]).in_("id_evento", list(ids)).execute().data} if ids else set()
    sobra = sorted((set(ids) - achados) | ({evento["id_evento"]} & set(ids)))
    if sobra:
        raise ValueError(f"evento relacionado inexistente nesta empresa, ou o próprio: {sobra}")


def _universo(sb, evento: dict) -> int:
    """Eventos da empresa: o denominador da recorrência."""
    n = 0
    while True:
        lote = sb.table("events").select("id").eq("empresa_id", evento["empresa_id"]).order("id").range(n, n + 999).execute().data
        n += len(lote)
        if len(lote) < 1000:
            return n


def impressao(d: dict) -> str:
    """Identidade do conteúdo: a hora da consulta não conta, para a mesma leitura não virar versão nova."""
    def limpo(x):
        if isinstance(x, dict):
            return {k: limpo(v) for k, v in x.items() if k not in _VOLATEIS + ("versao_anterior", "impressao", "universo", "leituras")}
        return [limpo(i) for i in x] if isinstance(x, list) else x
    return hashlib.sha256(json.dumps(limpo(d), ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def ultimo(sb, event_id: str) -> Optional[dict]:
    r = (sb.table("dossies_enriquecimento").select("versao, conteudo").eq("event_id", event_id).order("versao", desc=True).limit(1).execute().data)
    return r[0] if r else None


def gravar(sb, evento: dict, etapa: str, d: dict, anterior: Optional[dict]) -> Optional[int]:
    """Grava versão nova só se algo mudou. Devolve a versão gravada ou None."""
    marca = impressao(d)
    if anterior and anterior["conteudo"].get("impressao") == marca:
        return None
    versao = (anterior["versao"] if anterior else 0) + 1
    # o hash da linha inclui a versão anterior: voltar a um conteúdo antigo também é um passo da história
    linha = hashlib.sha256(f"{d.get('versao_anterior')}|{marca}".encode()).hexdigest()
    sb.table("dossies_enriquecimento").insert({"empresa_id": evento["empresa_id"], "event_id": evento["id"], "versao": versao, "etapa": etapa,
                                               "hash_conteudo": linha,
                                               "conteudo": json.loads(json.dumps({**d, "impressao": marca}, default=str))}).execute()
    return versao


def candidatos(sb, empresa_id: str, desde: date, limite: int) -> List[dict]:
    """Eventos criados, ou que ganharam prova, a partir de `desde`. O histórico anterior não é reprocessado."""
    ids: List[str] = []
    for tabela, coluna in (("events", "id"), ("evidencias", "event_id")):
        n = 0
        while True:
            lote = (sb.table(tabela).select(f"id, {coluna}" if coluna != "id" else "id").eq("empresa_id", empresa_id).gte("created_at", desde.isoformat())
                    .order("created_at", desc=True).range(n, n + 999).execute().data)
            ids += [x[coluna] for x in lote if x.get(coluna)]
            n += len(lote)
            if len(lote) < 1000:
                break
    saida, unicos = [], list(dict.fromkeys(ids))
    for i in range(0, len(unicos), 100):
        lote = sb.table("events").select("*").eq("empresa_id", empresa_id).in_("id", unicos[i:i + 100]).execute().data
        saida += [e for e in lote if e.get("status_editorial") not in FORA]
        if len(saida) >= limite:
            break
    return saida[:limite]


def rodar(sb, empresa: dict, desde: date, limite: int = 50, valendo: bool = False, etapas: Iterable[str] = ETAPAS) -> dict:
    """Enriquece os eventos recentes da empresa. Sem `valendo` só mostra; um evento com erro não para os demais."""
    etapas = tuple(etapas)
    regras = [r for r in _regras(sb, empresa["id"]) if isinstance(r.get("config_json"), dict) and r["config_json"].get("chave")]
    por_id = {r["id"]: r for r in regras}
    saida = {"empresa": empresa["slug"], "desde": desde.isoformat(), "gravou": valendo, "dossies": [], "erros": []}
    for e in candidatos(sb, empresa["id"], desde, limite):
        try:
            antes = ultimo(sb, e["id"])
            cfg = (por_id.get(e.get("regra_evento_id")) or {}).get("config_json", {}).get("enriquecimento")
            d = montar(sb, e, cfg, regras, antes and antes["conteudo"], etapas)
            versao = gravar(sb, e, etapas[-1], d, antes) if valendo else None
            estados: Dict[str, int] = {}
            for t in d["trilhas"]:
                estados[t["estado"]] = estados.get(t["estado"], 0) + 1
            saida["dossies"].append({"id_evento": e["id_evento"], "versao": versao, "trilhas": estados, "calculos": len(d["calculos"]),
                                     "factual_pode_seguir": d["factual_pode_seguir"]})
        except Exception as x:  # noqa: BLE001
            saida["erros"].append({"id_evento": e["id_evento"], "erro": f"{type(x).__name__}: {x}"[:300]})
    return saida


def _regras(sb, empresa_id: str) -> List[dict]:
    carteiras = [c["id"] for c in sb.table("carteiras").select("id").eq("empresa_id", empresa_id).execute().data]
    return sb.table("regras_evento").select("*").in_("carteira_id", carteiras).order("versao", desc=True).limit(1000).execute().data if carteiras else []
