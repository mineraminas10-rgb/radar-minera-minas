"""Regras das carteiras: leitura do Supabase, validação e preparo para os coletores.

Caminho: empresas -> carteiras -> regras_evento -> sources (autorizadas em carteira_fontes). Nenhuma empresa,
carteira ou fonte aparece neste código.

Contrato da regra (regras_evento.config_json, schema radar-regra/1):
    chave            identidade estável da regra na carteira; editar cria nova `versao` com a mesma chave
    adaptador        componente técnico (adaptadores.json)
    execucao         dias_semana, timeout_minutos, ordem, parametros (os do módulo) e a agenda (agenda.py)
    sessao           opcional, em regra genérica: acompanha sessões até o resultado (sessoes.py)
    temas            opcional: chaves de carteira_temas que a regra monitora (cobertura e prioridade; não filtra nada)
    enriquecimento   opcional: perguntas que o dossiê do evento responde (enriquecimento.py)
  regra de módulo (M6, M7, M8, M9A):
    modulos          a configuração editorial inteira do módulo, no formato da carta (cartas/base)
    herda            "carta-base" para completar com a carta-base o que faltar; ausente = tem de vir tudo
    usa_filtro       chave da regra "filtro-editorial" que o módulo aplica (portas P1 a P12)
  regra genérica (listas em JSON, CKAN, CSV, Diário da ALMG):
    captura, identidade, filtros, novidade, evento, pontuacao, encaminhamento    ver motor_regras.py
    recuperacao      opcional: o que conferir em cada registro e o mínimo de registros da busca (recuperacao.py)
    agrupar          opcional: um evento por identidade, com total e quantidade (motor_regras.py)
  regra de filtro:
    filtro           conteúdo do filtro compartilhado

Precedência: regra > carta-base (só com herda) . A carteira manda nas bandas A/B/C, nos pesos e nos critérios
(carteira_config.py); a fonte manda no endereço e em estar ou não ativa. Valor escrito em código não vale nesta
origem: falta de configuração bloqueia a regra e aparece em `invalidas`, nunca vira padrão silencioso.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import agenda
import enriquecimento
import sessoes
from adaptadores import CATALOGO, erros_captura
from motor_regras import campos_lidos, erros_regra_generica
from registro_modulos import DIAS_SEMANA, MODULOS, erros_execucao

SCHEMA = "radar-regra/1"
SCHEMA_CARTA = "radar-carta/1"
SCHEMA_MANIFESTO = "radar-manifesto-regras/1"
AQUI = os.path.dirname(os.path.abspath(__file__))
DIR_CARTA_BASE = os.path.join(os.path.dirname(os.path.dirname(AQUI)), "cartas", "base")
STATUS_HOMOLOGACAO = ("rascunho", "em_homologacao", "homologada", "suspensa", "obsoleta")
_RE_CHAVE = re.compile(r"^[a-z0-9][a-z0-9-]{2,79}$")
_COMUNS = {"schema", "chave", "adaptador", "descricao", "execucao", "temas", "enriquecimento"}
_POR_TIPO = {
    "modulo": {"modulos", "herda", "usa_filtro"},
    "generico": {"captura", "identidade", "filtros", "novidade", "evento", "pontuacao", "encaminhamento", "agrupar", "sessao", "recuperacao"},
    "filtro": {"filtro"},
}


class ErroRegra(RuntimeError):
    """Configuração impossível de executar com segurança."""


@dataclass
class Regra:
    id: str
    versao: int
    nome: str
    tipo_evento: str
    config: dict
    empresa: dict
    carteira: dict
    fonte: dict
    ativo: bool = False
    status_homologacao: Optional[str] = None

    @property
    def chave(self) -> str:
        return self.config.get("chave") or ""

    @property
    def adaptador(self) -> str:
        return self.config.get("adaptador") or ""

    @property
    def tipo(self) -> str:
        return CATALOGO[self.adaptador]["tipo"]

    @property
    def rotulo(self) -> str:
        return f"{self.empresa.get('slug')}/{self.carteira.get('nome')}/{self.chave or self.nome} v{self.versao}"

    def ordem(self) -> tuple:
        return (self.config.get("execucao", {}).get("ordem", 100), str(self.carteira.get("nome")), self.chave)


@dataclass
class Conjunto:
    """Resultado da leitura: o que pode rodar e, separado, o que não pode e por quê."""
    regras: List[Regra] = field(default_factory=list)
    invalidas: List[dict] = field(default_factory=list)   # configuração com erro: precisa de correção
    ignoradas: List[dict] = field(default_factory=list)   # desligada de propósito (inativa, não homologada...)
    avisos: List[str] = field(default_factory=list)
    empresas_sem_regra: List[str] = field(default_factory=list)


def canonico(dado: Any) -> str:
    return json.dumps(dado, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def impressao(dado: Any) -> str:
    return hashlib.sha256(canonico(dado).encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------------------------------------
# Validação
# ----------------------------------------------------------------------------------------------------------
def _erros_execucao_generica(ex: dict) -> List[str]:
    erros = []
    dias = ex.get("dias_semana")
    if not isinstance(dias, list) or not dias or any(d not in DIAS_SEMANA for d in dias) or len(set(dias)) != len(dias):
        erros.append(f"execucao.dias_semana: lista sem repetição de {list(DIAS_SEMANA)} (está {dias!r})")
    t = ex.get("timeout_minutos")
    if isinstance(t, bool) or not isinstance(t, int) or not 5 <= t <= 360:
        erros.append(f"execucao.timeout_minutos: inteiro entre 5 e 360 (está {t!r})")
    if ex.get("parametros"):
        erros.append("execucao.parametros: só existe em regra de módulo; use captura")
    return erros


def carta_base(tema: str) -> dict:
    with open(os.path.join(DIR_CARTA_BASE, f"{tema}.json"), encoding="utf-8") as f:
        return json.load(f)


def _secoes(d: dict, prefixo: str = "") -> Dict[str, Any]:
    """Caminhos de seções e valores, para comparar o formato de duas configurações."""
    saida = {}
    for k, v in d.items():
        cam = f"{prefixo}{k}"
        saida[cam] = v
        if isinstance(v, dict):
            saida.update(_secoes(v, cam + "."))
    return saida


# Dicionários cujo conjunto de chaves é livre (não são seções com nome fixo).
_LIVRES = {"tipo_marco_por_ato", "portas_texto", "portas_estruturadas"}


def _livre(caminho: str) -> bool:
    return bool(_LIVRES & set(caminho.split(".")[:-1]))


def _traz_regua(bloco: Any) -> bool:
    """O módulo traz a régua de criticidade inteira dentro da regra (criticidade.parametros)?"""
    criticidade = bloco.get("criticidade") if isinstance(bloco, dict) else None
    return isinstance(criticidade, dict) and "parametros" in criticidade


def _tirar_opcionais(secao: str, corpo: dict) -> List[str]:
    """Blocos que só algumas carteiras usam: saem da comparação com a carta-base e passam pela conferência própria."""
    import cessao_pequena
    import empresas
    import impacto_comunicado
    import lista_apuracao
    erros = []
    nomes = [(f"modulos.{m}.identidade_empresas", lambda cfg, onde=f"modulos.{m}.identidade_empresas": empresas.erros(cfg, onde)) for m in ("M8", "M9A")]
    for caminho, conferir in ((impacto_comunicado.CAMINHO, impacto_comunicado.erros), (lista_apuracao.CAMINHO, lista_apuracao.erros),
                             (cessao_pequena.CAMINHO, cessao_pequena.erros), *nomes):
        partes, alvo = caminho.split("."), {secao: corpo}
        for parte in partes[:-1]:
            alvo = alvo.get(parte) if isinstance(alvo, dict) else None
        if isinstance(alvo, dict) and partes[-1] in alvo:
            erros += conferir(alvo.pop(partes[-1]))
    return erros


def _formato_da_carta(tema: str, secao: str, corpo: dict, herda: bool) -> List[str]:
    """A configuração do módulo tem as mesmas seções da carta-base: nada faltando e nada desconhecido."""
    base, dada = carta_base(tema)[secao], copy.deepcopy(corpo)
    # Régua inteira dentro da regra: substitui a referência a arquivo da carta-base (conferida por regua.py).
    for bloco in base:
        if _traz_regua(dada.get(bloco)):
            base[bloco]["criticidade"] = dada[bloco]["criticidade"] = {}
    opcionais = _tirar_opcionais(secao, dada)
    base, dada = _secoes(base), _secoes(dada)
    erros = opcionais + [f"{secao}.{c}: chave desconhecida para {tema}" for c in dada if c not in base and not _livre(c)]
    if not herda:
        faltam = [c for c in base if c not in dada and not _livre(c)]
        # mostra só a seção mais alta que falta
        erros += [f"{secao}.{c}: ausente (inclua ou use herda: carta-base)" for c in faltam
                  if not any(c.startswith(f + ".") for f in faltam)]
    for c, v in dada.items():
        if c in base and base[c] is not None and any(isinstance(v, t) != isinstance(base[c], t) for t in (dict, list)):
            erros.append(f"{secao}.{c}: formato diferente do esperado")
    return erros


def erros_config(config: Any) -> List[str]:
    """Erros da regra em si (sem olhar banco). Lista vazia = pode ser homologada e executada."""
    try:
        return _erros_config(config)
    except (TypeError, KeyError, ValueError, AttributeError) as e:  # regra malformada não derruba a rodada das outras
        return [f"configuração com formato inesperado ({type(e).__name__}: {e})"[:300]]


def _erros_config(config: Any) -> List[str]:
    if not isinstance(config, dict):
        return ["config_json precisa ser um objeto"]
    erros = []
    if config.get("schema") != SCHEMA:
        erros.append(f"schema {config.get('schema')!r} (esperado {SCHEMA!r})")
    if not isinstance(config.get("chave"), str) or not _RE_CHAVE.match(config["chave"]):
        erros.append("chave: 3 a 80 caracteres, minúsculas, números e hífen")
    adaptador = config.get("adaptador")
    if adaptador not in CATALOGO:
        return erros + [f"adaptador {adaptador!r} não existe (há {sorted(CATALOGO)})"]
    item = CATALOGO[adaptador]
    tipo = item["tipo"]
    extras = set(config) - _COMUNS - _POR_TIPO[tipo]
    if extras:
        erros.append(f"seções que não valem para {adaptador}: {sorted(extras)}")
    ex = config.get("execucao")
    if tipo != "filtro" and not isinstance(ex, dict):
        erros.append("execucao: ausente")
        ex = {}
    if isinstance(ex, dict) and tipo != "filtro":
        erros += agenda.erros(ex)
    temas = config.get("temas", [])
    if not isinstance(temas, list) or any(not isinstance(t, str) or not _RE_CHAVE.match(t) for t in temas) or len(set(temas)) != len(temas):
        erros.append("temas: lista de chaves de tema da carteira, sem repetição")
    if "enriquecimento" in config:
        erros += enriquecimento.erros(config["enriquecimento"])
    ordem = (ex or {}).get("ordem", 100)
    if isinstance(ordem, bool) or not isinstance(ordem, int) or ordem < 0:
        erros.append(f"execucao.ordem: inteiro a partir de 0 (está {ordem!r})")
    if tipo == "modulo":
        modulos = config.get("modulos")
        if not isinstance(modulos, dict) or set(modulos) != {adaptador}:
            return erros + [f"modulos: precisa ter exatamente o bloco {adaptador}"]
        herda = config.get("herda")
        if herda not in (None, "carta-base"):
            erros.append(f"herda: {herda!r} (aceito: 'carta-base')")
        erros += _formato_da_carta(item["tema"], "modulos", modulos, herda == "carta-base")
        if _traz_regua(modulos[adaptador]):
            import regua
            criticidade = modulos[adaptador]["criticidade"]
            par = criticidade["parametros"]
            erros += regua.erros(par)
            if isinstance(par, dict) and any(criticidade.get(k) != par.get(k) for k in ("versao_regra", "versao_parametros")):
                erros.append(f"modulos.{adaptador}.criticidade: versão diferente da que está em parametros")
        if not erros:
            from validar_cartas import _conteudo
            bloco = {k: v for k, v in completar(config)["modulos"][adaptador].items()
                     if k != "criticidade" or "parametros" not in v}     # a régua tem conferência própria (regua.py)
            _conteudo(f"modulos.{adaptador}", bloco, erros)
        erros += [e.replace(f"{item['tema']}.", "", 1) for e in erros_execucao(item["tema"], _como_carta(config, item, "x"))]
        if item.get("filtro") and not config.get("usa_filtro"):
            erros.append(f"usa_filtro: {adaptador} aplica o filtro de descoberta; diga a chave da regra de filtro")
    elif tipo == "generico":
        erros += _erros_execucao_generica(ex)
        if "sessao" in config:
            erros += sessoes.erros(config["sessao"], campos_lidos(config))
        erros += erros_captura(adaptador, config.get("captura") or {})
        erros += erros_regra_generica(config)
    else:
        filtro = config.get("filtro")
        if not isinstance(filtro, dict):
            erros.append("filtro: ausente")
        else:
            from validar_cartas import _conteudo
            erros += _formato_da_carta(item["tema"], "filtro", filtro, False)
            _conteudo("filtro", filtro, erros)
    return erros


def erros_da_regra(regra: Regra, finalidade: Optional[str]) -> List[str]:
    """Erros da regra dentro da carteira: fonte autorizada, ativa, compatível, mesma empresa."""
    erros = erros_config(regra.config)
    emp = regra.empresa.get("id")
    if regra.carteira.get("empresa_id") != emp:
        erros.append("a carteira é de outra empresa")
    if regra.fonte.get("empresa_id") != emp:
        erros.append("a fonte é de outra empresa")
    if finalidade is None:
        erros.append(f"a fonte {regra.fonte.get('nome')!r} não está autorizada na carteira {regra.carteira.get('nome')!r}")
    elif str(finalidade).lower() not in ("coleta", "ambos"):
        erros.append("a fonte está na carteira só para validação; não pode iniciar coleta")
    if regra.adaptador in CATALOGO:
        esperada = CATALOGO[regra.adaptador].get("url_fonte")
        if esperada and (regra.fonte.get("url_base") or "") != esperada:
            erros.append(f"adaptador {regra.adaptador} lê {esperada}; a fonte da regra é {regra.fonte.get('url_base')!r}")
    return erros


# ----------------------------------------------------------------------------------------------------------
# Leitura do banco
# ----------------------------------------------------------------------------------------------------------
PAGINA = 1000


def _todas(sb, tabela: str, **iguais) -> List[dict]:
    """Lê a tabela inteira em páginas (o PostgREST corta em 1000 linhas sem avisar)."""
    saida: List[dict] = []
    ordem = {"carteira_fontes": "source_id"}.get(tabela, "id")
    while True:
        q = sb.table(tabela).select("*")
        for c, v in iguais.items():
            q = q.eq(c, v)
        lote = q.order(ordem).range(len(saida), len(saida) + PAGINA - 1).execute().data or []
        saida += lote
        if len(lote) < PAGINA:
            return saida


def carregar(sb, empresas: Optional[Iterable[str]] = None, incluir_status: Iterable[str] = ()) -> Conjunto:
    """Regras que podem rodar, descobertas no banco.

    `empresas`: ids ou slugs (None = todas as ativas). `incluir_status`: também traz regras desligadas nesses
    status de homologação, para simulação; quem chama não pode gravar com elas."""
    c = Conjunto()
    incluir = set(incluir_status)
    pedidas = {str(e).lower() for e in empresas} if empresas is not None else None
    lidas = [e for e in _todas(sb, "empresas") if e.get("ativa") is True]
    if pedidas is not None:
        achadas = {str(e[k]).lower() for e in lidas for k in ("id", "slug")}
        for p in sorted(pedidas - achadas):
            c.invalidas.append({"regra": None, "empresa": p, "erros": ["empresa inexistente ou inativa"]})
        lidas = [e for e in lidas if {str(e["id"]).lower(), str(e["slug"]).lower()} & pedidas]
    todas_regras = _todas(sb, "regras_evento")
    for emp in lidas:
        carteiras = {x["id"]: x for x in _todas(sb, "carteiras", empresa_id=emp["id"])}
        fontes = {x["id"]: x for x in _todas(sb, "sources", empresa_id=emp["id"])}
        autorizadas = {(v["carteira_id"], v["source_id"]): v.get("finalidade")
                       for v in _todas(sb, "carteira_fontes", empresa_id=emp["id"])}
        candidatas: List[Regra] = []
        for l in todas_regras:
            if l.get("carteira_id") not in carteiras:
                continue
            cart = carteiras[l["carteira_id"]]
            status = l.get("status_homologacao")
            cfg = l.get("config_json")
            regra = Regra(id=l["id"], versao=l["versao"], nome=l["nome"], tipo_evento=l["tipo_evento"],
                          config=cfg if isinstance(cfg, dict) else {}, empresa=emp, carteira=cart,
                          fonte=fontes.get(l["fonte_id"]) or {}, ativo=l.get("ativo") is True, status_homologacao=status)
            motivo = None
            if cart.get("ativa") is not True:
                motivo = "carteira inativa"
            elif status not in incluir:
                if not regra.ativo:
                    motivo = "regra desabilitada"
                elif status is not None and status != "homologada":
                    motivo = f"regra não homologada ({status})"
            if motivo is None and regra.fonte and regra.fonte.get("ativa") is not True and status not in incluir:
                motivo = "fonte inativa"
            if motivo:
                c.ignoradas.append({"regra": regra.id, "rotulo": regra.rotulo, "motivo": motivo})
                continue
            erros = erros_da_regra(regra, autorizadas.get((regra.carteira["id"], l["fonte_id"])))
            if regra.tipo_evento != tipo_evento_da_config(regra.config, regra.tipo_evento):
                erros.append(f"tipo_evento da linha ({regra.tipo_evento!r}) diferente do tipo da configuração")
            if erros:
                c.invalidas.append({"regra": regra.id, "rotulo": regra.rotulo, "erros": erros})
                continue
            candidatas.append(regra)
        candidatas = _uma_versao_por_chave(candidatas, c)
        candidatas = _filtros_resolvidos(candidatas, c)
        if not candidatas:
            c.empresas_sem_regra.append(emp["slug"])
        c.regras += candidatas
    c.regras.sort(key=lambda r: (str(r.empresa.get("slug")),) + r.ordem())
    _avisar_sobreposicoes(c)
    return c


def tipo_evento_da_config(config: dict, padrao: str) -> str:
    """Tipo de evento que a configuração grava, quando ela diz (genéricas e M7)."""
    if config.get("evento"):
        return config["evento"].get("tipo_evento") or padrao
    return ((config.get("modulos") or {}).get("M7") or {}).get("evento", {}).get("tipo_evento") or padrao


def _uma_versao_por_chave(regras: List[Regra], c: Conjunto) -> List[Regra]:
    grupos: Dict[tuple, List[Regra]] = {}
    for r in regras:
        grupos.setdefault((r.carteira["id"], r.chave), []).append(r)
    saida = []
    for g in grupos.values():
        ativas = [r for r in g if r.ativo] or g
        if len({r.versao for r in g}) != len(g) or (len(ativas) > 1 and all(r.ativo for r in ativas)):
            for r in g:
                c.invalidas.append({"regra": r.id, "rotulo": r.rotulo,
                                    "erros": ["mais de uma versão ativa da mesma regra na carteira"]})
            continue
        saida.append(max(g, key=lambda r: r.versao))  # simulação pode ter mais de uma versão: vale a mais nova
    return saida


def _filtros_resolvidos(regras: List[Regra], c: Conjunto) -> List[Regra]:
    filtros = {r.chave: r for r in regras if r.tipo == "filtro"}
    saida = []
    for r in regras:
        falta = r.config.get("usa_filtro")
        if falta and falta not in filtros:
            c.invalidas.append({"regra": r.id, "rotulo": r.rotulo,
                                "erros": [f"usa_filtro {falta!r}: não há regra de filtro habilitada com essa chave na empresa"]})
            continue
        saida.append(r)
    return saida


def _avisar_sobreposicoes(c: Conjunto) -> None:
    """Duas regras sobre a mesma fonte não são erro: a captura é única. Só fica registrado."""
    por_fonte: Dict[str, List[Regra]] = {}
    for r in c.regras:
        if r.tipo != "filtro":
            por_fonte.setdefault(r.fonte["id"], []).append(r)
    for g in por_fonte.values():
        if len(g) > 1:
            c.avisos.append(f"{len(g)} regras usam a fonte {g[0].fonte.get('nome')!r} (captura única): "
                            + ", ".join(r.rotulo for r in g))


# ----------------------------------------------------------------------------------------------------------
# Preparo para execução
# ----------------------------------------------------------------------------------------------------------
def _mesclar(base: Any, por_cima: Any) -> Any:
    if isinstance(base, dict) and isinstance(por_cima, dict):
        return {**base, **{k: _mesclar(base.get(k), v) for k, v in por_cima.items()}}
    return copy.deepcopy(por_cima)


def completar(config: dict) -> dict:
    """Configuração efetiva: com herda = carta-base, o que falta vem da carta-base; a regra sempre prevalece."""
    if config.get("herda") != "carta-base":
        return config
    tema = CATALOGO[config["adaptador"]]["tema"]
    return {**config, "modulos": _mesclar(carta_base(tema)["modulos"], config["modulos"])}


def _como_carta(config: dict, item: dict, versao: str) -> dict:
    ex = config.get("execucao") or {}
    return {"schema": SCHEMA_CARTA, "tipo": "carta-regra", "tema": item["tema"], "alimenta_modulos": [config["adaptador"]],
            "versao": versao, "status": "vigente",
            "execucao": {"modulo": config["adaptador"], "ativa": True, "dias_semana": ex.get("dias_semana"),
                         "timeout_minutos": ex.get("timeout_minutos"), "parametros": ex.get("parametros") or {}},
            "modulos": config.get("modulos")}


def materializar(regra: Regra, regras: List[Regra], destino: str) -> str:
    """Escreve as cartas que o módulo lê (RADAR_CARTAS_DIR) a partir da regra. Devolve o tema."""
    if regra.tipo != "modulo":
        raise ErroRegra(f"{regra.rotulo}: só regra de módulo vira carta")
    os.makedirs(destino, exist_ok=True)
    item = CATALOGO[regra.adaptador]
    cartas = [_como_carta(completar(regra.config), item, f"regra-{regra.chave}-v{regra.versao}")]
    if regra.config.get("usa_filtro"):
        f = next(r for r in regras if r.tipo == "filtro" and r.chave == regra.config["usa_filtro"]
                 and r.empresa["id"] == regra.empresa["id"])
        cartas.append({"schema": SCHEMA_CARTA, "tipo": "carta-regra", "tema": "descoberta",
                       "alimenta_modulos": [m for m, a in CATALOGO.items() if a.get("filtro")],
                       "versao": f"regra-{f.chave}-v{f.versao}", "status": "vigente", "filtro": f.config["filtro"]})
    for carta in cartas:
        with open(os.path.join(destino, f"{carta['tema']}.json"), "w", encoding="utf-8") as arq:
            json.dump(carta, arq, ensure_ascii=False, indent=2)
    return item["tema"]


@dataclass
class Grupo:
    """Uma captura e todas as regras que a usam."""
    captura: str
    regras: List[Regra]
    leitura: str = ""       # mesma leitura da fonte, ainda que a configuração do módulo seja outra

    @property
    def principal(self) -> Regra:
        return self.regras[0]


def agrupar(regras: List[Regra]) -> List[Grupo]:
    """Junta regras que leem exatamente a mesma coisa.

    Módulo: mesma fonte e mesma configuração editorial (o módulo grava uma vez; as outras carteiras recebem o
    evento por vínculo). Módulos com filtros diferentes ficam em grupos separados, mas com a mesma `leitura`: rodam na
    mesma máquina e o segundo aproveita o que o primeiro baixou (acesso.py, RADAR_CACHE_CAPTURA). Genérica: mesma leitura, ainda que filtros, notas e empresas sejam diferentes."""
    grupos: Dict[str, Grupo] = {}
    for r in regras:
        if r.tipo == "filtro":
            continue
        if r.tipo == "modulo":
            cfg = completar(r.config)
            chave = impressao([r.adaptador, r.fonte["id"], cfg["modulos"], cfg["execucao"].get("parametros") or {},
                               cfg.get("usa_filtro")])
            leitura = impressao([r.adaptador, r.fonte["id"]])
        else:
            chave = leitura = impressao([r.adaptador, r.config["captura"].get("url") or r.fonte["url_base"], r.config["captura"]])
        grupos.setdefault(chave, Grupo(chave, [], leitura)).regras.append(r)
    return list(grupos.values())


def do_dia(regras: List[Regra], sigla_dia: str) -> List[Regra]:
    return [r for r in regras if r.tipo == "filtro" or sigla_dia in r.config["execucao"]["dias_semana"]]


def manifesto(regras: List[Regra]) -> dict:
    """Retrato do conjunto de regras da rodada. O id depende só do conteúdo: mesmas regras, mesmo id."""
    itens = [{"regra_id": r.id, "versao": r.versao, "chave": r.chave, "adaptador": r.adaptador,
              "empresa_id": r.empresa["id"], "carteira_id": r.carteira["id"], "fonte_id": r.fonte["id"],
              "config_sha256": impressao(completar(r.config))} for r in regras]
    itens.sort(key=lambda i: (i["empresa_id"], i["carteira_id"], i["chave"]))
    return {"schema": SCHEMA_MANIFESTO, "id": "regras-" + impressao(itens)[:24],
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "regras": itens}
