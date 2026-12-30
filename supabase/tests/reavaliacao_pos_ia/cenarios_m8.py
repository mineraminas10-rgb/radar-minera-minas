"""M8 com a regra cadastrada da carteira 2 (versão 3, régua CRIT-V2.0): gravação do coletor real, revisão humana e executor.
Comunicados inventados."""
import json
import os
import sys
import tempfile
from datetime import date, timedelta
from types import SimpleNamespace

from comum_pos_ia import CART, EMP, RAIZ, conferir, consumir, fonte, ia, notas, novo, parar, regra, sb, tarefa

import gerar_sementes_regras
import regras_config

HOJE = date.today()


def semente(arquivo, chave):
    with open(os.path.join(RAIZ, "cartas", "regras", arquivo), encoding="utf-8") as f:
        return next(r for r in json.load(f)["regras"] if (r.get("chave") or r["config"]["chave"]) == chave)


S = semente("minera-minas-20261229-impacto-comprovado.json", "acidentes-semad")
CFG = gerar_sementes_regras.configuracao(S)
FONTE = fonte("https://meioambiente.mg.gov.br/comunicados")
REGRA = regra(CFG, FONTE, S["tipo_evento"], versao=3)
F = semente("minera-minas.json", "descoberta-p1-p12")
r = regras_config.Regra(id=REGRA, versao=3, nome="M8", tipo_evento=S["tipo_evento"], config=CFG, empresa={"id": EMP}, carteira={"id": CART}, fonte={})
f = regras_config.Regra(id="f", versao=1, nome="F", tipo_evento=F["tipo_evento"], config=gerar_sementes_regras.configuracao(F), empresa={"id": EMP}, carteira={"id": CART}, fonte={})
pasta = tempfile.mkdtemp()
regras_config.materializar(r, [r, f], pasta)
os.environ.update(RADAR_CARTAS_DIR=pasta, RADAR_REGRA_ID=REGRA, RADAR_REGRA_VERSAO="3", SUPABASE_URL="http://nada", SUPABASE_SERVICE_ROLE_KEY="nada")
sys.path.insert(0, os.path.join(RAIZ, "coletores", "m8_acidentes"))
os.chdir(os.path.join(RAIZ, "coletores", "m8_acidentes"))
import db_writer  # noqa: E402
import main as coletor  # noqa: E402

n = 0


def gravar_nota(ev, faixa="confirmado"):
    item = SimpleNamespace(titulo_fonte="Comunicado " + (HOJE - timedelta(days=3)).strftime("%d/%m/%Y"), data_publicada=None, protocolo="P")
    sinais = SimpleNamespace(atingiu_ou_pode_atingir_curso_dagua=True, rejeito_ou_produto_perigoso_ou_volume_significativo=False, risco_estrutural_ou_interrupcao_abastecimento=False,
                             vitimas_evacuacao_bloqueio_ou_risco_comunidade=False, ultrapassou_limites_operacao=False, possiveis=[])
    return coletor._gravar_criticidade_m8(sb, ev, item, EMP, "processado", faixa, sinais, 6, hoje=HOJE)


def comunicado(faixa="confirmado"):
    global n
    n += 1
    ex = novo("execucoes", id_execucao=f"M8-{n}", inicio=HOJE.isoformat(), empresa_id=EMP, carteira_id=CART)["id"]
    ev, _ = db_writer.upsert_evento(sb, f"m8-{n}", {"titulo_fato": f"Vazamento {n}", "tipo_evento": "comunicado_acidente_ambiental", "data_evento": (HOJE - timedelta(days=3)).isoformat(), "status_editorial": "em_apuracao"},
                                    ex, empresa_id=EMP, fonte_id=FONTE)
    doc = db_writer.gravar_documento(sb, ev, f"https://meioambiente.mg.gov.br/doc/{n}", f"h{n}", empresa_id=EMP)
    db_writer.upsert_m8_detalhe(sb, ev, f"{n}", 2026, {"faixa_vinculo": faixa, "status_processamento": "processado", "score_gravidade": 6, "hash_documento": f"h{n}",
                                                       "data_hora_ocorrencia": (HOJE - timedelta(days=3)).isoformat()}, empresa_id=EMP)
    db_writer.gravar_evidencias_campo(sb, ev, doc, [{"campo": "gravidade", "trecho_literal": "o rejeito atingiu o córrego"}], empresa_id=EMP)
    regra_ = db_writer.buscar_regra_evento(sb, FONTE, "x")
    db_writer.gravar_score(sb, ev, 6, "C", {"faixa": faixa}, empresa_id=EMP, score_normalizado=54, regra_evento_id=regra_["id"], regra_evento_versao=regra_["versao"])
    gravar_nota(ev, faixa)
    return ev


def revisar(ev, campo, decisao="confirmado"):
    novo("revisoes_humanas_criticidade", empresa_id=EMP, event_id=ev, campo=campo, decisao=decisao, justificativa="lido no comunicado", revisor="Editora")


def crit(ev):
    return [x for x in notas(ev) if x["versao_score"].startswith("CRIT-")][0]


ev = comunicado()
inicial = crit(ev)
conferir("M8: o acidente nasce com regra e versão nas duas notas", {(x["regra_evento_id"], x["regra_evento_versao"]) for x in notas(ev)} == {(REGRA, 3)} and len(notas(ev)) == 2 and inicial["versao_score"] == "CRIT-V2.0", notas(ev))
x = ia(ev)
consumir(hoje=HOJE)
conferir("M8: palavra do comunicado e IA não confirmam consequência; a nota fica", tarefa(x)["situacao"] == "aguardando_evidencia" and crit(ev)["id"] == inicial["id"], tarefa(x))
revisar(ev, "atingiu_curso_agua", "manter_pendente")
conferir("M8: revisão que mantém a dúvida não retoma nada", tarefa(x)["situacao"] == "aguardando_evidencia")
revisar(ev, "atingiu_curso_agua")
conferir("M8: confirmação da editora retoma a mesma tarefa, sem outra IA", tarefa(x)["situacao"] == "pendente")
consumir(hoje=HOJE)
nova = crit(ev)
conferir("M8: consequência confirmada dá nota final pela CRIT-V2.0", tarefa(x)["situacao"] == "recalculado" and nova["estagio"] == "final" and nova["componentes"]["criticidade"] == "ALTA" and nova["versao_score"] == "CRIT-V2.0", (tarefa(x), nova))
conferir("M8: histórico completo, com a nota de sinais intacta", len(notas(ev, False)) == 3)
conferir("M8: a coleta seguinte chega à mesma nota e não grava outra", gravar_nota(ev) == "inalterado" and crit(ev)["id"] == nova["id"])
revisar(ev, "atingiu_curso_agua", "fora_do_escopo")
conferir("M8: se a editora volta atrás, a coleta acompanha a revisão humana", gravar_nota(ev) == "gravado" and crit(ev)["estagio"] == "preliminar")
parar()
ev = comunicado("provavel")
revisar(ev, "vitimas")
x = ia(ev)
consumir(hoje=HOJE)
conferir("M8: vínculo minerário só provável não vira nota final", tarefa(x)["situacao"] == "aguardando_evidencia" and "vínculo" in tarefa(x)["motivo"], tarefa(x))
ev = comunicado()
revisar(ev, "vitimas")
gravar_nota(ev)
x = ia(ev)


def volta_atras():
    revisar(ev, "vitimas", "fora_do_escopo")


antes = [z["id"] for z in notas(ev, False)]
sb.antes_da_rpc["reavaliacao_pos_ia_concluir"] = volta_atras
r_ = consumir(hoje=HOJE)
conferir("M8: revisão humana alterada durante o cálculo recusa o resultado", any(k.startswith("erro_") for k in r_) and [z["id"] for z in notas(ev, False)] == antes, (r_, tarefa(x)))
parar()
