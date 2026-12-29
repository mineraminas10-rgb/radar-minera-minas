"""Por que um ato de empresa grande merece atenção: três situações independentes, cada uma com nível e pontos próprios.

    impacto_comprovado      um documento descreve o impacto ambiental, social ou econômico (o ato ou outro do mesmo processo)
    impacto_potencial       a área do processo sobrepõe ou está perto de área protegida, terra indígena, quilombo...
    relevancia_estrategica  mineral estratégico, área mínima ou mais de um município

Basta uma. Nenhuma depende da outra: o impacto não precisa estar escrito no ato para o caso contar. Quando há mais de
uma, vale a de mais pontos, as outras ficam registradas e nada é somado. Impacto potencial é indício de localização,
não prova de dano, e nunca é tratado como comprovado. O campo `resultado` separa quatro respostas: impacto_comprovado,
impacto_potencial, sem_sobreposicao (tudo foi lido e nada apareceu) e indeterminado (faltou dado). Todos os valores vêm da regra da carteira (m9a.relevancia).

`localizacao` diz o que o mapa mostrou, sem misturar com o impacto: "sobreposicao" (a área entra no território ou contém o
ponto) ou "proximidade" (só está a menos da distância da carteira). A distância é parâmetro editorial, não definição legal.
"""
from __future__ import annotations

from typing import List, Optional

import cruzamento_geografico as geo

COMPROVADO, POTENCIAL, ESTRATEGICA = "impacto_comprovado", "impacto_potencial", "relevancia_estrategica"
SITUACOES = (COMPROVADO, POTENCIAL, ESTRATEGICA)
TIPOS_DE_IMPACTO = ("ambiental", "social", "economico")
TIPOS_DE_AFIRMACAO = ("fato", "decisao", "entendimento_orgao")     # alegação e inferência não comprovam impacto
CRITERIOS_ESTRATEGICOS = ("mineral", "area_min", "varios_municipios")


def aplica(cfg: Optional[dict], objeto: str, fase: str, empresa_grande: bool) -> bool:
    return bool(cfg) and objeto in cfg["objetos"] and fase == cfg["fase"] and (empresa_grande or not cfg["exige_empresa_grande"])


def _impactos_no_texto(cfg: dict, textos: List[dict], tipos: tuple = TIPOS_DE_IMPACTO) -> tuple:
    """(afirmados, a verificar). Termo negado ("sem supressão de vegetação") não conta. Termo com ressalva por perto
    ("risco de", "poderá", "autoriza", "alega") é hipótese, previsão, alegação ou licença: fica como indício, não como prova."""
    from criticidade import _casa, normalizar
    afirmados, a_verificar = [], []
    for t in textos:
        tokens = normalizar(t.get("texto")).split()
        for tipo in tipos:
            for termo in cfg["termos"][tipo]:
                tamanho, indicio = len(normalizar(termo.replace("*", "")).split()), None
                for i in range(len(tokens)):
                    antes = tokens[max(0, i - cfg["janela_negacao"]):i]
                    depois = tokens[i + tamanho:i + tamanho + cfg["janela_negacao"]]
                    if _casa(tokens[i:i + tamanho], termo) and not any(_casa(antes, n) for n in cfg["negacoes"]):
                        achado = {"tipo": tipo, "termo": termo, "origem": t.get("origem"), "url": t.get("url"),
                                        "trecho": " ".join(tokens[max(0, i - 8):i + tamanho + 8])}
                        if not any(_casa(antes, x) or _casa(depois, x) for x in cfg["ressalvas"]):
                            afirmados.append(achado)
                            indicio = None
                            break
                        indicio = indicio or achado
                if indicio:
                    a_verificar.append(indicio)
    return afirmados, a_verificar


def avaliar(cfg: dict, criterios: dict, textos: List[dict], cruzamento: Optional[dict]) -> dict:
    """`criterios`: {mineral, area_min, varios_municipios}. `textos`: [{texto, origem}]. `cruzamento`: Cruzador.cruzar()."""
    s = cfg["situacoes"]
    achadas, a_verificar = {}, []
    if COMPROVADO in s:
        impactos, a_verificar = _impactos_no_texto(s[COMPROVADO], textos)
        if impactos:
            achadas[COMPROVADO] = impactos
    if POTENCIAL in s and cruzamento and cruzamento["achados"]:
        achadas[POTENCIAL] = cruzamento["achados"]
    if ESTRATEGICA in s:
        presentes = [c for c in s[ESTRATEGICA]["criterios"] if criterios.get(c)]
        if presentes:
            achadas[ESTRATEGICA] = presentes
    principal = max(achadas, key=lambda k: (s[k]["pontos"], -SITUACOES.index(k)), default=None)
    if POTENCIAL in s and not cruzamento:
        cruzamento = {"situacao": geo.NAO_REALIZADO, "achados": [], "falhas": {"cruzamento": "não consultado"}, "area": None,
                      "camadas_lidas": [], "limitacoes": []}
    resultado = (COMPROVADO if COMPROVADO in achadas else POTENCIAL if POTENCIAL in achadas
                 else cruzamento["situacao"] if POTENCIAL in s else None)
    relacoes = {a["relacao"] for a in achadas.get(POTENCIAL, [])}
    localizacao = "proximidade" if relacoes == {"proximidade"} else "sobreposicao" if relacoes else None
    return {"principal": principal, "resultado": resultado, "localizacao": localizacao, "situacoes": achadas, "indicios_a_verificar": a_verificar,
            "nivel": s[principal]["nivel"] if principal else None, "pontos": s[principal]["pontos"] if principal else None,
            "entra_na_fila": any(s[k]["entra_na_fila"] for k in achadas),
            "documentos_consultados": [t.get("origem") for t in textos],
            "cruzamento": {k: v for k, v in cruzamento.items() if k != "achados"} if POTENCIAL in s else None}


def motivos(r: dict) -> List[str]:
    saida = []
    for nome, itens in r["situacoes"].items():
        if nome == ESTRATEGICA:
            saida += [f"{nome}:{i}" for i in itens]
        elif nome == COMPROVADO:
            saida += sorted({f"{nome}:{i['tipo']}:{i['termo']}" for i in itens})
        else:
            saida += sorted({f"{nome}:{i['relacao']}:{i['camada']}" for i in itens})
    if r["cruzamento"] and r["cruzamento"]["situacao"] == geo.NAO_REALIZADO:
        saida.append("cruzamento_geografico_indeterminado")
    return saida


def erros(cfg, par: dict, onde: str = "m9a.relevancia") -> List[str]:
    if not isinstance(cfg, dict):
        return [f"{onde}: ausente"]
    saida = []
    objetos = {o["objeto"] for o in par["m9a"]["objetos"]}
    # lista vazia só quando os atos são todos avaliados por causa e consequência (m9a.contexto)
    if set(cfg.get("objetos") or []) - objetos or not cfg.get("objetos") and not par["m9a"].get("contexto"):
        saida.append(f"{onde}.objetos: lista de objetos da régua ({sorted(objetos)})")
    if cfg.get("fase") not in ("efetiva", "indefinida"):
        saida.append(f"{onde}.fase: 'efetiva' ou 'indefinida'")
    if not isinstance(cfg.get("exige_empresa_grande"), bool):
        saida.append(f"{onde}.exige_empresa_grande: verdadeiro ou falso")
    s = cfg.get("situacoes")
    if not isinstance(s, dict) or not s or set(s) - set(SITUACOES):
        return saida + [f"{onde}.situacoes: use {list(SITUACOES)}"]
    teto = par["score_final"]["teto_incidente"]
    for nome, c in s.items():
        cam = f"{onde}.situacoes.{nome}"
        if c.get("nivel") not in par["niveis"]:
            saida.append(f"{cam}.nivel: um de {par['niveis']}")
        p = c.get("pontos")
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 < p <= teto:
            saida.append(f"{cam}.pontos: de 1 a {teto} (está {p!r})")
        if not isinstance(c.get("entra_na_fila"), bool):
            saida.append(f"{cam}.entra_na_fila: verdadeiro ou falso")
    if COMPROVADO in s:
        c = s[COMPROVADO]
        t = c.get("termos")
        if not isinstance(t, dict) or set(t) != set(TIPOS_DE_IMPACTO) or not all(
                isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v) for v in t.values()):
            saida.append(f"{onde}.situacoes.{COMPROVADO}.termos: listas {list(TIPOS_DE_IMPACTO)}")
        if not isinstance(c.get("negacoes"), list) or not isinstance(c.get("ressalvas"), list) or not c["ressalvas"] or isinstance(c.get("janela_negacao"), bool) or not isinstance(c.get("janela_negacao"), int):
            saida.append(f"{onde}.situacoes.{COMPROVADO}: negacoes e ressalvas (listas) e janela_negacao (inteiro)")
        o = c.get("outros_documentos")
        if not isinstance(o, dict) or not isinstance(o.get("usar"), bool) or not isinstance(o.get("tipos_afirmacao"), list) \
                or not o["tipos_afirmacao"] or set(o["tipos_afirmacao"]) - set(TIPOS_DE_AFIRMACAO):
            saida.append(f"{onde}.situacoes.{COMPROVADO}.outros_documentos: usar (sim/não) e tipos_afirmacao entre {list(TIPOS_DE_AFIRMACAO)}")
    if POTENCIAL in s:
        saida += geo.erros(s[POTENCIAL].get("cruzamento"), f"{onde}.situacoes.{POTENCIAL}.cruzamento")
    if ESTRATEGICA in s:
        c = s[ESTRATEGICA].get("criterios")
        if not c or set(c) - set(CRITERIOS_ESTRATEGICOS):
            saida.append(f"{onde}.situacoes.{ESTRATEGICA}.criterios: use {list(CRITERIOS_ESTRATEGICOS)}")
    return saida
