"""
Ponte entre os atos consolidados do M9A (consolidacao.Ato) e a régua de criticidade comum (CRIT-V1.4).

Um CASO pode agrupar vários atos do mesmo processo/instrumento. A criticidade do caso é a do seu MELHOR ato
(maior nível; empate: maior pontuação de reforços; empate: ato mais recente). Cada ato é classificado pelo
tipo oficial do dicionário SCM (DSEvento), nunca pela narrativa livre do ato.
"""
import os
import sys
from datetime import date
from typing import List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import contexto
import criticidade as crit
import relevancia


def _entrada(ato, n_municipios: int, cruzamento: Optional[dict] = None, outros_documentos: Optional[list] = None) -> dict:
    return {
        "tipo_scm": ato.descricao, "data_ato": ato.data_evento, "titular": ato.empresa,
        "substancia": ato.substancia, "area_ha": ato.area_ha, "n_municipios": n_municipios,
        # o ato vem de um registro oficial do SCM (microdados da ANM): essa é a evidência oficial do caso
        "tem_evidencia": True,
        "documentos": [{"texto": t, "origem": o} for t, o in ((ato.texto_narrativo, "texto do ato (SCM/ANM)"), (ato.descricao, "tipo do ato (SCM/ANM)")) if t]
        + list(outros_documentos or []),
        "cruzamento": cruzamento,
    }


def _o_que_consultar(r: crit.ResultadoCriticidade, par: dict) -> tuple:
    """(mapa, outros documentos). Só consulta quando a resposta pode mudar algo: ato que a régua avalia e ainda dentro da validade."""
    if r.objeto == "rotina" or r.idade_dias is None or r.idade_dias > max(par["m9a"]["atualidade_dias"].values()):
        return False, False
    pela_relevancia = relevancia.aplica(par["m9a"].get("relevancia"), r.objeto, r.fase, r.empresa_grande_porte)
    ctx = par["m9a"].get("contexto")
    return (pela_relevancia or bool(contexto.relacoes_do_mapa(ctx, r.objeto, r.fase, r.empresa_grande_porte)),
            pela_relevancia or contexto.aplica(ctx, r.objeto))


def _ordem(r: crit.ResultadoCriticidade, niveis: List[str]) -> float:
    """Indício a apurar não tem nível: fica acima de BAIXA, para um ato de rotina do mesmo caso não o esconder, e abaixo de MEDIA."""
    if r.nivel in niveis:
        return niveis.index(r.nivel)
    return niveis.index("BAIXA") + 0.5 if (r.contexto or {}).get("entra_na_fila") else -1


def criticidade_do_caso(atos: List, par: dict, referencia: date, cruzador=None, documentos=None) -> crit.ResultadoCriticidade:
    """`cruzador`: cruzamento_geografico.Cruzador, quando a régua da carteira pede impacto potencial por localização.
    `documentos`: função processo -> trechos já guardados de outros documentos do mesmo processo (documentos_processo)."""
    # um ato pode trazer vários municípios no mesmo campo ("Paracatu; Vazante")
    n_mun = len({m.strip() for a in atos for m in str(a.municipio or "").split(";") if m.strip()})
    melhor = None
    melhor_chave = None
    for ato in atos:
        r = crit.classificar_m9a(_entrada(ato, n_mun), par, referencia)
        mapa, outros = _o_que_consultar(r, par)
        if (mapa and cruzador) or (outros and documentos):
            r = crit.classificar_m9a(_entrada(ato, n_mun, cruzador.cruzar([ato.processo]) if mapa and cruzador else None,
                                              documentos(ato.processo) if outros and documentos else None), par, referencia)
        chave = (_ordem(r, par["niveis"]), r.pontuacao, -(r.idade_dias if r.idade_dias is not None else 10 ** 9))
        if melhor is None or chave > melhor_chave:
            melhor, melhor_chave = r, chave
    return melhor


def data_mais_recente(atos: List) -> str:
    return max((str(a.data_evento) for a in atos), default="")


def janela_data_minima(par: dict, referencia: date, janela_dias: Optional[int]) -> Optional[str]:
    """Data mínima (AAAA-MM-DD) dos eventos que valem a leitura nesta rodada. `janela_dias` None = usa o
    parâmetro versionado m9a.janela_leitura_dias; 0 = sem filtro de data."""
    dias = par["m9a"]["janela_leitura_dias"] if janela_dias is None else janela_dias
    if not dias:
        return None
    from datetime import timedelta
    return (referencia - timedelta(days=dias)).isoformat()
