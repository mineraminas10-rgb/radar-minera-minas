"""Falas, respostas, posições coletivas e atos em torno de um evento, dentro do dossiê. Sem rede e sem IA.

Quem conta, onde e com que efeito é configuração da regra (`enriquecimento.manifestacoes`), nunca código:
    territorio    {ufs, faixas: [{minimo, rotulo, exige_efeito_local}]}   minimo = quantos envolvidos distintos das ufs
    papeis        {contam: [...], coletivos: [...]}                       quem conta para a faixa; quem fala por um grupo
    consequencias [...]                                                   o que faz uma fala abrir apuração
    tratamentos   [{chave, rotulo, classes, papeis, exige_acrescimo}]     do mais forte ao mais simples: vale o primeiro que couber
    exige_cobertura   true = sem o endereço do que já saiu na imprensa, nada é sugerido

A classe sai da prova registrada, não de rótulo escolhido por quem preenche:
    desdobramento    há ato com tipo, número, data, etapa e endereço
    coletiva         há documento do grupo (nota, orientação, assinaturas); sem ele a fala é individual
    resposta_direta  aponta para outra manifestação do dossiê, posterior ou do mesmo dia, com a prova de que responde a ela
    independente     as demais: duas reações ao mesmo fato não são uma troca

O partido é guardado para identificar a pessoa e não entra em conta nenhuma.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

CLASSES = ("desdobramento", "coletiva", "resposta_direta", "independente")
SECOES = {"territorio", "papeis", "consequencias", "tratamentos", "exige_cobertura"}
OBRIGATORIOS = ("id", "autor", "papel", "uf", "data", "url", "localizador", "trecho")
OPCIONAIS = ("partido", "casa", "responde_a", "prova_da_resposta", "coletiva", "ato", "consequencia", "acrescenta")
DO_ATO = ("tipo", "numero", "data", "etapa", "url")
DA_COBERTURA = ("veiculo", "url", "frase")


def _cheio(x: Any) -> bool:
    return isinstance(x, str) and bool(x.strip())


def _textos(x: Any, vazia: bool = False) -> bool:
    return isinstance(x, list) and (vazia or bool(x)) and all(_cheio(i) for i in x)


def erros(c: Any) -> List[str]:
    """Erros da configuração. Espelhado em assets/regras-motor.js."""
    onde = "enriquecimento.manifestacoes"
    if not isinstance(c, dict):
        return [f"{onde}: precisa ser um objeto"]
    saida = [f"{onde}: chaves desconhecidas"] if set(c) - SECOES else []
    t, p = c.get("territorio"), c.get("papeis")
    faixas = t.get("faixas") if isinstance(t, dict) else None
    if not isinstance(t, dict) or set(t) - {"ufs", "faixas"} or not _textos(t.get("ufs")):
        saida.append(f"{onde}.territorio: informe ufs e faixas")
    if (not isinstance(faixas, list) or not faixas
            or any(not isinstance(f, dict) or set(f) - {"minimo", "rotulo", "exige_efeito_local"} or type(f.get("minimo")) is not int or f["minimo"] < 0
                   or not _cheio(f.get("rotulo")) or type(f.get("exige_efeito_local", False)) is not bool for f in faixas)
            or len({f["minimo"] for f in faixas}) != len(faixas)):
        saida.append(f"{onde}.territorio.faixas: cada uma com minimo inteiro sem repetir, rotulo e exige_efeito_local opcional")
    if not isinstance(p, dict) or set(p) - {"contam", "coletivos"} or not _textos(p.get("contam")) or not _textos(p.get("coletivos", []), True):
        saida.append(f"{onde}.papeis: contam e coletivos são listas de textos")
    if not _textos(c.get("consequencias", []), True):
        saida.append(f"{onde}.consequencias: lista de textos")
    if type(c.get("exige_cobertura", False)) is not bool:
        saida.append(f"{onde}.exige_cobertura: verdadeiro ou falso")
    ts = c.get("tratamentos")
    if (not isinstance(ts, list) or not ts
            or any(not isinstance(x, dict) or set(x) - {"chave", "rotulo", "classes", "papeis", "exige_acrescimo"} or not _cheio(x.get("chave"))
                   or not _cheio(x.get("rotulo")) or not _textos(x.get("classes", []), True) or set(x.get("classes", [])) - set(CLASSES)
                   or not _textos(x.get("papeis", []), True) or type(x.get("exige_acrescimo", False)) is not bool for x in ts)
            or len({x["chave"] for x in ts}) != len(ts)):
        saida.append(f"{onde}.tratamentos: cada um com chave sem repetir, rotulo e, se quiser, classes, papeis e exige_acrescimo")
    return saida


def _data(x: Any) -> Optional[date]:
    try:
        return date.fromisoformat(x)
    except (TypeError, ValueError):
        return None


def _link(x: Any) -> bool:
    return isinstance(x, str) and x.startswith("https://")


def _prova(x: Any, campos: tuple) -> bool:
    return isinstance(x, dict) and set(x) == set(campos) and all(_cheio(x[k]) for k in campos) and _link(x["url"]) and ("data" not in campos or bool(_data(x["data"])))


def erros_das_entradas(cfg: dict, itens: Dict[str, dict], cobertura: List[dict], efeito: Optional[dict]) -> List[str]:
    """Sem endereço, trecho e localização na fonte original, a manifestação não entra."""
    saida, papeis = [], set(cfg["papeis"]["contam"]) | set(cfg["papeis"].get("coletivos", []))
    for i, m in itens.items():
        extra = set(m) - set(OBRIGATORIOS) - set(OPCIONAIS)
        faltam = [k for k in OBRIGATORIOS if not _cheio(m.get(k))]
        if extra or faltam:
            saida.append(f"manifestação {i}: " + "; ".join(filter(None, [faltam and "falta " + ", ".join(faltam), extra and "chaves desconhecidas " + ", ".join(sorted(extra))])))
            continue
        if not _data(m["data"]) or not _link(m["url"]):
            saida.append(f"manifestação {i}: data AAAA-MM-DD e endereço https da fala original")
        if m["papel"] not in papeis:
            saida.append(f"manifestação {i}: papel {m['papel']!r} não está na regra")
        if m.get("consequencia") and m["consequencia"] not in cfg.get("consequencias", []):
            saida.append(f"manifestação {i}: consequência {m['consequencia']!r} não está na regra")
        if m.get("coletiva") and not _prova(m["coletiva"], ("tipo", "url")):
            saida.append(f"manifestação {i}: posição coletiva exige tipo e endereço do documento do grupo")
        if m.get("ato") and not _prova(m["ato"], DO_ATO):
            saida.append(f"manifestação {i}: ato exige " + ", ".join(DO_ATO))
        alvo = itens.get(m.get("responde_a"))
        if m.get("responde_a"):
            if alvo is None or m["responde_a"] == i:
                saida.append(f"manifestação {i}: responde a {m['responde_a']!r}, que não está no dossiê")
            elif not _cheio(m.get("prova_da_resposta")):
                saida.append(f"manifestação {i}: diga o que prova que ela responde a {m['responde_a']}")
            elif _data(m["data"]) and _data(alvo.get("data")) and _data(m["data"]) < _data(alvo["data"]):
                saida.append(f"manifestação {i}: é anterior à fala a que responderia")
    if any(not _prova(x, DA_COBERTURA) for x in cobertura):
        saida.append("cobertura: cada uma com veiculo, url e a frase do que já saiu")
    if efeito and not _prova(efeito, ("texto", "url")):
        saida.append("efeito local: texto e endereço da prova")
    return saida


def classe(m: dict) -> str:
    return "desdobramento" if m.get("ato") else "coletiva" if m.get("coletiva") else "resposta_direta" if m.get("responde_a") else "independente"


def _cabe(t: dict, m: dict) -> bool:
    criterios = [m["classe"] in t["classes"] if t.get("classes") else False, m["papel_provado"] in t["papeis"] if t.get("papeis") else False]
    return (any(criterios) or not (t.get("classes") or t.get("papeis"))) and (not t.get("exige_acrescimo") or _cheio(m.get("acrescenta")))


def montar(cfg: dict, novas: Optional[dict] = None, anterior: Optional[dict] = None) -> Optional[dict]:
    """Seção `manifestacoes` do dossiê. O que já estava registrado segue adiante; id repetido corrige, id novo é fato novo.

    novas = {itens: [...], cobertura: [...], efeito_local: {texto, url}, fato_que_reabre: texto, relacionados: [id_evento]}"""
    novas, velha = novas or {}, anterior or {}
    if not novas:
        return anterior
    if set(novas) - {"itens", "cobertura", "efeito_local", "fato_que_reabre", "relacionados"}:
        raise ValueError("manifestações: chaves desconhecidas")
    guardadas = {m["id"]: {k: v for k, v in m.items() if k in OBRIGATORIOS + OPCIONAIS} for m in velha.get("itens", [])}
    chegaram = {str(m.get("id") or f"#{n}"): m for n, m in enumerate(novas.get("itens", []), 1)}
    if len(chegaram) != len(novas.get("itens", [])):
        raise ValueError("manifestações: id repetido no mesmo envio")
    itens = {**guardadas, **chegaram}
    cobertura = list({x.get("url") if isinstance(x, dict) else str(x): x for x in [*velha.get("cobertura", []), *novas.get("cobertura", [])]}.values())
    efeito = novas.get("efeito_local") or velha.get("efeito_local")
    ruins = erros_das_entradas(cfg, itens, cobertura, efeito)
    if ruins:
        raise ValueError("; ".join(ruins))
    coletivos, prontos = set(cfg["papeis"].get("coletivos", [])), []
    for m in sorted(itens.values(), key=lambda x: (x["data"], x["id"])):
        m = {**m, "classe": classe(m), "papel_provado": m["papel"]}
        if m["papel"] in coletivos and not (m.get("coletiva") or m.get("ato")):
            m.update(papel_provado="individual", alerta="Sem documento do grupo: vale como fala de quem assina, não como posição coletiva.")
        m["abre_apuracao"] = bool(m.get("consequencia") or m.get("ato"))
        m["tratamentos"] = [t["chave"] for t in cfg["tratamentos"] if _cabe(t, m)]
        prontos.append(m)
    t = cfg["territorio"]
    locais = sorted({m["autor"].strip().casefold() for m in prontos if m["uf"] in t["ufs"] and m["papel"] in cfg["papeis"]["contam"]})
    faixa = next((f for f in sorted(t["faixas"], key=lambda f: -f["minimo"]) if len(locais) >= f["minimo"]), None)
    # novo é o que entrou desde a última versão resolvida: completar uma pendência ou corrigir um dado não apaga a novidade
    chegou = set(chegaram) - set(guardadas)
    em_aberto = bool(velha) and (bool(velha["pendencias"]) or not chegou)
    fatos_novos = sorted(chegou | set(velha["fatos_novos"] if em_aberto else []))
    reabertura = velha["reabertura"] if em_aberto else bool(guardadas)
    fato_que_reabre = novas.get("fato_que_reabre") or (velha.get("fato_que_reabre") if em_aberto else None)
    pendencias = []
    if faixa is None:
        pendencias.append("nenhuma faixa territorial da regra alcança o caso")
    elif faixa.get("exige_efeito_local") and not efeito:
        pendencias.append(f"faixa {faixa['rotulo']}: falta provar o efeito local")
    if cfg.get("exige_cobertura") and not cobertura:
        pendencias.append("falta o endereço do que já saiu na imprensa, com uma frase")
    if reabertura and not _cheio(fato_que_reabre):
        pendencias.append("assunto já registrado: diga qual fato reabre")
    # numa volta ao assunto, o que define o tratamento é o fato novo, não o que já foi tratado
    base = [m for m in prontos if m["id"] in fatos_novos]
    cabem = [x for x in cfg["tratamentos"] if any(x["chave"] in m["tratamentos"] for m in base)]
    return {"itens": prontos, "cobertura": cobertura, "efeito_local": efeito, "faixa": faixa and faixa["rotulo"], "envolvidos_locais": len(locais),
            "fatos_novos": fatos_novos, "reabertura": reabertura, "fato_que_reabre": fato_que_reabre,
            "relacionados": sorted({*velha.get("relacionados", []), *novas.get("relacionados", [])}), "pendencias": pendencias,
            "tratamento_sugerido": cabem[0]["chave"] if cabem and not pendencias else None}
