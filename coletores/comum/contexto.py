"""Relevância pela causa, pelo contexto e pela consequência, nunca pela natureza do ato.

Vale para os objetos que a regra da carteira listar em `m9a.contexto.objetos` (o primeiro é a suspensão judicial de lavra).
Para eles o ato sozinho vale zero, e o porte sozinho também. A resposta é uma destas quatro:

    comprovado       um documento afirma o impacto: pontua pelo grau do impacto; abrangência e porte só ajustam essa nota
    a_apurar         há indício (causa sensível, impacto citado com ressalva, área sobre território protegido), sem prova:
                     zero ponto, sem prioridade, e o caso fica em apuração para uma pessoa conferir
    sem_consequencia a causa é conhecida e meramente administrativa, sem impacto descrito: zero ponto, fora da fila
    indeterminado    o ato não diz a causa e nada foi encontrado: zero ponto, fora da fila

Ordem de paralisar escrita no ato não é prova de que a operação parou: a frase padrão da ANM é retirada antes da busca de
impacto e aparece só em `operacao`. Termos, graus, pontos, ajustes, porte e indícios vêm todos da regra da carteira.
"""
from __future__ import annotations

import re
from typing import List, Optional

import relevancia

COMPROVADO, A_APURAR, SEM_CONSEQUENCIA, INDETERMINADO = "comprovado", "a_apurar", "sem_consequencia", "indeterminado"
ABRANGENCIAS = ("parcial", "integral", "temporaria", "definitiva")
PORTES = ("empresa_grande", "area_grande", "varios_municipios")
PORTES_OPCIONAIS = ("mineral_estrategico",)
FORA_DA_LISTA = ("outro", "rotina")      # objetos que a régua atribui sozinha, sem palavra na lista de objetos
FASES = ("pedido", "negativa", "efetiva", "indefinida")
RELACOES = ("sobreposicao", "dentro_da_area", "proximidade")
ORIGEM_DO_ATO = "(SCM/ANM)"


def aplica(cfg: Optional[dict], objeto: str) -> bool:
    return bool(cfg) and objeto in cfg["objetos"]


def relacoes_do_mapa(cfg: Optional[dict], objeto: str, fase: str, empresa_grande: bool) -> tuple:
    """Relações com território protegido que valem como indício para este ato. Vazio: o mapa nem precisa ser consultado.
    `indicios_do_mapa` da carteira: sim/não para todos os atos, ou uma lista por objeto, fase e relação."""
    if not aplica(cfg, objeto):
        return ()
    mapa = cfg["indicios_do_mapa"]
    if isinstance(mapa, bool):
        return RELACOES if mapa else ()
    return tuple(r for m in mapa if objeto in m["objetos"] and fase in m["fases"] and (empresa_grande or not m["so_empresa_grande"])
                 for r in m["relacoes"])


def _outros_documentos_pontuam(cfg: dict, objeto: Optional[str]) -> bool:
    """Impacto descrito em outro documento do processo pode não ter relação com este ato: a carteira diz para quais atos ele pontua."""
    v = cfg["pontua_com_outros_documentos"]
    return v if isinstance(v, bool) else objeto in v


def _sem_padrao(texto: str, frases: List[str]) -> str:
    from criticidade import normalizar
    t = f" {normalizar(texto)} "
    for f in frases:
        t = t.replace(f" {normalizar(f)} ", " ")
    return t.strip()


def _numeros(texto: str) -> str:
    """'1.200 pessoas' e '40,5 milhões' viram '1200 pessoas' e '40 milhões': a pontuação some na normalização."""
    return re.sub(r"(?<=\d),\d+", "", re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", texto or ""))


def _grau_da_quantidade(cfg: dict, tipo: str, trecho: str) -> tuple:
    """Maior grau que as quantidades do trecho sustentam ('demissão de 800 trabalhadores')."""
    from criticidade import _casa
    tokens, melhor = trecho.split(), (None, None)
    for q in cfg.get("quantidades") or []:
        for i, t in enumerate(tokens[:-1]):
            if q["tipo"] == tipo and t.isdigit() and any(_casa(tokens[i + 1:i + 1 + len(u.split())], u) for u in q["unidades"]):
                for f in q["faixas"]:
                    if int(t) >= f["minimo"] and (melhor[0] is None or _pontos(cfg, f["grau"]) > _pontos(cfg, melhor[0])):
                        melhor = (f["grau"], f"{t} {tokens[i + 1]}")
    return melhor


def _pontos(cfg: dict, grau: str) -> float:
    return cfg["impactos"]["graus"][grau]["pontos"]


def avaliar(cfg: dict, base: dict, porte: dict, textos: List[dict], cruzamento: Optional[dict], objeto: str, fase: str) -> dict:
    """`base`: situação impacto_comprovado da mesma régua, de onde vêm negações, ressalvas e janela. `porte`: {empresa_grande,
    area_grande, varios_municipios, mineral_estrategico}. `textos`: [{texto, origem, url}]. `cruzamento`: Cruzador.cruzar()."""
    leitura = {k: base[k] for k in ("negacoes", "ressalvas", "janela_negacao")}
    limpos = [{**t, "texto": _sem_padrao(_numeros(t.get("texto")), cfg["textos_padrao"])} for t in textos]

    def procurar(grupos: dict, onde=limpos, com_ressalva=True) -> tuple:
        return relevancia._impactos_no_texto({**leitura, "ressalvas": leitura["ressalvas"] if com_ressalva else [], "termos": grupos},
                                             onde, tuple(grupos))

    comprovados, indicios = [], []
    for tipo in relevancia.TIPOS_DE_IMPACTO:
        for faixa in cfg["impactos"][tipo]:
            sim, talvez = procurar({tipo: faixa["termos"]})
            for a in sim:
                grau, medida = _grau_da_quantidade(cfg, tipo, a["trecho"])
                usa = grau if grau and _pontos(cfg, grau) > _pontos(cfg, faixa["grau"]) else faixa["grau"]
                no_ato = str(a["origem"] or "").endswith(ORIGEM_DO_ATO)
                a = {**a, "grau": usa, "medida": medida, "ligacao": "no_ato" if no_ato else "outro_documento_do_processo"}
                if no_ato or _outros_documentos_pontuam(cfg, objeto):
                    comprovados.append(a)
                else:
                    indicios.append({**a, "motivo": "outro_documento"})
            indicios += [{**a, "motivo": "impacto_com_ressalva"} for a in talvez]
    # a causa é lida mesmo com ressalva ("risco de rompimento" é causa de segurança); negada não conta
    causas = {}
    for a in procurar({k: c["termos"] for k, c in cfg["causas"].items()}, com_ressalva=False)[0]:
        causas.setdefault(a["tipo"], []).append(a)
    indicios += [{**a, "motivo": "causa"} for k, achados in causas.items() if cfg["causas"][k]["pede_apuracao"] for a in achados]
    # só o próprio ato diz a causa dele; a causa lida em outro documento do processo é pista, a confirmar
    no_ato = {k for k, achados in causas.items() if any(str(a["origem"] or "").endswith(ORIGEM_DO_ATO) for a in achados)}
    valem = relacoes_do_mapa(cfg, objeto, fase, bool(porte.get("empresa_grande")))
    indicios += [{**a, "motivo": "localizacao"} for a in (cruzamento or {}).get("achados") or [] if a.get("relacao", "proximidade") in valem]
    extensao = {k: [a["trecho"] for a in procurar({k: cfg["abrangencia"][k]["termos"]})[0]] for k in ABRANGENCIAS}
    extensao = {k: v for k, v in extensao.items() if v}
    operacao = {"paralisacao_determinada_no_ato": any(_sem_padrao(t.get("texto") or "", cfg["textos_padrao"]) != _sem_padrao(t.get("texto") or "", [])
                                                      for t in textos),
                "atividades_afetadas": [{k: a[k] for k in ("trecho", "origem", "url")} for a in procurar({"operacao": cfg["operacao_afetada"]})[0]]}

    r = {"causas": causas, "causa": sorted(no_ato) or ["desconhecida"],
         "causa_a_confirmar": sorted(set(causas) - set(no_ato)), "cruzamento": cruzamento, "impactos_comprovados": comprovados, "indicios": indicios,
         "abrangencia": extensao, "operacao": operacao, "porte": [p for p in PORTES + PORTES_OPCIONAIS if porte.get(p) and p in cfg["porte"]], "grau": None, "nivel": None,
         "pontos": 0.0, "bonus_porte": 0.0, "documentos_consultados": [{"origem": t.get("origem"), "url": t.get("url")} for t in textos]}
    if comprovados:
        r["resultado"] = COMPROVADO
        principal = max(comprovados, key=lambda a: _pontos(cfg, a["grau"]))
        r["grau"], r["nivel"] = principal["grau"], cfg["impactos"]["graus"][principal["grau"]]["nivel"]
        r["pontos"] = _pontos(cfg, principal["grau"]) + sum(cfg["abrangencia"][k]["pontos"] for k in extensao)
        r["bonus_porte"] = min(float(cfg["porte"]["teto"]), float(sum(cfg["porte"][p] for p in r["porte"])))
    elif indicios and fase not in cfg.get("fases_sem_apuracao", ()):     # protocolo de rotina cita licença e barragem sem ser fato novo
        r["resultado"] = A_APURAR
    else:
        r["resultado"] = SEM_CONSEQUENCIA if no_ato else INDETERMINADO
    r["entra_na_fila"] = r["resultado"] in (COMPROVADO, A_APURAR)
    return r


def motivos(r: dict) -> List[str]:
    return ([f"contexto={r['resultado']}"] + [f"causa={c}" for c in r["causa"]]
            + [f"causa_a_confirmar={c}" for c in r["causa_a_confirmar"]]
            + sorted({f"impacto_comprovado:{i['tipo']}:{i['grau']}:{i['termo']}" for i in r["impactos_comprovados"]})
            + sorted({f"indicio:{i['motivo']}:{i.get('termo') or i.get('camada')}" for i in r["indicios"]})
            + [f"abrangencia={k}" for k in r["abrangencia"]] + [f"porte_modula:{p}" for p in r["porte"] if r["bonus_porte"]])


def erros(cfg, par: dict, onde: str = "m9a.contexto") -> List[str]:
    if cfg is None:
        return []
    campos = {"objetos", "textos_padrao", "causas", "impactos", "quantidades", "abrangencia", "operacao_afetada", "porte",
              "indicios_do_mapa", "pontua_com_outros_documentos"}
    if not isinstance(cfg, dict) or set(cfg) - {"descricao", "fases_sem_apuracao"} != campos:
        return [f"{onde}: precisa ter exatamente {sorted(campos)}"]
    saida, teto = [], par["score_final"]["teto_incidente"]

    def termos(v, cam, vazio=False):
        if not isinstance(v, list) or (not v and not vazio) or any(not isinstance(x, str) or not x.strip() for x in v):
            saida.append(f"{cam}: lista de textos")

    def numero(v, minimo, maximo, cam):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not minimo <= v <= maximo:
            saida.append(f"{cam}: de {minimo} a {maximo} (está {v!r})")
    objetos = {o["objeto"] for o in par["m9a"]["objetos"]}
    if not cfg["objetos"] or set(cfg["objetos"]) - objetos - set(FORA_DA_LISTA):
        saida.append(f"{onde}.objetos: lista de objetos da régua ({sorted(objetos)})")
    if set(cfg["objetos"]) & set((par["m9a"].get("relevancia") or {}).get("objetos") or []):
        saida.append(f"{onde}.objetos: o mesmo objeto não pode estar em relevancia e em contexto")
    if relevancia.COMPROVADO not in ((par["m9a"].get("relevancia") or {}).get("situacoes") or {}):
        saida.append(f"{onde}: usa negações e ressalvas de relevancia.situacoes.{relevancia.COMPROVADO}, que falta")
    termos(cfg["textos_padrao"], f"{onde}.textos_padrao", vazio=True)
    termos(cfg["operacao_afetada"], f"{onde}.operacao_afetada")
    if not isinstance(cfg.get("fases_sem_apuracao", []), list) or set(cfg.get("fases_sem_apuracao", [])) - set(FASES):
        saida.append(f"{onde}.fases_sem_apuracao: lista entre {list(FASES)}")
    v = cfg["pontua_com_outros_documentos"]
    if not isinstance(v, bool) and (not isinstance(v, list) or set(v) - set(cfg["objetos"])):
        saida.append(f"{onde}.pontua_com_outros_documentos: verdadeiro, falso ou lista de objetos deste bloco")
    v = cfg["indicios_do_mapa"]
    if not isinstance(v, bool):
        for i, m in enumerate(v if isinstance(v, list) else [None]):
            if not isinstance(m, dict) or set(m) != {"objetos", "fases", "relacoes", "so_empresa_grande"} or set(m["objetos"]) - set(cfg["objetos"]) \
                    or set(m["fases"]) - set(FASES) or set(m["relacoes"]) - set(RELACOES) or not isinstance(m["so_empresa_grande"], bool):
                saida.append(f"{onde}.indicios_do_mapa[{i}]: objetos deste bloco, fases {list(FASES)}, relacoes {list(RELACOES)} e so_empresa_grande")
    if not isinstance(cfg["causas"], dict) or not cfg["causas"]:
        return saida + [f"{onde}.causas: ao menos uma causa"]
    for k, c in cfg["causas"].items():
        termos(c.get("termos"), f"{onde}.causas.{k}.termos")
        if not isinstance(c.get("pede_apuracao"), bool):
            saida.append(f"{onde}.causas.{k}.pede_apuracao: verdadeiro ou falso")
    imp = cfg["impactos"]
    if not isinstance(imp, dict) or set(imp) != {"graus", *relevancia.TIPOS_DE_IMPACTO} or not imp["graus"]:
        return saida + [f"{onde}.impactos: graus e {list(relevancia.TIPOS_DE_IMPACTO)}"]
    for g, c in imp["graus"].items():
        numero(c.get("pontos"), 1, teto, f"{onde}.impactos.graus.{g}.pontos")
        if c.get("nivel") not in par["niveis"]:
            saida.append(f"{onde}.impactos.graus.{g}.nivel: um de {par['niveis']}")
    for tipo in relevancia.TIPOS_DE_IMPACTO:
        for i, f in enumerate(imp[tipo]):
            termos(f.get("termos"), f"{onde}.impactos.{tipo}[{i}].termos")
            if f.get("grau") not in imp["graus"]:
                saida.append(f"{onde}.impactos.{tipo}[{i}].grau: um de {list(imp['graus'])}")
    for i, q in enumerate(cfg["quantidades"]):
        termos(q.get("unidades"), f"{onde}.quantidades[{i}].unidades")
        if q.get("tipo") not in relevancia.TIPOS_DE_IMPACTO or not q.get("faixas") or any(f.get("grau") not in imp["graus"] for f in q["faixas"]):
            saida.append(f"{onde}.quantidades[{i}]: tipo de impacto e faixas com grau existente")
        for f in q.get("faixas") or []:
            numero(f.get("minimo"), 1, 10 ** 12, f"{onde}.quantidades[{i}].faixas.minimo")
    if set(cfg["abrangencia"]) != set(ABRANGENCIAS):
        saida.append(f"{onde}.abrangencia: {list(ABRANGENCIAS)}")
    for k, c in cfg["abrangencia"].items():
        termos(c.get("termos"), f"{onde}.abrangencia.{k}.termos")
        numero(c.get("pontos"), -teto, teto, f"{onde}.abrangencia.{k}.pontos")
    if set(cfg["porte"]) - set(PORTES_OPCIONAIS) != {*PORTES, "teto"}:
        saida.append(f"{onde}.porte: {[*PORTES, 'teto']}")
    for k, v in cfg["porte"].items():
        numero(v, 0, par["score_final"]["bonus_empresa_grande_porte"], f"{onde}.porte.{k}")
    return saida
