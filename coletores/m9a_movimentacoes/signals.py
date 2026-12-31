"""
Módulo 9A — mapeamento de sinais (SignaisM9A) a partir dos campos
estruturados do SCM (não é heurística de texto livre como no M8 — os
microdados do SCM vêm em campos, não em narrativa). Os NOMES e VALORES
reais das colunas de `evento_tipo`/`substância` foram confirmados contra
uma amostra real do dicionário `Evento.txt` (2.926 linhas, 28/09/2026) —
ver `classificacao_scm.py`. O que ainda não foi confirmado é o mapeamento
completo de `ingestao_scm.py` linha a linha do arquivo bruto (worker
separado) — ver aviso lá.

ACHADO de 28/09/2026, corrigido aqui: a classificação abaixo passou a
operar sobre `TipoEventoSCM` (identidade oficial do evento — IDEvento +
nome do dicionário `Evento.txt`, ver classificacao_scm.py), nunca sobre o
texto narrativo livre (`OBEvento`/`DSPublicacaoDOU`) que varia por
redação. Antes desta correção, `extrair_signais_m9a()` comparava palavra-
chave direto contra qualquer texto que viesse em `linha['evento_tipo']` —
o que fazia o mesmo ato classificar diferente dependendo de qual campo do
SCM alimentasse essa chave. Ver docstring de classificacao_scm.py para o
achado completo (não é um problema isolado de um evento, é uma classe de
variação de preposição/artigo que qualquer tipo do dicionário pode ter).

Duas interpretações minhas que valem confirmar com a Rapha:
1. avanco_pesquisa (+3, "relatório aprovado, nova substância ou
   reavaliação aprovada") vs reserva_ou_substancia (+1, "nova substância
   ou reavaliação de reserva") se sobrepõem na letra da carta — tratei
   avanco_pesquisa como exigindo status 'aprovado' explícito, e
   reserva_ou_substancia como o sinal mais fraco (pedido/reavaliação
   ainda sem aprovação confirmada).
2. "empresa relevante" (+2) depende de uma lista de referência de
   empresas de grande porte — comecei só com as citadas na própria carta
   como exemplo (Vale, CSN, AngloGold, Kinross, Anglo American, Usiminas);
   provavelmente precisa de uma lista melhor (ex.: maiores produtoras por
   CFEM) que a Rapha já deve ter ou saber onde buscar.
"""
import re
from typing import Optional
from scoring import SignaisM9A
import classificacao_scm as clsf
# Valores editoriais: lidos da carta (cartas/base/*.json); o valor escrito abaixo é o padrão do código,
# usado só com RADAR_CARTAS_ORIGEM=codigo. Ver coletores/comum/cartas_config.py.
import os as _os_cartas
import sys as _sys_cartas
_COMUM_CARTAS = _os_cartas.path.join(_os_cartas.path.dirname(_os_cartas.path.abspath(__file__)), "..", "comum")
if _COMUM_CARTAS not in _sys_cartas.path:
    _sys_cartas.path.insert(0, _COMUM_CARTAS)
import cartas_config  # noqa: E402
import cessao_pequena as _conf_cessao_pequena  # noqa: E402
import empresas  # noqa: E402


EMPRESAS_RELEVANTES = {
    "vale", "csn", "anglogold", "anglogold ashanti", "kinross",
    "anglo american", "usiminas", "samarco", "nexa", "itaminas",
}
EMPRESAS_RELEVANTES = cartas_config.valor("direitos-minerarios", "modulos.M9A.watchlist.empresas_relevantes", EMPRESAS_RELEVANTES)
IDENTIDADE_EMPRESAS = empresas.do_modulo("direitos-minerarios", "M9A")   # None enquanto a carta não ligar

MINERAIS_ESTRATEGICOS = {
    "ferro", "ouro", "litio", "lítio", "manganes", "manganês", "niobio",
    "nióbio", "grafite", "terras raras", "cobalto", "niquel", "níquel",
    "fosfato", "titanio", "titânio",
}
MINERAIS_ESTRATEGICOS = cartas_config.valor("direitos-minerarios", "modulos.M9A.watchlist.minerais_estrategicos", MINERAIS_ESTRATEGICOS)

EVENTOS_MUDANCA_MATERIAL = {
    "decaimento", "caducidade", "cessao", "cessão", "transferencia",
    "transferência", "penhora", "indisponibilidade", "interdicao",
    "interdição", "renuncia", "renúncia", "concessao", "concessão",
}
EVENTOS_MUDANCA_MATERIAL = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.mudanca_material", EVENTOS_MUDANCA_MATERIAL)
EVENTOS_DECAIMENTO_CADUCIDADE_INTERDICAO_LAVRA = {
    "decaimento", "caducidade", "interdicao de concessao de lavra",
    "interdição de concessão de lavra",
}
EVENTOS_DECAIMENTO_CADUCIDADE_INTERDICAO_LAVRA = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.decaimento_caducidade_interdicao_lavra", EVENTOS_DECAIMENTO_CADUCIDADE_INTERDICAO_LAVRA)
EVENTOS_AUTORIZACAO_EXTRACAO = {"guia de utilizacao", "guia de utilização", "portaria de lavra"}
EVENTOS_AUTORIZACAO_EXTRACAO = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.autorizacao_extracao", EVENTOS_AUTORIZACAO_EXTRACAO)
EVENTOS_AVANCO_PESQUISA_APROVADO = {"relatorio aprovado", "relatório aprovado", "reavaliacao aprovada", "reavaliação aprovada"}
EVENTOS_AVANCO_PESQUISA_APROVADO = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.avanco_pesquisa_aprovado", EVENTOS_AVANCO_PESQUISA_APROVADO)
EVENTOS_ALVARA_COMUM = {"alvara de pesquisa", "alvará de pesquisa", "alvara comum de pesquisa"}
EVENTOS_ALVARA_COMUM = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.alvara_comum", EVENTOS_ALVARA_COMUM)
EVENTOS_RESERVA_SUBSTANCIA = {"nova substancia", "nova substância", "reavaliacao de reserva", "reavaliação de reserva"}
EVENTOS_RESERVA_SUBSTANCIA = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.reserva_substancia", EVENTOS_RESERVA_SUBSTANCIA)
EVENTOS_ROTINA = {"protocolo", "juntada", "pagamento de tah", "ral", "documento diverso"}
EVENTOS_ROTINA = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.rotina", EVENTOS_ROTINA)
EVENTOS_EXIGENCIA_GENERICA = {"exigencia", "exigência"}
EVENTOS_EXIGENCIA_GENERICA = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.exigencia_generica", EVENTOS_EXIGENCIA_GENERICA)
EVENTOS_RETIFICACAO = {"retificacao", "retificação"}
EVENTOS_RETIFICACAO = cartas_config.valor("direitos-minerarios", "modulos.M9A.familias_eventos.retificacao", EVENTOS_RETIFICACAO)


MIN_MUNICIPIOS = 2  # a partir de quantos municípios no mesmo processo o sinal varios_municipios acende
MIN_MUNICIPIOS = cartas_config.valor("direitos-minerarios", "modulos.M9A.sinais.min_municipios", MIN_MUNICIPIOS)

# Ato de titularidade (cessão, renúncia, caducidade...) sem nenhum termo de impacto público fica fora da fila ativa.
TERMOS_TITULARIDADE = [
    "decaimento", "caducidade", "cessao", "cessão", "transferencia", "transferência", "renuncia", "renúncia",
    "penhora", "indisponibilidade",
]
TERMOS_TITULARIDADE = cartas_config.valor("direitos-minerarios", "modulos.M9A.encaminhamento.termos_titularidade", TERMOS_TITULARIDADE)
TERMOS_IMPACTO_PUBLICO = [
    "contamin", "polui", "vazament", "rompiment", "extravasament", "rejeit", "dano ambiental",
    "degradacao ambiental", "degradação ambiental", "mortandade", "morte de peixes", "desmat",
    "supressao de vegetacao", "supressão de vegetação", "evacuac", "evacuação", "desabrig", "desaloj",
    "desapropri", "reassent", "deslocamento", "abastecimento de agua", "abastecimento de água", "agua potavel",
    "água potável", "vitima", "vítima", "morte", "ferid", "quilomb", "povos tradicionais",
    "comunidade indigena", "comunidade indígena", "patrimonio cultural", "patrimônio cultural",
    "sitio arqueologico", "sítio arqueológico", "unidade de conservacao", "unidade de conservação",
    "area de preservacao", "área de preservação", "terra indigena", "terra indígena", "area protegida",
]
TERMOS_IMPACTO_PUBLICO = cartas_config.valor("direitos-minerarios", "modulos.M9A.encaminhamento.termos_impacto_publico", TERMOS_IMPACTO_PUBLICO)


LISTA_A_APURAR = cartas_config.opcional("direitos-minerarios", "modulos.M9A.encaminhamento.lista_a_apurar")
CESSAO_PEQUENA = cartas_config.opcional("direitos-minerarios", _conf_cessao_pequena.CAMINHO)
if CESSAO_PEQUENA is not None and _conf_cessao_pequena.erros(CESSAO_PEQUENA):
    raise cartas_config.ErroCarta("; ".join(_conf_cessao_pequena.erros(CESSAO_PEQUENA)))


_PARTES_DA_CESSAO = re.compile(r"\d{3}\.\d{3}/\d{4}\s*-\s*(.+?)\s*-\s*cession[aá]rio:\s*(.+?)\s*-\s*cpf", re.IGNORECASE)


def _empresa_grande(nome: str) -> bool:
    return any(re.search(rf"\b{re.escape(e)}\b", nome.lower()) for e in empresas.lista_para(nome, EMPRESAS_RELEVANTES, IDENTIDADE_EMPRESAS))


def entre_empresas_grandes(atos: list) -> bool:
    """O próprio texto do ato diz quem cedeu e quem recebeu, e os dois são empresas da lista (ex.: Vale para Anglo American)."""
    partes = (_PARTES_DA_CESSAO.search(str(a.texto_narrativo or "")) for a in atos)
    return any(p and _empresa_grande(p.group(1)) and _empresa_grande(p.group(2)) for p in partes)


_FASE_DO_PROCESSO = {"requerimento_pesquisa": "REQ PESQ/", "autorizacao_pesquisa": "AUT PESQ/"}


def _area(v) -> Optional[float]:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None     # nan e zero também contam como área desconhecida


def cessao_pequena(atos: list, cfg: Optional[dict] = None) -> bool:
    """Cessão burocrática: área ainda em pesquisa, pequena, sem empresa grande entre as partes conhecidas e sem impacto no texto.
    A área é a soma dos processos do caso, para cessões em série no mesmo dia não passarem por pequenas. Sem área ou sem
    titular, não se aplica: na dúvida o caso segue o caminho de sempre. Desligada sem ativo=true."""
    cfg = CESSAO_PEQUENA if cfg is None else cfg
    if not cfg or cfg.get("ativo") is not True or not atos or not titularidade_sem_impacto_publico(atos):
        return False
    fases = tuple(_FASE_DO_PROCESSO[f] for f in cfg["fases_do_processo"])
    if any(not str(a.descricao or "").strip().upper().startswith(fases) for a in atos):
        return False
    if not any("cessao" in clsf.normalizar_termo(a.descricao).split() for a in atos):
        return False
    if any(not _norm(a.empresa) or _empresa_grande(a.empresa) for a in atos):
        return False
    partes = [p for p in (_PARTES_DA_CESSAO.search(str(a.texto_narrativo or "")) for a in atos) if p]
    if any(_empresa_grande(nome) for p in partes for nome in p.groups()):
        return False
    areas = {}
    for a in atos:
        n = _area(a.area_ha)
        if n is None:
            return False
        areas[a.processo] = max(n, areas.get(a.processo, 0))
    return sum(areas.values()) <= cfg["area_maxima_ha"]


def a_apurar(crit, atos: list = (), cfg: Optional[dict] = None) -> bool:
    """Transferência já aprovada, de mineral estratégico ou de empresa grande: vai para apuração em vez do arquivo.
    Precisa ser recente; entre duas empresas grandes a carteira pode dar um prazo maior. É prioridade de apuração, não
    relevância comprovada: não soma ponto nem muda nota. Desligada sem ativo=true."""
    cfg = LISTA_A_APURAR if cfg is None else cfg
    if not cfg or cfg.get("ativo") is not True or crit is None or crit.idade_dias is None or cessao_pequena(atos):
        return False
    prazo = cfg["atualidade_dias_entre_grandes"] if entre_empresas_grandes(atos) else cfg["atualidade_dias"]
    return (crit.objeto in cfg["objetos"] and crit.fase in cfg["fases"] and 0 <= crit.idade_dias <= prazo
            and any(r in crit.reforcos for r in cfg["exige_um_de"]))


def titularidade_sem_impacto_publico(atos: list) -> bool:
    """True se algum ato do caso é de titularidade e nenhum traz termo de impacto público explícito."""
    textos = [(str(a.descricao or "") + " " + str(a.texto_narrativo or "")).lower() for a in atos]
    return (any(p in t for t in textos for p in TERMOS_TITULARIDADE)
            and not any(p in t for t in textos for p in TERMOS_IMPACTO_PUBLICO))


def _norm(v: Optional[str]) -> str:
    return (v or "").strip().lower()


def extrair_signais_m9a(linha: dict, contagem_municipios_processo: int = 1) -> SignaisM9A:
    """`linha` é um dict com os campos de um evento/ato já filtrado pelo
    recorte M9A (ver ingestao_scm.aplicar_recorte_m9a). `contagem_municipios_processo`
    vem de um agrupamento por processo feito antes desta chamada.

    ACHADO/correção de 28/09/2026: a classificação por palavra-chave abaixo
    passou a rodar sobre `linha['descricao_tipo_evento']` (= DSEvento, nome
    do dicionário `Evento.txt`, join por `linha['id_tipo_evento']` = IDEvento
    — identidade oficial e estável do tipo de evento), nunca sobre
    `linha['evento_tipo']` (texto narrativo livre, mantido só para
    trecho_literal de evidência — ver extrair_evidencias_campo). Ver
    classificacao_scm.py para o achado completo. `autorizacao_extracao`
    também passou a exigir `situacao == 'concluido'` (pelo sufixo do
    dicionário: PUBL/AUTORIZADO/...) em vez do antigo `'protocolo' not in
    evento_tipo` — mesma ideia, mas genérica (funciona para qualquer tipo
    do dicionário 'em trâmite', não só quando a palavra é literalmente
    'protocolo')."""
    tipo = clsf.classificar(linha.get("id_tipo_evento"), linha.get("descricao_tipo_evento"))
    substancia = _norm(linha.get("substancia"))
    titular = _norm(linha.get("titular"))
    area_ha = linha.get("area_ha")

    mudanca_material = tipo.contem(*EVENTOS_MUDANCA_MATERIAL)
    decaimento_especifico = tipo.contem(*EVENTOS_DECAIMENTO_CADUCIDADE_INTERDICAO_LAVRA)

    return SignaisM9A(
        mudanca_material_direito=mudanca_material,
        decaimento_caducidade_ou_interdicao_lavra=decaimento_especifico,
        autorizacao_extracao=tipo.contem(*EVENTOS_AUTORIZACAO_EXTRACAO) and tipo.situacao == "concluido",
        avanco_pesquisa=tipo.contem(*EVENTOS_AVANCO_PESQUISA_APROVADO) and tipo.situacao == "concluido",
        alvara_comum_pesquisa=tipo.contem(*EVENTOS_ALVARA_COMUM),
        dimensao_objetiva=bool(area_ha) and str(area_ha).strip().replace(",", ".") not in ("", "0", "0.0"),
        empresa_relevante=any(e in titular for e in empresas.lista_para(titular, EMPRESAS_RELEVANTES, IDENTIDADE_EMPRESAS)),
        mineral_estrategico=any(m in substancia for m in MINERAIS_ESTRATEGICOS),
        reserva_ou_substancia=tipo.contem(*EVENTOS_RESERVA_SUBSTANCIA),
        varios_municipios=contagem_municipios_processo >= MIN_MUNICIPIOS,
        rotina=tipo.contem(*EVENTOS_ROTINA),
        exigencia_generica=tipo.contem(*EVENTOS_EXIGENCIA_GENERICA),
        retificacao_formal=tipo.contem(*EVENTOS_RETIFICACAO),
    )


def extrair_evidencias_campo(linha: dict) -> list:
    """Checklist Completo de Enriquecimento, seção 'Evidências e
    proveniência': mesmo dado estruturado (não texto livre) precisa de
    'trecho literal' rastreável por campo. Aqui o 'trecho' é o próprio
    valor da coluna do SCM, entre aspas — é literal porque é exatamente o
    que a fonte oficial publicou naquela coluna, sem interpretação do
    coletor (diferente dos SinaisM9A acima, que já são inferência).

    `area_ha` e `descricao_tipo_evento` entraram em 28/09/2026 (achado da
    auditoria: a área já era usada em dimensao_objetiva mas nunca virava
    evidência gravável; o nome do dicionário passou a ser o campo que
    efetivamente decide classificação, então também merece evidência
    própria, sustentando por que o tipo foi classificado como foi)."""
    campos_rastreados = [
        "processo", "evento_tipo", "descricao_tipo_evento", "titular",
        "substancia", "municipio", "data_evento", "area_ha",
    ]
    evidencias = []
    for campo in campos_rastreados:
        valor = linha.get(campo)
        if valor not in (None, ""):
            evidencias.append({"campo": campo, "trecho_literal": str(valor)})
    return evidencias
