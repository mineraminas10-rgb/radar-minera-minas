"""
Módulo 8 — derivação das 12 respostas do checklist editorial (Checklist
Completo de Enriquecimento e Pré-Release, seção "Matriz de fechamento
jornalístico" — as mesmas 12 perguntas valem para todos os módulos, já
semeadas em `checklist_perguntas` no banco).

Este arquivo só decide qual resposta ('confirmado' | 'nao_localizado' |
'nao_aplicavel' | 'requer_apuracao_humana') cabe pra cada uma das 12
perguntas, a partir do que o coletor M8 já extraiu. É lógica pura, sem
tocar banco — dá pra testar sem Supabase (ver test_checklist_editorial.py).

IMPORTANTE — isto é interpretação minha, não algo que o checklist crava
byte a byte (ele é genérico, vale pra 9 módulos diferentes). Documentei o
raciocínio de cada pergunta abaixo; se a Rapha quiser outro critério é só
ajustar aqui, o resto do coletor não muda.

Convenção das 4 respostas (mesmo texto do checklist, seção "Como usar"):
  - 'confirmado'            -> achamos e temos evidência (equivale ao "Sim"
                                do checklist; o enum do banco usa esse nome).
  - 'nao_localizado'        -> procuramos no texto e não achamos.
  - 'nao_aplicavel'         -> a pergunta não se aplica a este tipo de evento.
  - 'requer_apuracao_humana' -> este coletor (primeira versão) ainda não
                                tenta responder essa pergunta sozinho (ex.:
                                contraditório, próximo marco) — não é o
                                mesmo que "não localizado", que implica que
                                já foi procurado.
"""
from typing import Optional
# Valores editoriais: lidos da carta (cartas/base/*.json); o valor escrito abaixo é o padrão do código,
# usado só com RADAR_CARTAS_ORIGEM=codigo. Ver coletores/comum/cartas_config.py.
import os as _os_cartas
import sys as _sys_cartas
_COMUM_CARTAS = _os_cartas.path.join(_os_cartas.path.dirname(_os_cartas.path.abspath(__file__)), "..", "comum")
if _COMUM_CARTAS not in _sys_cartas.path:
    _sys_cartas.path.insert(0, _COMUM_CARTAS)
import cartas_config  # noqa: E402


RESPOSTA_CONFIRMADO = "confirmado"
RESPOSTA_NAO_LOCALIZADO = "nao_localizado"
RESPOSTA_NAO_APLICAVEL = "nao_aplicavel"
RESPOSTA_REQUER_APURACAO = "requer_apuracao_humana"


def derivar_checklist_m8(
    extracao_falhou: bool,
    faixa_vinculo: str,
    empresa_citada: Optional[str] = None,
    local_descrito: Optional[str] = None,
    municipio: Optional[str] = None,
    data_hora_ocorrencia: Optional[str] = None,
    volume_quantidade: Optional[float] = None,
    descricao_literal: Optional[str] = None,
    modalidade: Optional[str] = None,
    score_gravidade_calculado: bool = False,
    teve_antecedentes: bool = False,
) -> dict:
    """Retorna {numero_pergunta (1-12): resposta}. Ver checklist_perguntas
    no banco para o texto exato de cada pergunta."""

    if extracao_falhou:
        # carta §16 / checklist "Falha de download, OCR, busca ou IA nunca
        # autoriza... transformar ausência de achado em inexistência" —
        # documento não abriu, então quase tudo fica pra apuração humana,
        # não "não localizado" (não chegamos nem a procurar no texto).
        return {n: RESPOSTA_REQUER_APURACAO for n in range(1, 13)}

    respostas = {}

    # 1. O que aconteceu agora? — o próprio comunicado é o fato novo.
    respostas[1] = RESPOSTA_CONFIRMADO

    # 2. Quem está envolvido?
    respostas[2] = RESPOSTA_CONFIRMADO if empresa_citada else RESPOSTA_NAO_LOCALIZADO

    # 3. Onde aconteceu?
    respostas[3] = RESPOSTA_CONFIRMADO if (local_descrito or municipio) else RESPOSTA_NAO_LOCALIZADO

    # 4. Quando aconteceu?
    respostas[4] = RESPOSTA_CONFIRMADO if data_hora_ocorrencia else RESPOSTA_NAO_LOCALIZADO

    # 5. Qual é a dimensão do fato? (volume/quantidade — carta §6 grupo Evento)
    respostas[5] = RESPOSTA_CONFIRMADO if volume_quantidade is not None else RESPOSTA_NAO_LOCALIZADO

    # 6. Qual foi a conduta, causa ou objeto?
    respostas[6] = RESPOSTA_CONFIRMADO if (descricao_literal or modalidade) else RESPOSTA_NAO_LOCALIZADO

    # 7. Qual foi a consequência ambiental, social, operacional ou econômica?
    #    Só calculamos isso de verdade quando o vínculo já foi confirmado/
    #    aprovado e o score de gravidade rodou (carta §9). Se o caso foi
    #    descartado por não ser minerário, a pergunta não se aplica a ESTE
    #    módulo (o M8 só mede consequência de acidente minerário).
    if faixa_vinculo == "descartado":
        respostas[7] = RESPOSTA_NAO_APLICAVEL
    elif score_gravidade_calculado:
        respostas[7] = RESPOSTA_CONFIRMADO
    else:
        respostas[7] = RESPOSTA_REQUER_APURACAO

    # 8. O que foi determinado ou autorizado? — M8 é um comunicado de
    #    ocorrência, não uma decisão administrativa (isso é M1/M3/M7).
    #    Não aplicável por natureza do módulo.
    respostas[8] = RESPOSTA_NAO_APLICAVEL

    # 9. Qual é a situação processual? — mesma razão da 8: comunicado de
    #    acidente não abre processo por si só neste coletor (cruzar com
    #    M3/autos de infração é um passo futuro, não implementado aqui).
    respostas[9] = RESPOSTA_NAO_APLICAVEL

    # 10. O que acontece agora (prazo e próximo marco)? — este coletor não
    #     calcula prazo/próximo marco pra acidentes; fica sempre para a
    #     revisão humana decidir o encaminhamento.
    respostas[10] = RESPOSTA_REQUER_APURACAO

    # 11. Qual é o histórico relevante? — depende de eventos_relacionados
    #     (antecedentes por empresa/mina) terem sido encontrados.
    respostas[11] = RESPOSTA_CONFIRMADO if teve_antecedentes else RESPOSTA_NAO_LOCALIZADO

    # 12. O que dizem empresa, órgão e terceiros? — este coletor não faz
    #     busca de contraditório (etapa separada, carta não descreve isso
    #     pro M8) — sempre pendente de apuração, nunca "não localizado".
    respostas[12] = RESPOSTA_REQUER_APURACAO

    return respostas


# Limiares documentados de 28/09/2026 (achado da auditoria: events.grau_completude
# já existia no schema desde antes, mas nenhum coletor o preenchia). Cobertura
# = proporção de respostas 'confirmado' sobre as 12 perguntas — NUNCA a
# partir do tamanho do texto (regra explícita da Rapha, 28/09/2026). Mesmos
# limiares usados em coletores/m9a_movimentacoes/checklist_editorial.py.
LIMIAR_GRAU_ALTA = 0.75   # >= 9/12 confirmadas
LIMIAR_GRAU_ALTA = cartas_config.valor("acidentes-ambientais", "modulos.M8.checklist.limiar_grau_alta", LIMIAR_GRAU_ALTA)
LIMIAR_GRAU_MEDIA = 0.40  # >= 5/12 confirmadas
LIMIAR_GRAU_MEDIA = cartas_config.valor("acidentes-ambientais", "modulos.M8.checklist.limiar_grau_media", LIMIAR_GRAU_MEDIA)


def calcular_grau_completude(respostas: dict) -> str:
    """Retorna 'Alta' | 'Media' | 'Baixa' (mesmos valores do enum
    grau_completude do banco) a partir da proporção de respostas
    'confirmado' entre as 12 perguntas do checklist — mesma convenção de
    denominador (12, não só as aplicáveis) já usada hoje no painel
    ("Atende N de 12 pontos")."""
    if not respostas:
        return "Baixa"
    confirmadas = sum(1 for r in respostas.values() if r == RESPOSTA_CONFIRMADO)
    proporcao = confirmadas / 12
    if proporcao >= LIMIAR_GRAU_ALTA:
        return "Alta"
    if proporcao >= LIMIAR_GRAU_MEDIA:
        return "Media"
    return "Baixa"
