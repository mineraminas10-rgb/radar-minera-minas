"""Aplica uma regra genérica a um registro já lido. Determinístico, sem rede, sem banco e sem IA.

Seções da regra (config_json):
  identidade    {"prefixo": "exemplo-processo-", "campos": ["id"]}          o que torna o registro único
  filtros       {"incluir": [cond], "excluir": [cond],                      todas de incluir; nenhuma de excluir
                 "janela": {"campo", "dias_atras", "incluir_futuro", "sem_data": "pendencia|descartar|aceitar"}}
  novidade      {"vigiar": ["situacao", "valor"]}                           mudança nesses campos = atualização
  agrupar       opcional: {"somar": ["valor"], "juntar": ["municipio"]}     um evento por identidade, não por registro
                Os filtros valem para cada registro. Pontos, novidade e evento usam o conjunto: `somar` vira o total,
                `juntar` vira a lista sem repetição, `quantidade` conta os registros e campo que diverge fica vazio.
  evento        {"tipo_evento", "titulo": "Processo {numero}", "mapa": {"municipio": "campo"}, "fixos": {}, "url": "..."}
  pontuacao     {"base": 0, "gatilhos": [{"nome", "quando": cond, "pontos"}], "redutores": [...],
                 "tetos": [{"nome", "quando": cond, "maximo"}], "pisos": [{"nome", "quando": cond, "minimo"}]}
                 "impacto": {...} opcional: só o impacto que o texto comprova pontua; gatilhos e redutores viram ajuste (impacto.py)
  encaminhamento {"status_inicial": "em_apuracao", "revisao_inicial": "Pendente",
                  "prioridades_fila": ["A", "B"], "ia": "nunca|clique_humano"}
  recuperacao   {"conferir": [cond], "minimo_registros": 1}                 opcional: o que prova que o ato é o procurado e
                                                                            quantos registros a busca traz no mínimo (recuperacao.py)

Condição (cond), uma destas formas sobre `campos` (basta um campo atender) ou `campo`:
  {"campos": [...], "termos": [...], "modo": "qualquer|todos", "palavra_inteira": false}   texto, sem acento nem caixa
  {"campo": "x", "igual": [...]}      {"campo": "x", "minimo": 10}      {"campo": "x", "maximo": 10}
  {"campo": "x", "preenchido": true}
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional

import impacto

STATUS_INICIAIS = ("novo", "em_apuracao", "rascunho")   # coleta nunca publica nem libera
IA_ACEITA = ("nunca", "clique_humano")                  # chamada paga automática não existe
CAMPOS_EVENTO = ("titulo_fato", "resumo_factual", "empresa", "cnpj", "municipio", "atividade", "decisao", "modalidade",
                 "classe", "processo", "data_evento", "data_publicacao", "situacao_processual", "instrumento",
                 "empreendimento", "estrutura", "palavras_chave")
CAMPO_QUANTIDADE = "quantidade"                          # criado pelo agrupamento
CAMPOS_DATA = ("data_evento", "data_publicacao")
_RE_MOLDE = re.compile(r"\{(\w+)\}")


# -- conversões --------------------------------------------------------------------------------------------
def normalizar(v: Any) -> str:
    s = unicodedata.normalize("NFKD", str(v if v is not None else ""))
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c)).casefold()).strip()


def numero(v: Any) -> Optional[float]:
    """1234.5, '1234.5' e '1.234,50' viram número; o que não for número vira None (nunca zero)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[R$\s]", "", str(v))
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d+)?|-?\d+,\d+", s):
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def data(v: Any) -> Optional[date]:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 10**11:  # milissegundos desde 1970
        return datetime.fromtimestamp(v / 1000, timezone.utc).date()
    s = str(v or "").strip()
    for formato, tamanho in (("%Y-%m-%d", 10), ("%d/%m/%Y", 10), ("%Y%m%d", 8)):
        try:
            return datetime.strptime(s[:tamanho], formato).date()
        except ValueError:
            continue
    return None


# -- condições ---------------------------------------------------------------------------------------------
def atende(cond: Mapping[str, Any], campos: Mapping[str, Any]) -> bool:
    if "termos" in cond:
        texto = [normalizar(campos.get(c)) for c in cond["campos"]]
        def tem(termo: str) -> bool:
            t = normalizar(termo)
            if cond.get("palavra_inteira"):
                return any(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", x) for x in texto)
            return any(t in x for x in texto)
        achados = [tem(t) for t in cond["termos"]]
        return all(achados) if cond.get("modo") == "todos" else any(achados)
    v = campos.get(cond["campo"])
    if "igual" in cond:
        return normalizar(v) in {normalizar(x) for x in cond["igual"]}
    if "preenchido" in cond:
        return (normalizar(v) != "") is cond["preenchido"]
    n = numero(v)
    if n is None:
        return False
    return (n >= cond["minimo"]) if "minimo" in cond else (n <= cond["maximo"])


def _descrever(cond: Mapping[str, Any]) -> str:
    if cond.get("nome"):
        return cond["nome"]
    alvo = "/".join(cond["campos"]) if "campos" in cond else cond["campo"]
    for k in ("termos", "igual", "minimo", "maximo", "preenchido"):
        if k in cond:
            return f"{alvo} {k} {json.dumps(cond[k], ensure_ascii=False)}"[:160]
    return alvo


# -- validação ---------------------------------------------------------------------------------------------
_FORMAS = ("termos", "igual", "minimo", "maximo", "preenchido")


def _erros_cond(onde: str, cond: Any, campos: set) -> List[str]:
    if not isinstance(cond, dict):
        return [f"{onde}: precisa ser um objeto"]
    formas = [f for f in _FORMAS if f in cond]
    if len(formas) != 1:
        return [f"{onde}: use exatamente uma destas formas: {list(_FORMAS)}"]
    f, erros = formas[0], []
    desconhecidas = set(cond) - {"nome", f} - ({"campos", "modo", "palavra_inteira"} if f == "termos" else {"campo"})
    if desconhecidas:
        erros.append(f"{onde}: chaves desconhecidas {sorted(desconhecidas)}")
    usados = cond.get("campos") if f == "termos" else [cond.get("campo")]
    if not isinstance(usados, list) or not usados:
        return erros + [f"{onde}: campos precisa ser uma lista"]
    erros += [f"{onde}: campo {c!r} não é lido na captura" for c in usados if c not in campos]
    if f in ("termos", "igual"):
        itens = cond[f]
        if not isinstance(itens, list) or not itens or any(not isinstance(t, (str, int, float)) or not str(t).strip() for t in itens):
            erros.append(f"{onde}.{f}: lista sem item vazio")
        if f == "termos" and cond.get("modo", "qualquer") not in ("qualquer", "todos"):
            erros.append(f"{onde}.modo: 'qualquer' ou 'todos'")
    elif f in ("minimo", "maximo") and (isinstance(cond[f], bool) or not isinstance(cond[f], (int, float))):
        erros.append(f"{onde}.{f}: precisa ser número")
    elif f == "preenchido" and not isinstance(cond[f], bool):
        erros.append(f"{onde}.preenchido: true ou false")
    return erros


def campos_lidos(config: dict) -> set:
    if config.get("adaptador") == "almg-diario":
        return {"chave_ato", "proposicao", "rotulo", "tipo_proposicao", "numero", "ano", "tipo_ato", "data", "pagina",
                "trecho", "vinculo", "arquivo", "errata", "url_pdf"}
    if config.get("adaptador") == "diario-executivo-mg":
        return {"chave_norma", "tipo", "numero", "ano", "titulo", "ementa", "orgao", "data_ato", "data_publicacao", "edicao", "extra", "pagina",
                "contexto", "causas", "consequencias", "contexto_termos", "causas_termos", "consequencias_termos"}
    captura = config.get("captura")
    campos = captura.get("campos") if isinstance(captura, dict) else None
    detalhe = (captura.get("expandir") or {}) if isinstance(captura, dict) else {}
    extra = detalhe.get("campos") if isinstance(detalhe, dict) else None
    return (set(campos) if isinstance(campos, dict) else set()) | (set(extra) if isinstance(extra, dict) else set())


def erros_regra_generica(config: dict) -> List[str]:
    erros: List[str] = []
    campos = campos_lidos(config)

    def secao(nome: str, aceitas: set, obrigatoria: bool = True) -> dict:
        s = config.get(nome)
        if s is None and not obrigatoria:
            return {}
        if not isinstance(s, dict):
            erros.append(f"{nome}: ausente ou não é um objeto")
            return {}
        if set(s) - aceitas:
            erros.append(f"{nome}: chaves desconhecidas {sorted(set(s) - aceitas)}")
        return s

    def conhecidos(onde: str, lista: Any) -> None:
        if not isinstance(lista, list) or not lista:
            erros.append(f"{onde}: lista com pelo menos um campo")
            return
        erros.extend(f"{onde}: campo {c!r} não é lido na captura" for c in lista if c not in campos)

    ident = secao("identidade", {"prefixo", "campos"})
    if ident:
        if not isinstance(ident.get("prefixo"), str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}-", ident["prefixo"]):
            erros.append("identidade.prefixo: minúsculas, números e hífen, terminando em hífen")
        conhecidos("identidade.campos", ident.get("campos"))
    agr = secao("agrupar", {"somar", "juntar"}, obrigatoria=False)
    listas = {k: agr[k] for k in ("somar", "juntar") if k in agr}
    for nome, lista in listas.items():
        conhecidos(f"agrupar.{nome}", lista)
    usados = [c for lista in listas.values() if isinstance(lista, list) for c in lista]
    da_identidade = ident.get("campos") if isinstance(ident.get("campos"), list) else []
    if len(usados) != len({str(c) for c in usados}) or any(c in da_identidade for c in usados):
        erros.append("agrupar: cada campo em uma lista só, e nenhum da identidade")
    if "agrupar" in config and CAMPO_QUANTIDADE in campos:
        erros.append(f"agrupar: {CAMPO_QUANTIDADE!r} é criado pelo agrupamento; dê outro nome ao campo da captura")
    fil = secao("filtros", {"incluir", "excluir", "janela"})
    for lado in ("incluir", "excluir"):
        conds = fil.get(lado, [])
        if not isinstance(conds, list):
            erros.append(f"filtros.{lado}: precisa ser uma lista")
            continue
        for i, cond in enumerate(conds):
            erros += _erros_cond(f"filtros.{lado}[{i}]", cond, campos)
    jan = fil.get("janela")
    if jan is not None:
        if not isinstance(jan, dict) or jan.get("campo") not in campos:
            erros.append("filtros.janela.campo: precisa ser um campo lido na captura")
        elif (isinstance(jan.get("dias_atras"), bool) or not isinstance(jan.get("dias_atras"), int) or jan["dias_atras"] < 0
              or jan.get("sem_data", "pendencia") not in ("pendencia", "descartar", "aceitar")
              or not isinstance(jan.get("incluir_futuro", True), bool)
              or set(jan) - {"campo", "dias_atras", "incluir_futuro", "sem_data"}):
            erros.append("filtros.janela: dias_atras inteiro, incluir_futuro true/false, sem_data pendencia|descartar|aceitar")
    if isinstance(config.get("agrupar"), dict):    # existe só depois dos filtros
        campos = campos | {CAMPO_QUANTIDADE}
    nov = secao("novidade", {"vigiar"})
    if nov:
        conhecidos("novidade.vigiar", nov.get("vigiar"))
    ev = secao("evento", {"tipo_evento", "titulo", "mapa", "fixos", "url"})
    if ev:
        if not isinstance(ev.get("tipo_evento"), str) or not re.fullmatch(r"[a-z0-9_]{3,60}", ev["tipo_evento"]):
            erros.append("evento.tipo_evento: minúsculas, números e sublinhado")
        if not isinstance(ev.get("titulo"), str) or not ev["titulo"].strip():
            erros.append("evento.titulo: ausente")
        if ev.get("url") is not None and not re.match(r"https?://", str(ev["url"])):
            erros.append("evento.url: endereço começando com https://")
        for nome in ("titulo", "url"):
            erros += [f"evento.{nome}: campo {c!r} não é lido na captura" for c in _RE_MOLDE.findall(str(ev.get(nome) or "")) if c not in campos]
        for nome in ("mapa", "fixos"):
            bloco = {} if ev.get(nome) is None else ev[nome]
            if not isinstance(bloco, dict):
                erros.append(f"evento.{nome}: precisa ser um objeto")
                continue
            erros += [f"evento.{nome}.{k}: não é campo de evento" for k in bloco if k not in CAMPOS_EVENTO]
        if isinstance(ev.get("mapa"), dict):
            erros += [f"evento.mapa.{k}: campo {c!r} não é lido na captura" for k, c in ev["mapa"].items() if c not in campos]
    rec = secao("recuperacao", {"conferir", "minimo_registros"}) if "recuperacao" in config else {}
    if not isinstance(rec.get("conferir", []), list):
        erros.append("recuperacao.conferir: precisa ser uma lista")
    else:
        for i, cond in enumerate(rec.get("conferir", [])):
            erros += _erros_cond(f"recuperacao.conferir[{i}]", cond, campos)
    minimo = rec.get("minimo_registros", 1)
    if isinstance(minimo, bool) or not isinstance(minimo, int) or minimo < 1:
        erros.append("recuperacao.minimo_registros: inteiro a partir de 1")
    pon = secao("pontuacao", {"base", "gatilhos", "redutores", "tetos", "pisos", "impacto"})
    if pon:
        if "impacto" in pon:
            erros += impacto.erros(pon["impacto"], pon, campos)
        b = pon.get("base", 0)
        if isinstance(b, bool) or not isinstance(b, (int, float)) or not 0 <= b <= 100:
            erros.append("pontuacao.base: entre 0 e 100")
        for bloco, valor, sinal in (("gatilhos", "pontos", 1), ("redutores", "pontos", -1), ("tetos", "maximo", 0), ("pisos", "minimo", 0)):
            if not isinstance(pon.get(bloco, []), list):
                erros.append(f"pontuacao.{bloco}: precisa ser uma lista")
                continue
            for i, g in enumerate(pon.get(bloco, [])):
                onde = f"pontuacao.{bloco}[{i}]"
                if not isinstance(g, dict) or set(g) != {"nome", "quando", valor}:
                    erros.append(f"{onde}: precisa de nome, quando e {valor}")
                    continue
                n = g[valor]
                if isinstance(n, bool) or not isinstance(n, (int, float)) or (sinal and n * sinal <= 0) or not -100 <= n <= 100:
                    erros.append(f"{onde}.{valor}: {'positivo' if sinal == 1 else 'negativo' if sinal else 'entre 0 e 100'} (está {n!r})")
                erros += _erros_cond(f"{onde}.quando", g["quando"], campos)
    enc = secao("encaminhamento", {"status_inicial", "revisao_inicial", "prioridades_fila", "ia"})
    if enc:
        if enc.get("status_inicial") not in STATUS_INICIAIS:
            erros.append(f"encaminhamento.status_inicial: {enc.get('status_inicial')!r} (aceitos: {list(STATUS_INICIAIS)})")
        if enc.get("revisao_inicial") != "Pendente":
            erros.append("encaminhamento.revisao_inicial: a coleta sempre entra como 'Pendente'")
        if enc.get("ia") not in IA_ACEITA:
            erros.append(f"encaminhamento.ia: {enc.get('ia')!r} (aceitos: {list(IA_ACEITA)}; IA automática não é permitida)")
        p = enc.get("prioridades_fila")
        if not isinstance(p, list) or set(p) - {"A", "B", "C", "D"}:
            erros.append("encaminhamento.prioridades_fila: lista com A, B, C, D")
    return erros


# -- avaliação ---------------------------------------------------------------------------------------------
@dataclass
class Avaliacao:
    situacao: str                        # selecionado | descartado | pendencia (duplicata e agrupado: execucao_generica)
    motivo: str
    id_evento: Optional[str] = None
    campos_evento: Dict[str, Any] = field(default_factory=dict)
    pontos: Optional[float] = None
    prioridade: Optional[str] = None
    componentes: Dict[str, Any] = field(default_factory=dict)
    hash_novidade: Optional[str] = None
    vigiados: Dict[str, Any] = field(default_factory=dict)


def id_evento(config: dict, campos: Mapping[str, Any]) -> Optional[str]:
    """Identidade do registro. Campo de identidade vazio = sem identidade (vira pendência, não evento)."""
    partes = []
    for c in config["identidade"]["campos"]:
        v = campos.get(c)
        if v is None or not str(v).strip():
            return None
        partes.append(re.sub(r"[^a-z0-9]+", "-", normalizar(v)).strip("-"))
    chave = "-".join(partes)
    if len(chave) > 80:
        chave = hashlib.sha256(chave.encode("utf-8")).hexdigest()[:24]
    return config["identidade"]["prefixo"] + chave


def _preencher(molde: str, campos: Mapping[str, Any]) -> str:
    texto = _RE_MOLDE.sub(lambda m: str(campos.get(m.group(1)) if campos.get(m.group(1)) is not None else "não informado"), molde)
    return re.sub(r"\s+", " ", texto).strip()


def _prioridade(pontos: float, bandas: Mapping[str, float]) -> str:
    return next((letra for letra in ("A", "B", "C") if pontos >= bandas[letra]), "D")


def pontuar(config: dict, campos: Mapping[str, Any]) -> tuple:
    """(pontos 0-100, memória do cálculo)."""
    p = config["pontuacao"]
    pontos = float(p.get("base", 0))
    gat = {g["nome"]: g["pontos"] for g in p.get("gatilhos", []) if atende(g["quando"], campos)}
    red = {g["nome"]: g["pontos"] for g in p.get("redutores", []) if atende(g["quando"], campos)}
    pontos += sum(gat.values()) + sum(red.values())
    imp = impacto.avaliar(p["impacto"], campos) if p.get("impacto") else None
    if imp:  # o ato, o porte e o valor sozinhos valem zero: só ajustam a nota do impacto que o texto comprova
        pontos = imp["pontos"] + min(float(p["impacto"]["ajuste_maximo"]), pontos) if imp["resultado"] == impacto.COMPROVADO else 0.0
    tetos = {g["nome"]: g["maximo"] for g in p.get("tetos", []) if atende(g["quando"], campos)}
    pisos = {g["nome"]: g["minimo"] for g in p.get("pisos", []) if atende(g["quando"], campos)}
    if tetos:
        pontos = min(pontos, min(tetos.values()))
    if pisos:  # o piso prevalece sobre o teto, como no M9A
        pontos = max(pontos, max(pisos.values()))
    return max(0.0, min(100.0, pontos)), {"base": p.get("base", 0), "gatilhos": gat, "redutores": red, "tetos": tetos, "pisos": pisos, **({"impacto": imp} if imp else {})}


def vigiar(config: dict, campos: Mapping[str, Any]) -> tuple:
    """(campos vigiados, impressão): a impressão muda quando algum deles muda."""
    v = {c: campos.get(c) for c in config["novidade"]["vigiar"]}
    return v, hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _reais(milesimos: int) -> str:
    """Soma em décimos de milésimo vira "1.234,56". Conta inteira, igual à da tela."""
    c = (milesimos + 50) // 100
    return f"{'-' if c < 0 else ''}{abs(c) // 100:,}".replace(",", ".") + f",{abs(c) % 100:02d}"


def combinar(config: dict, registros: List[Mapping[str, Any]]) -> tuple:
    """(campos do conjunto, campo de soma ilegível ou None). Sem registros, o conjunto é zero."""
    agr, saida = config["agrupar"], {}
    for c in sorted(campos_lidos(config)):
        valores = sorted({str(r[c]).strip() for r in registros if r.get(c) is not None and str(r[c]).strip()})
        if c in agr.get("somar", []):
            numeros = [numero(r.get(c)) for r in registros]
            if any(n is None or not math.isfinite(n) for n in numeros):
                return {}, c                       # total que ignora uma parcela seria número errado
            saida[c] = _reais(sum(math.floor(n * 10000 + 0.5) for n in numeros))
        elif c in agr.get("juntar", []):
            saida[c] = "; ".join(valores)
        else:
            saida[c] = valores[0] if len(valores) == 1 else None
    saida[CAMPO_QUANTIDADE] = len(registros)
    return saida, None


def avaliar(config: dict, campos: Mapping[str, Any], bandas: Mapping[str, float], hoje: date) -> Avaliacao:
    ide = id_evento(config, campos)
    if ide is None:
        return Avaliacao("pendencia", "sem_identidade:" + ",".join(config["identidade"]["campos"]))
    fil = config["filtros"]
    for cond in fil.get("excluir", []):
        if atende(cond, campos):
            return Avaliacao("descartado", "exclusao:" + _descrever(cond), ide)
    for cond in fil.get("incluir", []):
        if not atende(cond, campos):
            return Avaliacao("descartado", "fora_do_criterio:" + _descrever(cond), ide)
    jan = fil.get("janela")
    if jan:
        d = data(campos.get(jan["campo"]))
        if d is None:
            falta = jan.get("sem_data", "pendencia")
            if falta != "aceitar":
                return Avaliacao("pendencia" if falta == "pendencia" else "descartado", f"sem_data:{jan['campo']}", ide)
        elif d < hoje - timedelta(days=jan["dias_atras"]):
            return Avaliacao("descartado", f"fora_da_janela:{d.isoformat()}", ide)
        elif d > hoje and not jan.get("incluir_futuro", True):
            return Avaliacao("descartado", f"data_futura:{d.isoformat()}", ide)
    for cond in (config.get("recuperacao") or {}).get("conferir", []):   # é o ato procurado? sem isso não vira evento
        if not atende(cond, campos):
            return Avaliacao("pendencia", "conferencia:" + _descrever(cond), ide)
    return montar(config, ide, campos, bandas)


def montar(config: dict, ide: str, campos: Mapping[str, Any], bandas: Mapping[str, float]) -> Avaliacao:
    """Pontos, novidade e evento de quem já passou nos filtros."""
    pontos, memoria = pontuar(config, campos)
    prioridade = _prioridade(pontos, bandas)
    enc, ev = config["encaminhamento"], config["evento"]
    na_fila = prioridade in enc["prioridades_fila"]
    motivo = "selecionado_pela_regra"
    gravar = {"tipo_evento": ev["tipo_evento"], "titulo_fato": _preencher(ev["titulo"], campos),
              "status_editorial": enc["status_inicial"], "revisao_humana": enc["revisao_inicial"], **(ev.get("fixos") or {})}
    for destino, origem in (ev.get("mapa") or {}).items():
        v = campos.get(origem)
        if destino in CAMPOS_DATA:
            d = data(v)
            v = d.isoformat() if d else None
        elif destino == "cnpj" and len(re.sub(r"\D", "", str(v or ""))) != 14:
            v = None  # a mesma coluna da fonte traz CPF de pessoa física: não vai para o evento
        gravar[destino] = None if v is None or not str(v).strip() else str(v)
    if ev.get("url"):
        gravar["url_oficial"] = _preencher(ev["url"], campos)
    vigiados, impressao = vigiar(config, campos)
    memoria["elegibilidade_fila_editorial"] = {
        "selecionavel": na_fila, "prioridade": prioridade, "ia": enc["ia"],
        "motivo": ("prioridade_da_regra_na_fila" if na_fila else "comprovar_causa_e_consequencia"
                   if (memoria.get("impacto") or {}).get("resultado") == impacto.A_APURAR else "abaixo_das_prioridades_da_fila")}
    return Avaliacao("selecionado", motivo, ide, gravar, pontos, prioridade, memoria, impressao, vigiados)
