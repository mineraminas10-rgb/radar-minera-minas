"""
Módulo 8 — extração heurística de sinais (SignaisVinculo/SignaisGravidade)
a partir do texto do comunicado.

AVISO — leia antes de confiar nisto em produção: esta é a peça mais
arriscada de todo o Módulo 8. scoring.py (a matemática da regra) está
testado e correto. Este arquivo, que decide QUAIS sinais estão presentes
num texto real, é heurística por palavra-chave e NÃO foi validada contra
nenhum documento real da SEMAD — só contra os resumos de uma linha que a
própria Carta Operacional dá para os 21 casos congelados (ver
test_signals.py). Um documento real tem muito mais nuance do que um
resumo de uma linha, e palavras-chave sozinhas erram por dois lados:

  - falso positivo: "concentrado" aparece num pigmento de tinta, não em
    minério (carta M8-A06 já veio como caso justamente por causa disso).
  - falso negativo: o texto descreve o mesmo fato sem usar nenhuma das
    palavras-chave cadastradas.

Por isso: todo caso com faixa_vinculo in ('provavel',) precisa ir para
revisão humana de qualquer forma (é a própria regra da carta, §8 faixa
5-7), o que dá uma rede de segurança para o extrator errar para cima. O
risco maior é um falso negativo que joga um caso minerário real para
'contextual'/'descartado' sem alerta. Por isso: NÃO rodar isto contra
dados reais em modo "grava direto e publica" sem a Rapha revisar uma
amostra real primeiro — ver `revisao_humana` obrigatória em main.py, que
mantém TODO evento (mesmo os 'confirmado') com revisao_humana='Pendente'
até ela aprovar.
"""
import re
from dataclasses import dataclass, replace
from typing import Optional

from scoring import SignaisVinculo, SignaisGravidade, PESO_SUSPEITA_ROMPIMENTO
# Valores editoriais: lidos da carta (cartas/base/*.json); o valor escrito abaixo é o padrão do código,
# usado só com RADAR_CARTAS_ORIGEM=codigo. Ver coletores/comum/cartas_config.py.
import os as _os_cartas
import sys as _sys_cartas
_COMUM_CARTAS = _os_cartas.path.join(_os_cartas.path.dirname(_os_cartas.path.abspath(__file__)), "..", "comum")
if _COMUM_CARTAS not in _sys_cartas.path:
    _sys_cartas.path.insert(0, _COMUM_CARTAS)
import cartas_config  # noqa: E402
import impacto_comunicado as impacto  # noqa: E402


# ----------------------------------------------------------------------------
# Vocabulário — carta §8 (vínculo) e §9/§10 (gravidade/gatilhos)
# ----------------------------------------------------------------------------

_KW_MODALIDADE_MINERACAO = [
    "mineração", "minerário", "minerária", "lavra", "atividade minerária",
]
_KW_MODALIDADE_MINERACAO = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.termos_modalidade_mineracao", _KW_MODALIDADE_MINERACAO)
_KW_MATERIAL_MINERAL = [
    "minério", "minerio", "rejeito", "polpa mineral", "polpa de minério",
    "estéril", "esteril", "sedimento", "turbidez",
]
_KW_MATERIAL_MINERAL = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.termos_material_mineral", _KW_MATERIAL_MINERAL)
_KW_INSUMO_ESTRUTURA = [
    "nitrato de amônia", "nitrato de amonia", "polímero", "polimero",
    "sump", "cava", "pilha de estéril", "usina", "barragem", "sirene",
]
_KW_INSUMO_ESTRUTURA = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.termos_insumo_estrutura", _KW_INSUMO_ESTRUTURA)
_KW_ACIDENTE_RODOVIARIO = [
    "tombamento", "acidente rodoviário", "acidente rodoviario",
    "transporte rodoviário", "transporte rodoviario",
]
_KW_ACIDENTE_RODOVIARIO = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.termos_acidente_rodoviario", _KW_ACIDENTE_RODOVIARIO)
# Produtos claramente não-minerários vistos na amostra negativa — carta
# §12: pigmento, produto industrial, carvão vegetal, óleos lubrificantes,
# emulsão asfáltica, cimento asfáltico, leite cru, tintas.
_KW_PRODUTO_NAO_MINERARIO = [
    "pigmento", "concentrado alcatone", "lifewood", "carvão vegetal",
    "carvao vegetal", "óleo lubrificante", "oleo lubrificante",
    "emulsão asfáltica", "emulsao asfaltica", "cimento asfáltico",
    "cimento asfaltico", "leite cru", "tinta", "usina de asfalto",
]
_KW_PRODUTO_NAO_MINERARIO = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.termos_produto_nao_minerario", _KW_PRODUTO_NAO_MINERARIO)

_KW_MUNICIPIOS_MINERADORES = [
    # lista não-exaustiva de municípios mineradores citados na própria
    # carta — usar só como sinal de DESEMPATE (§8), nunca sozinho.
    "conceição do pará", "conceicao do para", "conceição do mato dentro",
    "conceicao do mato dentro", "nova lima", "congonhas", "sabará",
    "sabara", "mariana", "barão de cocais", "barao de cocais", "itabira",
    "itatiaiuçu", "itatiaiucu",
]
_KW_MUNICIPIOS_MINERADORES = cartas_config.valor("acidentes-ambientais", "modulos.M8.vinculo.municipios_mineradores", _KW_MUNICIPIOS_MINERADORES)

# Singular e plural ("cursos d'água", PDF 257/2026 Sabará). O apóstrofo curvo (’ ‘ ´ `) é normalizado para o reto
# antes da busca (ver _lower_norm), então basta listar a forma com apóstrofo reto, com e sem acento.
_KW_CURSO_DAGUA = ["córrego", "corrego", "ribeirão", "ribeirao", "rio ",
                   "curso d'água", "curso d'agua", "curso dagua", "curso d agua",
                   "cursos d'água", "cursos d'agua", "cursos dagua", "cursos d agua",
                   "captação", "captacao", "abastecimento"]
_KW_CURSO_DAGUA = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_curso_dagua", _KW_CURSO_DAGUA)
# "barragem" sozinha NÃO dispara gravidade estrutural (local/contenção).
# Só conta com contexto de risco/interrupção/rompimento na janela abaixo.
_KW_RISCO_ESTRUTURAL = ["sirene", "rompimento", "risco de rompimento", "interrupção de abastecimento", "interrupcao de abastecimento"]
_KW_RISCO_ESTRUTURAL = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_risco_estrutural", _KW_RISCO_ESTRUTURAL)
_KW_BARRAGEM = "barragem"
_KW_BARRAGEM = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termo_barragem", _KW_BARRAGEM)
_KW_CONTEXTO_RISCO_BARRAGEM = ["risco", "rompimento", "interrupção", "interrupcao"]
_KW_CONTEXTO_RISCO_BARRAGEM = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_contexto_risco_barragem", _KW_CONTEXTO_RISCO_BARRAGEM)
_JANELA_CONTEXTO_BARRAGEM_CHARS = 60
_JANELA_CONTEXTO_BARRAGEM_CHARS = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.janela_contexto_barragem_caracteres", _JANELA_CONTEXTO_BARRAGEM_CHARS)
_KW_VITIMAS_EVACUACAO = ["vítima", "vitima", "evacuação", "evacuacao", "bloqueio", "risco à comunidade", "risco a comunidade"]
_KW_VITIMAS_EVACUACAO = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_vitimas_evacuacao", _KW_VITIMAS_EVACUACAO)

# "eventual rompimento", "suspeita de rompimento", "possível rompimento": é SUSPEITA de rompimento, não rompimento
# confirmado (recorte Zeca 15/12, FI-15-09: +2 estrutural exige alteração ou dano). O rompimento sob suspeita NÃO
# dispara o sinal booleano risco_estrutural (+2), nem como contexto de "barragem"; vira o sinal suspeita_rompimento,
# que scoring.score_gravidade pontua com scoring.PESO_SUSPEITA_ROMPIMENTO (+2, decisão da Raphaela 17/12/2026),
# só quando não há rompimento confirmado. Trechos: extrair_suspeitas_gravidade (status 'suspeita').
_KW_ROMPIMENTO = "rompimento"
_KW_ROMPIMENTO = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termo_rompimento", _KW_ROMPIMENTO)
_KW_SUSPEITA = ["eventual ", "eventuais ", "suspeita", "possível ", "possivel ", "possíveis ", "possiveis ",
                "hipótese", "hipotese", "poderia", "pode ter", "podem ter", "provável ", "provavel "]
_KW_SUSPEITA = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_suspeita", _KW_SUSPEITA)
_JANELA_SUSPEITA_CHARS = 30  # caracteres antes de "rompimento" onde a marca de suspeita é procurada
_JANELA_SUSPEITA_CHARS = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.janela_suspeita_caracteres", _JANELA_SUSPEITA_CHARS)
# Saiu do limite da operação: comparação direta (sem guarda de negação), como sempre foi.
_KW_FORA_DA_OPERACAO = ["fora da contenção", "área externa", "area externa"]
_KW_FORA_DA_OPERACAO = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_fora_da_operacao", _KW_FORA_DA_OPERACAO)
_KW_REJEITO_PRODUTO_VOLUME = ["rejeito", "produto perigoso", "volume significativo"]
_KW_REJEITO_PRODUTO_VOLUME = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.termos_rejeito_produto_volume", _KW_REJEITO_PRODUTO_VOLUME)
LIMITE_COMUNICACAO_MINUTOS = 360  # carta M8 §9: comunicado ao NEA mais de 6 horas depois da ocorrência
LIMITE_COMUNICACAO_MINUTOS = cartas_config.valor("acidentes-ambientais", "modulos.M8.gravidade.limite_comunicacao_minutos", LIMITE_COMUNICACAO_MINUTOS)

_APOSTROFOS = str.maketrans({"’": "'", "‘": "'", "´": "'", "`": "'",
                             # Quebra de linha/tabulação do OCR e do pdfplumber vira espaço (1 por 1): "eventual\nrompimento"
                             # e "não\nalterou" têm de ser lidos como no papel (Sabará 257/2026, Horizontes 262/2026).
                             "\n": " ", "\r": " ", "\t": " ", "\f": " ", "\v": " ", "\u00a0": " "})


def _lower_norm(texto: str) -> str:
    """lower() + apóstrofos curvos -> reto + quebras de linha -> espaço. Troca 1 caractere por 1, então as posições
    batem com o texto original."""
    return texto.lower().translate(_APOSTROFOS)


_NEGACOES = ["sem ", "não ", "nao ", "ausência de ", "ausencia de ", "nenhum ", "nenhuma "]
_NEGACOES = cartas_config.valor("acidentes-ambientais", "modulos.M8.leitura_texto.negacoes", _NEGACOES)
_JANELA_NEGACAO_CHARS = 25  # olha essa quantidade de caracteres antes da palavra-chave
_JANELA_NEGACAO_CHARS = cartas_config.valor("acidentes-ambientais", "modulos.M8.leitura_texto.janela_negacao_caracteres", _JANELA_NEGACAO_CHARS)


def _tem_negacao_antes(texto_lower: str, posicao: int) -> bool:
    """Guarda simples contra negação: 'sem vínculo minerário comprovado' não
    deve contar como sinal positivo de 'minerário'. Não é análise
    sintática de verdade — é a razão pela qual este arquivo continua
    marcado como não-validado contra documento real (ver aviso no topo)."""
    inicio = max(0, posicao - _JANELA_NEGACAO_CHARS)
    janela = texto_lower[inicio:posicao]
    return any(neg in janela for neg in _NEGACOES)


def _rompimento_sob_suspeita(texto_lower: str, posicao_rompimento: int) -> bool:
    """True se há marca de suspeita/hipótese ("eventual", "suspeita", "possível"...) logo antes de 'rompimento'."""
    inicio = max(0, posicao_rompimento - _JANELA_SUSPEITA_CHARS)
    janela = texto_lower[inicio:posicao_rompimento]
    return any(s in janela for s in _KW_SUSPEITA)


_IMPACTO = impacto.carregar()   # None: a carteira não separa impacto comprovado de possível


def _ocorrencia_vale(texto_lower: str, palavra: str, posicao: int) -> bool:
    """Ocorrência conta como sinal: não negada e, se for rompimento, não sob suspeita (suspeita vai à parte)."""
    if _tem_negacao_antes(texto_lower, posicao):
        return False
    if _KW_ROMPIMENTO in palavra:
        pos_romp = posicao + palavra.index(_KW_ROMPIMENTO)
        if _rompimento_sob_suspeita(texto_lower, pos_romp):
            return False
    return True


def _contem_alguma(texto: str, palavras: list) -> bool:
    t = _lower_norm(texto)
    for p in palavras:
        pos = t.find(p)
        while pos != -1:
            if _ocorrencia_vale(t, p, pos):
                return True
            pos = t.find(p, pos + 1)
    return False


def _janela_barragem_tem_contexto_risco(texto_lower: str, posicao: int) -> bool:
    """True se, ao redor de 'barragem', há risco/rompimento/interrupção (rompimento sob suspeita não conta)."""
    inicio = max(0, posicao - _JANELA_CONTEXTO_BARRAGEM_CHARS)
    fim = min(len(texto_lower), posicao + len(_KW_BARRAGEM) + _JANELA_CONTEXTO_BARRAGEM_CHARS)
    for ctx in _KW_CONTEXTO_RISCO_BARRAGEM:
        p = texto_lower.find(ctx, inicio)
        while p != -1 and p + len(ctx) <= fim:
            if ctx != _KW_ROMPIMENTO or not _rompimento_sob_suspeita(texto_lower, p):
                return True
            p = texto_lower.find(ctx, p + 1)
    return False


def _iter_barragem_com_contexto_risco(texto: str):
    t = _lower_norm(texto)
    pos = t.find(_KW_BARRAGEM)
    while pos != -1:
        if not _tem_negacao_antes(t, pos) and _janela_barragem_tem_contexto_risco(t, pos):
            yield pos
        pos = t.find(_KW_BARRAGEM, pos + 1)


def _contem_barragem_com_contexto_risco(texto: str) -> bool:
    return next(_iter_barragem_com_contexto_risco(texto), None) is not None


def extrair_signais_vinculo(texto: str, local_descrito: str = "", empresa_citada: str = "") -> SignaisVinculo:
    base = f"{texto}\n{local_descrito}\n{empresa_citada}"

    tem_produto_nao_minerario = _contem_alguma(base, _KW_PRODUTO_NAO_MINERARIO)
    tem_material = _contem_alguma(base, _KW_MATERIAL_MINERAL) and not tem_produto_nao_minerario
    tem_modalidade = _contem_alguma(base, _KW_MODALIDADE_MINERACAO)
    tem_insumo = _contem_alguma(base, _KW_INSUMO_ESTRUTURA)
    tem_rodoviario = _contem_alguma(base, _KW_ACIDENTE_RODOVIARIO)
    tem_municipio_minerador = _contem_alguma(base, _KW_MUNICIPIOS_MINERADORES)

    return SignaisVinculo(
        modalidade_mineracao=tem_modalidade,
        mina_identificada=False,  # TODO: exige cruzamento com cadastro de minas/empresas (carta §8) — não dá para inferir só por regex
        material_mineral=tem_material,
        insumo_estrutura_vinculada=tem_insumo,
        municipio_minerador=tem_municipio_minerador,
        produto_causa_nao_mineraria=tem_produto_nao_minerario and not (tem_material or tem_modalidade or tem_insumo),
        acidente_rodoviario_comum=tem_rodoviario and not (tem_material or tem_modalidade or tem_insumo),
    )


def _atraso_do_cabecalho(texto: str) -> Optional[int]:
    """Minutos entre DATA/HORA DA OCORRÊNCIA e DATA/HORA DO COMUNICADO (ao NEA), lidos do cabeçalho rotulado
    do comunicado por campos_comunicado (determinístico; data ausente ou inválida => None, nunca chute)."""
    import campos_comunicado  # import tardio: campos_comunicado não depende deste módulo
    return campos_comunicado.extrair_campos(texto).get("atraso_comunicacao_minutos")


def horas_ate_comunicacao(texto: str) -> Optional[float]:
    """Intervalo CALCULADO (não procurado no texto) entre DATA/HORA DA OCORRÊNCIA e DATA/HORA DO COMUNICADO ao NEA,
    em horas. None se uma das datas faltar ou for inválida. Ex.: Sabará 257/2026 = 76.0. A regra de pontuação
    (Carta M8 §9, scoring.score_gravidade) usa o limite de 6 h: comunicacao_mais_de_6_horas => +1."""
    minutos = _atraso_do_cabecalho(texto)
    return None if minutos is None else round(minutos / 60, 2)


def extrair_signais_gravidade(texto: str, atraso_comunicacao_minutos: Optional[int] = None) -> SignaisGravidade:
    # Quem chama pode passar o atraso; se não passar (main.py hoje não passa), ele é lido do próprio cabeçalho.
    # Ex.: Sabará 257/2026 — ocorrência 16/11 12:00, comunicado 19/11 16:00 = 76 h (4.560 min) > 6 h.
    if atraso_comunicacao_minutos is None:
        atraso_comunicacao_minutos = _atraso_do_cabecalho(texto)
    sig = SignaisGravidade(
        atingiu_ou_pode_atingir_curso_dagua=_contem_alguma(texto, _KW_CURSO_DAGUA),
        ultrapassou_limites_operacao=any(k in texto.lower() for k in _KW_FORA_DA_OPERACAO),
        rejeito_ou_produto_perigoso_ou_volume_significativo=_contem_alguma(texto, _KW_REJEITO_PRODUTO_VOLUME),
        risco_estrutural_ou_interrupcao_abastecimento=(
            _contem_alguma(texto, _KW_RISCO_ESTRUTURAL)
            or _contem_barragem_com_contexto_risco(texto)
        ),
        comunicacao_mais_de_6_horas=(atraso_comunicacao_minutos is not None and atraso_comunicacao_minutos > LIMITE_COMUNICACAO_MINUTOS),
        vitimas_evacuacao_bloqueio_ou_risco_comunidade=_contem_alguma(texto, _KW_VITIMAS_EVACUACAO),
        suspeita_rompimento=bool(extrair_suspeitas_gravidade(texto)),
    )
    return sig if _IMPACTO is None else _separar_possiveis(sig, texto)


_TERMOS_DO_SINAL = {
    "atingiu_ou_pode_atingir_curso_dagua": _KW_CURSO_DAGUA,
    "ultrapassou_limites_operacao": _KW_FORA_DA_OPERACAO,
    "rejeito_ou_produto_perigoso_ou_volume_significativo": _KW_REJEITO_PRODUTO_VOLUME,
    "risco_estrutural_ou_interrupcao_abastecimento": _KW_RISCO_ESTRUTURAL,
    "vitimas_evacuacao_bloqueio_ou_risco_comunidade": _KW_VITIMAS_EVACUACAO,
}


def _separar_possiveis(sig: SignaisGravidade, texto: str) -> SignaisGravidade:
    """Só fica ligado o sinal que o texto afirma; o que é hipótese ou simples menção vai para `possiveis`, sem nota.
    Barragem com "risco" por perto é hipótese; com rompimento afirmado, o próprio termo de rompimento já confirma o sinal."""
    t, possiveis, desligar = _lower_norm(texto), [], []
    for campo, termos in _TERMOS_DO_SINAL.items():
        if not getattr(sig, campo):
            continue
        leituras = {impacto.ler(_IMPACTO, t, p, pos, termos is _KW_CURSO_DAGUA)
                    for p in termos for pos in impacto.posicoes(t, p) if _ocorrencia_vale(t, p, pos)} - {None}
        if True in leituras:
            continue
        desligar.append(campo)
        # "rio " dentro de "necessário " não é menção a rio: sem nenhuma palavra inteira, o sinal só é desligado
        if leituras or campo == "risco_estrutural_ou_interrupcao_abastecimento":
            possiveis.append(campo)
    if sig.suspeita_rompimento and ("risco_estrutural_ou_interrupcao_abastecimento" in possiveis
                                    or not sig.risco_estrutural_ou_interrupcao_abastecimento):
        possiveis.append("suspeita_rompimento")
    return replace(sig, possiveis=tuple(possiveis), **{campo: False for campo in desligar})


# ----------------------------------------------------------------------------
# Evidências por campo (Checklist Completo de Enriquecimento Pré-Release,
# seção "Evidências e proveniência": "Exigir ao menos uma evidência ativa
# para cada frase factual" e "guardar... trecho literal"). Os sinais acima
# só dizem SE algo foi encontrado (True/False); as funções abaixo dizem
# ONDE — o trecho exato do texto que sustenta cada sinal, pra gravar em
# `evidencias` (campo `trecho_literal`). Reusa a mesma lógica de match e
# guarda de negação de `_contem_alguma`, só que devolvendo o trecho em vez
# de um booleano.
# ----------------------------------------------------------------------------
_JANELA_TRECHO_CHARS = 60  # contexto ao redor da palavra-chave, pra cada lado
_JANELA_TRECHO_CHARS = cartas_config.valor("acidentes-ambientais", "modulos.M8.leitura_texto.janela_trecho_caracteres", _JANELA_TRECHO_CHARS)


def _trechos_para(texto: str, palavras: list, campo: str) -> list:
    """Retorna uma lista de {campo, trecho_literal, palavra_gatilho} — uma
    entrada por ocorrência não-negada de qualquer palavra de `palavras`
    em `texto`. Dedupa por (campo, trecho) pra não gravar a mesma frase
    duas vezes quando duas palavras da mesma lista caem na mesma janela."""
    t = _lower_norm(texto)
    encontrados = []
    vistos = set()
    for p in palavras:
        pos = t.find(p)
        while pos != -1:
            if _ocorrencia_vale(t, p, pos):
                inicio = max(0, pos - _JANELA_TRECHO_CHARS)
                fim = min(len(texto), pos + len(p) + _JANELA_TRECHO_CHARS)
                trecho = texto[inicio:fim].strip()
                chave = (campo, trecho)
                if chave not in vistos and trecho:
                    vistos.add(chave)
                    encontrados.append({"campo": campo, "trecho_literal": trecho, "palavra_gatilho": p})
            pos = t.find(p, pos + 1)
    return encontrados


def _trechos_barragem_com_contexto_risco(texto: str, campo: str) -> list:
    """Trechos de 'barragem' só quando há contexto de risco na janela."""
    encontrados = []
    vistos = set()
    for pos in _iter_barragem_com_contexto_risco(texto):
        inicio = max(0, pos - _JANELA_TRECHO_CHARS)
        fim = min(len(texto), pos + len(_KW_BARRAGEM) + _JANELA_TRECHO_CHARS)
        trecho = texto[inicio:fim].strip()
        chave = (campo, trecho)
        if chave not in vistos and trecho:
            vistos.add(chave)
            encontrados.append({"campo": campo, "trecho_literal": trecho, "palavra_gatilho": _KW_BARRAGEM})
    return encontrados


def extrair_evidencias_vinculo(texto: str, local_descrito: str = "", empresa_citada: str = "") -> list:
    """Evidências por trás de SignaisVinculo — uma entrada por campo que
    disparou algum sinal positivo do score de vínculo (carta §8)."""
    base = f"{texto}\n{local_descrito}\n{empresa_citada}"
    evidencias = []
    evidencias += _trechos_para(base, _KW_MODALIDADE_MINERACAO, "modalidade_mineracao")
    evidencias += _trechos_para(base, _KW_MATERIAL_MINERAL, "material_mineral")
    evidencias += _trechos_para(base, _KW_INSUMO_ESTRUTURA, "insumo_estrutura_vinculada")
    evidencias += _trechos_para(base, _KW_MUNICIPIOS_MINERADORES, "municipio_minerador")
    evidencias += _trechos_para(base, _KW_PRODUTO_NAO_MINERARIO, "produto_causa_nao_mineraria")
    evidencias += _trechos_para(base, _KW_ACIDENTE_RODOVIARIO, "acidente_rodoviario_comum")
    return evidencias


# rótulo + só o valor de data/hora (o cabeçalho às vezes vem todo numa linha só, então não dá para ir até o \n)
_VALOR_DATA_HORA = r"\s*\d{1,2}/\d{1,2}/\d{4}(?:\s*[-–—,]?\s*\d{1,2}[:h]\d{2}(?::\d{2})?)?"
_RE_LINHA_DATA_OCORRENCIA = re.compile(r"DATA\s*/\s*HORA\s+DA\s+OCORR[EÊ]NCIA\s*[:;]" + _VALOR_DATA_HORA)
_RE_LINHA_DATA_COMUNICADO = re.compile(r"DATA\s*/\s*HORA\s+DO\s+COMUNICADO(?:\s+AO\s+NEA)?\s*[:;]" + _VALOR_DATA_HORA)


def _trechos_atraso(texto: str, atraso_comunicacao_minutos: Optional[int]) -> list:
    """Evidência do +1 de comunicação >6 h: as duas linhas literais de data/hora do cabeçalho."""
    if atraso_comunicacao_minutos is None:
        atraso_comunicacao_minutos = _atraso_do_cabecalho(texto)
    if atraso_comunicacao_minutos is None or atraso_comunicacao_minutos <= LIMITE_COMUNICACAO_MINUTOS:
        return []
    linhas = [m.group(0).strip() for rx in (_RE_LINHA_DATA_OCORRENCIA, _RE_LINHA_DATA_COMUNICADO)
              for m in [rx.search(texto)] if m]
    trecho = " | ".join(linhas) if linhas else f"atraso de comunicação informado: {atraso_comunicacao_minutos} min"
    return [{"campo": "comunicacao_mais_de_6_horas", "trecho_literal": trecho,
             "palavra_gatilho": f"atraso {atraso_comunicacao_minutos} min"}]


def extrair_suspeitas_gravidade(texto: str) -> list:
    """Rompimento narrado como hipótese ("eventual rompimento de dique"): registrado como SUSPEITA de rompimento
    (status 'suspeita'), não como rompimento confirmado; vira tarefa de apuração. Pontos: pontos_suspeita_gravidade."""
    t = _lower_norm(texto)
    saida, vistos = [], set()
    pos = t.find(_KW_ROMPIMENTO)
    while pos != -1:
        if not _tem_negacao_antes(t, pos) and _rompimento_sob_suspeita(t, pos):
            inicio = max(0, pos - _JANELA_TRECHO_CHARS)
            fim = min(len(texto), pos + len(_KW_ROMPIMENTO) + _JANELA_TRECHO_CHARS)
            trecho = texto[inicio:fim].strip()
            if trecho and trecho not in vistos:
                vistos.add(trecho)
                saida.append({"campo": "risco_estrutural_ou_interrupcao_abastecimento", "status": "suspeita",
                              "trecho_literal": trecho, "palavra_gatilho": _KW_ROMPIMENTO})
        pos = t.find(_KW_ROMPIMENTO, pos + 1)
    for s in saida:
        s["peso_suspeita"] = PESO_SUSPEITA_ROMPIMENTO
    return saida


def pontos_suspeita_gravidade(texto: str, peso: Optional[float] = None) -> float:
    """Pontos que a suspeita de rompimento soma no score (uma vez por documento): o peso vigente
    (scoring.PESO_SUSPEITA_ROMPIMENTO = 2) se há suspeita e NÃO há rompimento confirmado; senão 0."""
    peso = PESO_SUSPEITA_ROMPIMENTO if peso is None else peso
    sig = extrair_signais_gravidade(texto)
    return float(peso) if sig.suspeita_rompimento and not sig.risco_estrutural_ou_interrupcao_abastecimento else 0.0


def extrair_evidencias_gravidade(texto: str, atraso_comunicacao_minutos: Optional[int] = None) -> list:
    """Evidências por trás de SignaisGravidade (carta §9/§10)."""
    evidencias = []
    evidencias += _trechos_para(texto, _KW_CURSO_DAGUA, "atingiu_ou_pode_atingir_curso_dagua")
    evidencias += _trechos_para(texto, _KW_REJEITO_PRODUTO_VOLUME,
                                 "rejeito_ou_produto_perigoso_ou_volume_significativo")
    evidencias += _trechos_para(texto, _KW_RISCO_ESTRUTURAL, "risco_estrutural_ou_interrupcao_abastecimento")
    evidencias += _trechos_barragem_com_contexto_risco(texto, "risco_estrutural_ou_interrupcao_abastecimento")
    evidencias += _trechos_para(texto, _KW_VITIMAS_EVACUACAO, "vitimas_evacuacao_bloqueio_ou_risco_comunidade")
    evidencias += _trechos_atraso(texto, atraso_comunicacao_minutos)
    if not _contem_alguma(texto, _KW_RISCO_ESTRUTURAL) and not _contem_barragem_com_contexto_risco(texto):
        evidencias += [{"campo": "suspeita_rompimento", "trecho_literal": s["trecho_literal"],
                        "palavra_gatilho": s["palavra_gatilho"], "status": "suspeita"}
                       for s in extrair_suspeitas_gravidade(texto)]
    return evidencias
