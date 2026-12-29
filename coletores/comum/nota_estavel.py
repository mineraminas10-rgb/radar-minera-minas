"""
Nota do módulo (SCORE-M8-*, SCORE-M9A-*) igual à vigente não vira linha nova em event_scores.

A leitura diária regravava a mesma nota todos os dias: a anterior deixava de ser a vigente e uma cópia entrava no lugar
(RAD-002, 29/12/2026). Aqui só se compara o que faz a nota ser o que é; a memória de cálculo que muda sem mudar a nota
(orientações da carteira, texto da triagem) não justifica reescrever o histórico. Não lê rede e não usa IA.
"""
from __future__ import annotations

COLUNAS = ("score_bruto", "score_normalizado", "prioridade", "versao_score", "regra_evento_id", "regra_evento_versao",
           "gatilhos_aplicados", "redutores_aplicados", "piso_aplicado", "teto_aplicado", "estagio")
NUMERICAS = ("score_bruto", "score_normalizado", "piso_aplicado", "teto_aplicado")


def _valor(linha: dict, coluna: str):
    v = linha.get(coluna)
    if coluna in NUMERICAS and v is not None:
        return round(float(v), 2)
    return v or None if isinstance(v, dict) else v


def mesma_nota(vigente: dict, nova: dict) -> bool:
    return all(_valor(vigente, c) == _valor(nova, c) for c in COLUNAS)


def ja_vigente(sb, event_id: str, familia: str, nova: dict) -> bool:
    """A nota vigente da família (ex.: 'SCORE-M9A-%') já é esta?"""
    atuais = (sb.table("event_scores").select(",".join(("id", *COLUNAS))).eq("event_id", event_id).eq("vigente", True)
              .like("versao_score", familia).execute().data) or []
    return len(atuais) == 1 and mesma_nota(atuais[0], nova)
