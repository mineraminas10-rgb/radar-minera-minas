"""
Módulo 9A (Movimentações dos Processos Minerários da ANM) — motor de
pontuação. Implementa a rubrica SCORE-M9A-V0.3 da Carta Operacional
Módulo 9A v1.0 (19/09/2026), seções 6 e 7 (travas semânticas).

Escala 0 a 10 (§6). Faixas: A 8-10, B 5-7, C 2-4, D 0-1.

Versão da regra: SCORE-M9A-V0.3.
"""
from dataclasses import dataclass
from typing import List, Tuple
# Valores editoriais: lidos da carta (cartas/base/*.json); o valor escrito abaixo é o padrão do código,
# usado só com RADAR_CARTAS_ORIGEM=codigo. Ver coletores/comum/cartas_config.py.
import os as _os_cartas
import sys as _sys_cartas
_COMUM_CARTAS = _os_cartas.path.join(_os_cartas.path.dirname(_os_cartas.path.abspath(__file__)), "..", "comum")
if _COMUM_CARTAS not in _sys_cartas.path:
    _sys_cartas.path.insert(0, _COMUM_CARTAS)
import cartas_config  # noqa: E402


def _sinal(v) -> str:
    """Peso formatado como na carta: +4, -5, +1.5."""
    v = int(v) if float(v).is_integer() else v
    return f"+{v}" if v >= 0 else f"{v}"


VERSAO_REGRA_SCORE = "SCORE-M9A-V0.3"
VERSAO_REGRA_SCORE = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.versao_regra", VERSAO_REGRA_SCORE)

# ----------------------------------------------------------------------------
# Pesos documentados (extração pura dos números já usados dentro de
# score_m9a abaixo — não muda nenhum cálculo). Mesma lógica/propósito do
# equivalente em coletores/m8_acidentes/scoring.py — ver os comentários lá.
# Adição de 28/09/2026, etapa "pipeline" da implementação do Escopo v2.8.
# ----------------------------------------------------------------------------
PESOS_M9A = {
    "mudanca_material_direito": 4,
    "autorizacao_extracao": 3,
    "avanco_pesquisa": 3,
    "alvara_comum_pesquisa": 2,
    "dimensao_objetiva": 2,
    "empresa_relevante": 1,
    "mineral_estrategico": 2,
    "reserva_ou_substancia": 1,
    "varios_municipios": 1,
}
PESOS_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.pesos", PESOS_M9A)
REDUTORES_M9A = {
    "rotina": -5,
    "exigencia_generica": -3,
    "retificacao_formal": -2,
}
REDUTORES_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.redutores", REDUTORES_M9A)

# Escala já é 0-10 por definição da carta (§6) — não é uma leitura minha
# como o teto do M8-gravidade é; é o valor literal do documento.
TETO_NORMALIZACAO_M9A = 10.0
TETO_NORMALIZACAO_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_normalizacao_pontos", TETO_NORMALIZACAO_M9A)

TETO_ACUMULADO = 10  # acumulação dos positivos, antes dos redutores
TETO_ACUMULADO = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_acumulado_pontos", TETO_ACUMULADO)
TETO_ROTINA = 1  # rotina não gera A/B isoladamente (§7)
TETO_ROTINA = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_rotina_pontos", TETO_ROTINA)
TETO_EXIGENCIA_GENERICA = 4  # exigência genérica não vira alerta isolado (§7)
TETO_EXIGENCIA_GENERICA = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_exigencia_generica_pontos", TETO_EXIGENCIA_GENERICA)
TETO_AVANCO_SEM_REFORCO = 7  # relatório aprovado sem dimensão ou mineral estratégico (§7)
TETO_AVANCO_SEM_REFORCO = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_avanco_sem_reforco_pontos", TETO_AVANCO_SEM_REFORCO)
TETO_ALVARA_ISOLADO = 4  # alvará comum sem outro gatilho (§7)
TETO_ALVARA_ISOLADO = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_alvara_isolado_pontos", TETO_ALVARA_ISOLADO)
TETO_RESERVA_SEM_DIMENSAO = 7  # reavaliação de reserva sem dimensão (§7)
TETO_RESERVA_SEM_DIMENSAO = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.teto_reserva_sem_dimensao_pontos", TETO_RESERVA_SEM_DIMENSAO)
PISO_DECAIMENTO_LAVRA = 8  # decaimento/caducidade/interdição de concessão de lavra (§7)
PISO_DECAIMENTO_LAVRA = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.piso_decaimento_lavra_pontos", PISO_DECAIMENTO_LAVRA)
LIMITES_FAIXA = {"A": 8, "B": 5, "C": 2}  # nota mínima de cada faixa (§6); abaixo de C é D
LIMITES_FAIXA = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.limites_faixa", LIMITES_FAIXA)
PRIORIDADES_FILA = {"A", "B"}  # prioridades que entram na fila ativa
PRIORIDADES_FILA = cartas_config.valor("direitos-minerarios", "modulos.M9A.encaminhamento.prioridades_fila", PRIORIDADES_FILA)


def calcular_score_normalizado(score_bruto: float, teto_teorico: float = TETO_NORMALIZACAO_M9A) -> float:
    """Reescala score_bruto (0-10) para 0-100 — mesmo contrato da função
    equivalente em m8_acidentes/scoring.py, para ranking transversal entre
    módulos usar sempre a mesma escala (score_normalizado)."""
    if teto_teorico <= 0:
        return 0.0
    normalizado = (max(score_bruto, 0.0) / teto_teorico) * 100
    return round(min(normalizado, 100.0), 2)


@dataclass
class SignaisM9A:
    # Positivos (carta §6)
    mudanca_material_direito: bool = False    # +4 — decaimento/caducidade/cessão/transferência/penhora/indisponibilidade/interdição/renúncia/concessão
    autorizacao_extracao: bool = False        # +3 — guia de utilização ou portaria de lavra (exclui mero protocolo)
    avanco_pesquisa: bool = False             # +3 — relatório aprovado, nova substância ou reavaliação aprovada
    alvara_comum_pesquisa: bool = False       # +2 — só como sinal de monitoramento quando isolado
    dimensao_objetiva: bool = False           # +2 — área, volume, tonelagem, produção ou outra grandeza
    empresa_relevante: bool = False           # +1 — fator secundário de relevância empresarial
    mineral_estrategico: bool = False         # +2 — ferro, ouro, lítio, manganês, nióbio, grafite, terras raras, cobalto, níquel, fosfato, titânio
    reserva_ou_substancia: bool = False       # +1 — nova substância ou reavaliação de reserva
    varios_municipios: bool = False           # +1 — dois ou mais municípios no mesmo processo

    # Redutores (carta §6, cada um com teto próprio — ver §7)
    rotina: bool = False                      # -5, teto final 1 — protocolo, juntada, pagamento TAH/RAL, documento diverso
    exigencia_generica: bool = False          # -3, teto final 4 — não pode virar alerta isolado
    retificacao_formal: bool = False          # -2 — quando não altera área/prazo/interdição/suspensão/elemento material

    # Trava de piso (carta §7): SUBCONJUNTO específico de mudanca_material_direito.
    # A carta dá o piso mínimo A só para decaimento/caducidade/interdição de
    # CONCESSÃO DE LAVRA — não para os outros atos do mesmo grupo (cessão,
    # transferência, penhora, indisponibilidade, renúncia, concessão
    # simples). Por isso é um sinal separado, não o mesmo booleano.
    decaimento_caducidade_ou_interdicao_lavra: bool = False


def score_m9a(sig: SignaisM9A) -> Tuple[float, str, List[str]]:
    """Retorna (score, faixa, justificativa) — Carta M9A §6/§7.

    faixa in {'A' (8-10), 'B' (5-7), 'C' (2-4), 'D' (0-1)}
    """
    pontos = 0.0
    justificativa: List[str] = []

    positivos = [
        (sig.mudanca_material_direito, PESOS_M9A["mudanca_material_direito"], "mudança material do direito"),
        (sig.autorizacao_extracao, PESOS_M9A["autorizacao_extracao"], "autorização de extração"),
        (sig.avanco_pesquisa, PESOS_M9A["avanco_pesquisa"], "avanço de pesquisa"),
        (sig.alvara_comum_pesquisa, PESOS_M9A["alvara_comum_pesquisa"], "alvará comum de pesquisa"),
        (sig.dimensao_objetiva, PESOS_M9A["dimensao_objetiva"], "dimensão objetiva"),
        (sig.mineral_estrategico, PESOS_M9A["mineral_estrategico"], "mineral estratégico"),
        (sig.reserva_ou_substancia, PESOS_M9A["reserva_ou_substancia"], "reserva ou substância"),
        (sig.varios_municipios, PESOS_M9A["varios_municipios"], "vários municípios"),
        (sig.empresa_relevante, PESOS_M9A["empresa_relevante"], "empresa relevante — fator secundário"),
    ]
    # Pesos lidos de PESOS_M9A (carta direitos-minerarios); o texto mostra o peso efetivamente usado.
    for ativo, valor, texto in positivos:
        if ativo:
            pontos += valor
            justificativa.append(f"{texto} ({_sinal(valor)})")

    # Escala é 0-10 (§6); espelha o teto de acumulação positiva do M8 antes
    # dos redutores, por simetria — a carta M9A não repete essa frase
    # explicitamente, então isto é uma leitura minha: CONFIRMAR COM A RAPHA.
    pontos = min(pontos, TETO_ACUMULADO)

    if sig.rotina:
        pontos += REDUTORES_M9A["rotina"]
        justificativa.append(f"rotina: protocolo/juntada/TAH/RAL/documento diverso ({_sinal(REDUTORES_M9A['rotina'])})")
    if sig.exigencia_generica:
        pontos += REDUTORES_M9A["exigencia_generica"]
        justificativa.append(f"exigência genérica ({_sinal(REDUTORES_M9A['exigencia_generica'])})")
    if sig.retificacao_formal:
        pontos += REDUTORES_M9A["retificacao_formal"]
        justificativa.append(f"retificação formal, sem alteração material ({_sinal(REDUTORES_M9A['retificacao_formal'])})")

    pontos = max(pontos, 0.0)

    # Tetos semânticos (§7) — aplicados depois dos redutores.
    if sig.rotina:
        pontos = min(pontos, TETO_ROTINA)
        justificativa.append("teto: rotina não gera prioridade A/B isoladamente (§7)")
    if sig.exigencia_generica:
        pontos = min(pontos, TETO_EXIGENCIA_GENERICA)
        justificativa.append("teto: exigência genérica não vira alerta isolado (§7)")

    tem_reforco = sig.dimensao_objetiva or sig.mineral_estrategico
    if sig.avanco_pesquisa and not tem_reforco:
        pontos = min(pontos, TETO_AVANCO_SEM_REFORCO)
        justificativa.append("teto B: relatório de pesquisa aprovado sem dimensão objetiva/mineral estratégico (§7)")

    outro_gatilho = any([
        sig.mudanca_material_direito, sig.autorizacao_extracao, sig.avanco_pesquisa,
        sig.dimensao_objetiva, sig.mineral_estrategico,
        sig.reserva_ou_substancia, sig.varios_municipios,
    ])
    if sig.alvara_comum_pesquisa and not outro_gatilho:
        pontos = min(pontos, TETO_ALVARA_ISOLADO)
        justificativa.append("teto C: alvará comum de pesquisa sem outro gatilho (§7)")

    if sig.reserva_ou_substancia and not sig.dimensao_objetiva:
        pontos = min(pontos, TETO_RESERVA_SEM_DIMENSAO)
        justificativa.append("teto B: reavaliação de reserva sem dimensão comprovada (§7)")

    # Piso (§7) — aplicado por último, prevalece sobre os tetos acima no
    # caso (não esperado na prática) de conflito.
    if sig.decaimento_caducidade_ou_interdicao_lavra:
        pontos = max(pontos, PISO_DECAIMENTO_LAVRA)
        justificativa.append("piso A: decaimento/caducidade/interdição de concessão de lavra (§7) — "
                              "não autoriza afirmar perda do título antes da decisão final")

    if pontos >= LIMITES_FAIXA["A"]:
        faixa = "A"
    elif pontos >= LIMITES_FAIXA["B"]:
        faixa = "B"
    elif pontos >= LIMITES_FAIXA["C"]:
        faixa = "C"
    else:
        faixa = "D"

    return pontos, faixa, justificativa


# Valores numéricos dos pisos/tetos semânticos do §7 — mesmos números já
# usados dentro de score_m9a() (min()/max() acima), só nomeados aqui para
# montar_memoria_calculo() não precisar duplicar a matemática, só detectar
# (via a justificativa que score_m9a() já produziu) qual regra disparou.
# Casamento por trecho único do texto, não string inteira, para não
# quebrar com uma vírgula fora de lugar.
_PISO_FRAGMENTOS_M9A = [
    ("piso A: decaimento/caducidade/interdição de concessão de lavra", 8.0),
]
_PISO_FRAGMENTOS_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.pisos_semanticos", _PISO_FRAGMENTOS_M9A)
_TETO_FRAGMENTOS_M9A = [
    ("teto: rotina não gera prioridade", 1.0),
    ("teto: exigência genérica não vira alerta", 4.0),
    ("teto B: relatório de pesquisa aprovado", 7.0),
    ("teto C: alvará comum de pesquisa", 4.0),
]
_TETO_FRAGMENTOS_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.tetos_semanticos", _TETO_FRAGMENTOS_M9A)


def montar_memoria_calculo(sig: SignaisM9A, justificativa: List[str]) -> dict:
    """Extrai, dos sinais já calculados por score_m9a (não recalcula nada),
    os gatilhos/redutores/piso/teto que estavam ativos — para popular
    event_scores.gatilhos_aplicados/redutores_aplicados/piso_aplicado/
    teto_aplicado. Chamar DEPOIS de score_m9a(sig), com a mesma
    justificativa que ele devolveu.

    ACHADO da auditoria de 28/09/2026, corrigido aqui: event_scores.
    piso_aplicado/teto_aplicado são numeric(6,2) no banco, mas esta função
    gravava a LISTA de texto da justificativa (não um número) — mesmo bug
    do equivalente em coletores/m8_acidentes/scoring.py, confirmado aqui
    porque este caso de teste dispara justamente o piso A (decaimento).
    Quando mais de um teto dispara na mesma pontuação (podem se acumular
    — score_m9a() aplica vários min() em sequência), grava o mais
    restritivo (o menor valor), que é o que de fato limitou o score
    final."""
    gatilhos = {campo: peso for campo, peso in PESOS_M9A.items() if getattr(sig, campo, False)}
    redutores = {campo: peso for campo, peso in REDUTORES_M9A.items() if getattr(sig, campo, False)}
    pisos_disparados = [valor for frag, valor in _PISO_FRAGMENTOS_M9A
                         if any(frag in j for j in justificativa)]
    tetos_disparados = [valor for frag, valor in _TETO_FRAGMENTOS_M9A
                         if any(frag in j for j in justificativa)]
    return {
        "gatilhos_aplicados": gatilhos,
        "redutores_aplicados": redutores,
        "piso_aplicado": max(pisos_disparados) if pisos_disparados else None,
        "teto_aplicado": min(tetos_disparados) if tetos_disparados else None,
    }
