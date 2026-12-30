"""
Gravação da criticidade no banco como NOVA VERSÃO de score (event_scores.versao_score = 'CRIT-V1.4').

Não existe segunda arquitetura: reaproveita event_scores. A linha antiga (SCORE-M9A-V0.2 / SCORE-M8-V1.0 /
notas manuais) NÃO é apagada nem alterada; apenas deixa de ser a vigente (vigente=false) — o índice único
uq_event_scores_vigente (event_id, estagio) WHERE vigente permite uma só vigente por estágio. A prioridade A-D
da linha nova é DERIVADA da criticidade (CRITICO=A, ALTA=B, MEDIA=C, BAIXA/ROTINA=D); NAO_AVALIAVEL e os estados
POTENCIAL_*_PENDENTE_EVIDENCIA ficam com prioridade nula (sem prioridade definitiva).

Reclassificação automática: gravar_criticidade compara a nova classificação com a vigente (nível, objeto, fase,
motivos, provisória, suficiência de evidência). Quando a evidência/tipo oficial entra e o resultado muda, a linha
antiga é preservada (vigente=false) e a nova passa a vigente; o histórico nunca é apagado.

Troca de versão da régua não mexe no acervo: evento M9A só é regravado na versão em que nasceu (o chamador
reclassifica com criticidade.parametros_do_evento), e no M8, cuja regra é a mesma desde a V1.3, resultado igual não gera
linha nova. Nota feita com a régua de uma carteira, ou em versão que este código não conhece, só é refeita na própria
versão, e a régua de uma carteira nunca refaz nota de outra versão, em nenhum módulo.
"""
import re
from typing import Optional

import regra_execucao
from criticidade import ANTERIORES_AO_ACERVO, VERSAO_ACERVO, VERSOES_DE_ARQUIVO, ResultadoCriticidade


MARCA_REAVALIACAO = "reavaliacao_pos_ia"      # em componentes: nota final escrita pela reavaliação (reavaliacao_pos_ia.py)


def estagio_da_classificacao(res: ResultadoCriticidade) -> str:
    """Só marca como final quando a classificação é avaliável e consolidada pela evidência. Na régua de contexto, zero por
    não saber a causa nem a consequência é zero preliminar: a relevância não foi demonstrada, nem afastada."""
    if (res.contexto or {}).get("resultado") in ("indeterminado", "a_apurar"):
        return "preliminar"
    return "final" if (res.avaliavel and res.evidencia_suficiente and not res.provisoria
                       and not res.nivel_potencial) else "preliminar"


def linha_score(event_id: str, res: ResultadoCriticidade, empresa_id: Optional[str] = None,
                estagio: Optional[str] = None) -> dict:
    estagio = estagio or estagio_da_classificacao(res)
    return {
        "event_id": event_id,
        "score_bruto": res.pontuacao,
        "score_normalizado": res.pontuacao,
        "versao_score": res.versao_regra,
        "prioridade": res.prioridade,
        "componentes": res.como_componentes(),
        "justificativa_score": res.resumo_motivos(),
        "gatilhos_aplicados": {r: 1 for r in res.reforcos},
        "redutores_aplicados": {},
        "piso_aplicado": None,
        "teto_aplicado": None,
        "vigente": True,
        "estagio": estagio,
        "empresa_id": empresa_id,
        # qual regra cadastrada deu esta nota; fora da rodada por regras não acrescenta nada
        **regra_execucao.campos_da_regra(),
    }


def _sem_dias(motivos) -> list:
    """O motivo "idade_739d_acima_de_365d_desce_de_ALTA" traz a idade do dia: amanhã seria outro texto para a mesma
    classificação. O limite ultrapassado continua na comparação; só a contagem de dias sai."""
    return [re.sub(r"^idade_\d+d_", "idade_", str(m)) for m in motivos or []]


def _mesma_classificacao(comp: Optional[dict], res: ResultadoCriticidade, comparar_versao: bool = True) -> bool:
    """Reexecutar o coletor com o mesmo resultado não deve empilhar linhas idênticas no histórico (a idade em
    dias muda todo dia, por isso não entra na comparação)."""
    if not comp:
        return False
    return (comp.get("criticidade") == res.nivel and comp.get("objeto") == res.objeto and comp.get("fase") == res.fase
            and _sem_dias(comp.get("motivos")) == _sem_dias(res.motivos) and (not comparar_versao or comp.get("versao_parametros") == res.versao_parametros)
            and bool(comp.get("provisoria")) == bool(res.provisoria)
            and comp.get("evidencia_suficiente", True) == res.evidencia_suficiente
            and comp.get("nivel_potencial") == res.nivel_potencial
            and comp.get("pontuacao") == res.pontuacao
            and comp.get("score_incidente") == res.score_incidente
            and comp.get("bonus_empresa") == res.bonus_empresa)


def gravar_criticidade(sb, event_id: str, res: ResultadoCriticidade, empresa_id: Optional[str] = None,
                       estagio: Optional[str] = None) -> str:
    """Devolve 'gravado', 'inalterado' ou 'preservado' (evento pontuado em outra versão da régua, que não é refeita)."""
    estagio = estagio or estagio_da_classificacao(res)
    atual = (sb.table("event_scores").select("id,versao_score,componentes,estagio")
             .eq("event_id", event_id).eq("vigente", True).like("versao_score", "CRIT-%").execute().data or [])
    if (len(atual) == 1 and atual[0].get("versao_score") == res.versao_regra
            and _mesma_classificacao(atual[0].get("componentes"), res)
            and atual[0].get("estagio") == estagio):
        return "inalterado"
    # A coleta não lê os documentos que sustentaram a reavaliação: sem conclusão própria, não a desfaz.
    # (No M8 a coleta lê a mesma revisão humana que a reavaliação usou: se a pessoa voltou atrás, a nota acompanha.)
    if res.modulo == "M9A" and (res.contexto or {}).get("resultado") != "comprovado" and any((a.get("componentes") or {}).get(MARCA_REAVALIACAO) for a in atual):
        return "preservado"
    outras = [a.get("versao_score") for a in atual if a.get("versao_score") != res.versao_regra]
    sobe_para_o_acervo = res.versao_regra == VERSAO_ACERVO and all(v in ANTERIORES_AO_ACERVO for v in outras)
    if outras and res.modulo == "M9A" and not sobe_para_o_acervo:
        return "preservado"
    if outras and not all(v in (*ANTERIORES_AO_ACERVO, *VERSOES_DE_ARQUIVO) for v in (res.versao_regra, *outras)):
        return "preservado"
    if (outras and len(atual) == 1 and outras[0] not in ANTERIORES_AO_ACERVO
            and atual[0].get("estagio") == estagio
            and _mesma_classificacao(atual[0].get("componentes"), res, comparar_versao=False)):
        return "inalterado"
    if atual:
        sb.table("event_scores").update({"vigente": False}).eq("event_id", event_id).eq("vigente", True) \
            .like("versao_score", "CRIT-%").execute()
    sb.table("event_scores").insert(linha_score(event_id, res, empresa_id, estagio)).execute()
    return "gravado"
