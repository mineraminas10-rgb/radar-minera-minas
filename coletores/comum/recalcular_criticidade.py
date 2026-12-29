"""
Recálculo automático da criticidade M9A: provisórios/pendentes e eventos sem criticidade ou anteriores à CRIT-V1.3.

Quando entra evidência estruturada (linhas em `evidencias`) e/ou o tipo oficial do SCM
(`evidencias.campo_sustentado = 'descricao_tipo_evento'`), o evento é reclassificado pela MESMA régua e a nova linha de
score é gravada como nova versão (gravar_criticidade): a linha anterior é preservada (vigente=false), nada é apagado.

- Sem tipo oficial: continua classificado pelo texto livre curado, `provisoria=true` (nunca selecionável).
- Com tipo oficial: classifica pelo tipo SCM (como o coletor), `provisoria=false`, origem `tipo_oficial`.
- Cada evento é reclassificado na versão em que nasceu: o acervo segue na CRIT-V1.3 e só evento criado com a versão
  vigente usa a vigente (criticidade.parametros_do_evento).
- Com mais de um tipo oficial no evento (caso consolidado), vale o MELHOR ato (maior nível; empate: mais reforços).

Este módulo NÃO é agendado nem chamado por nenhum cron; é uma função/CLI de uso manual ou de um coletor. Nenhuma IA.
O M8 se recalcula quando o comunicado é reprocessado pelo próprio coletor M8 (que já grava a criticidade a cada leitura).
"""
import os
import sys
from datetime import date, datetime
from typing import Callable, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import criticidade as c
import criticidade_db as db
import simular_criticidade as sim

CAMPO_TIPO_OFICIAL = "descricao_tipo_evento"


def _ativas(evidencias: List[dict]) -> List[dict]:
    return [e for e in evidencias if not e.get("superseded")]


def _primeiro(evidencias: List[dict], campo: str) -> Optional[str]:
    return next((e.get("trecho_literal") for e in evidencias if e.get("campo_sustentado") == campo and e.get("trecho_literal")), None)


def reclassificar_m9a(evento: dict, evidencias: List[dict], par: dict, referencia: date) -> c.ResultadoCriticidade:
    """`evento`: linha de `events` (id_evento, empresa, data_evento, tipo_evento, decisao, atividade, palavras_chave,
    titulo_fato, impacto_dimensionado, municipio). `evidencias`: linhas de `evidencias` do evento."""
    ev = _ativas(evidencias)
    tipos = [e["trecho_literal"] for e in ev if e.get("campo_sustentado") == CAMPO_TIPO_OFICIAL and e.get("trecho_literal")]
    row = dict(evento)
    row["nev"] = len(ev)
    row["titular_scm"] = _primeiro(ev, "titular")
    row["subst_scm"] = _primeiro(ev, "substancia")
    row["area_scm"] = _primeiro(ev, "area_ha")
    # a data do ato é a do próprio evento (validada na curadoria); o SCM pode trazer várias datas sem par com o tipo
    row["dt_scm"] = evento.get("data_evento")
    if not tipos:
        row["tipo_scm"] = None
        return c.classificar_m9a(sim.entrada_m9a(row), par, referencia)
    melhor = None
    melhor_chave = None
    for tipo in tipos:
        r = c.classificar_m9a(sim.entrada_m9a(dict(row, tipo_scm=tipo)), par, referencia)
        chave = (par["niveis"].index(r.nivel) if r.nivel in par["niveis"] else -1, r.pontuacao,
                 -(r.idade_dias if r.idade_dias is not None else 10 ** 9))
        if melhor is None or chave > melhor_chave:
            melhor, melhor_chave = r, chave
    return melhor


class FonteSupabase:
    """Leitura mínima no banco (somente SELECT). A gravação vai por criticidade_db.gravar_criticidade."""

    def __init__(self, sb):
        self.sb = sb

    def pendentes(self) -> List[dict]:
        linhas = []
        inicio = 0
        while True:
            pagina = (self.sb.table("event_scores").select("event_id,componentes,versao_score,created_at")
                      .eq("vigente", True).like("versao_score", "CRIT-%")
                      .range(inicio, inicio + 999).execute().data or [])
            linhas.extend(pagina)
            if len(pagina) < 1000:
                break
            inicio += 1000
        out = []
        for l in linhas:
            comp = l.get("componentes") or {}
            # nota feita pela régua de uma carteira só é refeita por ela, nunca com os parâmetros de arquivo
            if comp.get("modulo") != "M9A" or l.get("versao_score") not in (*c.ANTERIORES_AO_ACERVO, *c.VERSOES_DE_ARQUIVO):
                continue
            versao_antiga = l.get("versao_score") in c.ANTERIORES_AO_ACERVO
            pendente = (comp.get("provisoria") or str(comp.get("criticidade", "")).startswith("POTENCIAL_")
                        or comp.get("evidencia_suficiente") is False)
            if versao_antiga or pendente:
                out.append({"event_id": l["event_id"], "versao_score": l.get("versao_score"),
                            **({"nota_de": l["created_at"]} if l.get("created_at") else {})})
        # M9A que NUNCA teve criticidade vigente (o índice antigo de event_scores a recusava; corrigido em 14/12/2026)
        com_crit = {l["event_id"] for l in linhas}
        vistos = {o["event_id"] for o in out}
        inicio = 0
        while True:
            pagina = (self.sb.table("events").select("id").eq("modulo", "M9A_anm_movimentacoes")
                      .range(inicio, inicio + 999).execute().data or [])
            for e in pagina:
                if e["id"] not in com_crit and e["id"] not in vistos:
                    out.append({"event_id": e["id"]})
            if len(pagina) < 1000:
                break
            inicio += 1000
        return out

    def evento(self, event_id: str) -> dict:
        r = (self.sb.table("events").select("id,id_evento,empresa,empresa_id,municipio,data_evento,tipo_evento,decisao,atividade,"
                                           "palavras_chave,titulo_fato,impacto_dimensionado")
             .eq("id", event_id).execute().data or [])
        return r[0] if r else {}

    def evidencias(self, event_id: str) -> List[dict]:
        return (self.sb.table("evidencias").select("campo_sustentado,trecho_literal,superseded,created_at")
                .eq("event_id", event_id).execute().data or [])


def _chegou_evidencia(evidencias: List[dict], desde: str) -> bool:
    quando = datetime.fromisoformat(str(desde).replace("Z", "+00:00"))
    return any(e.get("created_at") and datetime.fromisoformat(str(e["created_at"]).replace("Z", "+00:00")) > quando
               for e in _ativas(evidencias))


def recalcular_pendentes(sb, par: Optional[dict] = None, hoje: Optional[date] = None, fonte=None,
                         gravar: Callable = db.gravar_criticidade, limite: Optional[int] = None,
                         so_com_evidencia_nova: bool = True) -> Dict[str, object]:
    """Reclassifica os M9A provisórios/pendentes que receberam evidência depois da nota vigente; sem evidência nova a nota
    fica como está (o tempo passar não é fato novo). `so_com_evidencia_nova=False` é o recálculo manual, pedido por alguém. Devolve um resumo; idempotente (resultado igual = 'inalterado')."""
    par = par or c.carregar_parametros()
    referencia = hoje or date.today()
    fonte = fonte or FonteSupabase(sb)
    resumo = {"examinados": 0, "gravados": 0, "inalterados": 0, "erros": 0, "mudancas": []}
    for item in fonte.pendentes()[: limite or None]:
        resumo["examinados"] += 1
        try:
            evidencias = fonte.evidencias(item["event_id"])
            if so_com_evidencia_nova and item.get("nota_de") and not _chegou_evidencia(evidencias, item["nota_de"]):
                resumo["inalterados"] += 1
                continue
            ev = fonte.evento(item["event_id"])
            res = reclassificar_m9a(ev, evidencias,
                                    c.parametros_do_evento(item.get("versao_score"), par), referencia)
            r = gravar(sb, item["event_id"], res, empresa_id=ev.get("empresa_id"))
            resumo["gravados" if r == "gravado" else "inalterados"] += 1
            if r == "gravado":
                resumo["mudancas"].append({"id_evento": ev.get("id_evento"), "criticidade": res.nivel, "provisoria": res.provisoria})
        except Exception as exc:  # um evento com erro não impede os demais
            resumo["erros"] += 1
            resumo.setdefault("erros_detalhe", []).append(f"{item.get('event_id')}: {exc}")
    return resumo


def main():
    """Backfill manual do acervo até a CRIT-V1.3, sem coleta, IA ou alteração de status editorial."""
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Recalcula scores M9A CRIT-V1.3 para registros existentes.")
    parser.add_argument("--limite", type=int, default=None, help="limite opcional para execução em lotes")
    parser.add_argument("--hoje", help="data de referência ISO (padrão: hoje)")
    args = parser.parse_args()
    diretorio_m9a = str(Path(__file__).resolve().parents[1] / "m9a_movimentacoes")
    if diretorio_m9a not in sys.path:
        sys.path.insert(0, diretorio_m9a)
    import db_writer

    referencia = date.fromisoformat(args.hoje) if args.hoje else date.today()
    resultado = recalcular_pendentes(db_writer.get_client(), hoje=referencia, limite=args.limite, so_com_evidencia_nova=False)
    print({k: v for k, v in resultado.items() if k != "mudancas"})
    if resultado.get("erros"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
