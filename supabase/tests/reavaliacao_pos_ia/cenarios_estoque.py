"""Estoque mínimo e reavaliação: nota provisória, duplicata e fato sem prova não completam as dez matérias."""
from datetime import date

from comum_pos_ia import CART, EMP, conferir, ia, notas, novo, sb

MASTER = "00000000-0000-0000-0000-00000000000a"
sb.rodar("select set_config('t.uid', %s, false), set_config('t.role', 'authenticated', false)", (MASTER,))
sb.rodar("update public.events set status_editorial = 'em_apuracao' where carteira_id = %s and status_editorial in ('pronto_para_publicar','liberado_para_pre_release')", (CART,))


def pronta(nome, titulo=None, nota=70, estagio="final", comp=None, manual=None, prova=True):
    ev = novo("events", id_evento="est-" + nome, titulo_fato=titulo or nome, data_evento=date.today().isoformat(), empresa_id=EMP, carteira_id=CART, status_editorial="liberado_para_pre_release", pre_release="Texto")["id"]
    if prova:
        novo("evidencias", event_id=ev, empresa_id=EMP, trecho_literal="prova", campo_sustentado="x")
    novo("event_scores", event_id=ev, empresa_id=EMP, versao_score="REGRA-x-v1", score_normalizado=nota, prioridade="B", estagio=estagio, componentes=comp or {}, score_relevancia=manual)
    return ev


def estoque():
    r = sb.um("select public.carteira_estoque_elegivel(%s)", CART)
    return r, {p["id_evento"]: p["motivos"] for p in r["prontas"]}


for i in range(9):
    pronta(f"boa{i}")
base, _ = estoque()
conferir("estoque: nove matérias com prova contam nove de dez", (base["elegivel"], base["estoque_minimo"], base["faltam"]) == (9, 10, 1), base["motivos"])
pronta("copia", titulo="boa0"); pronta("sem-prova", prova=False)
r, m = estoque()
conferir("estoque: duplicata e matéria sem prova não completam a décima", r["elegivel"] == 9, r["motivos"])
ev = pronta("em-reavaliacao")
conferir("estoque: a décima completa quando está em ordem", estoque()[0]["elegivel"] == 10)
x = ia(ev)
for sit, motivo in (("pendente", "reavaliacao_pendente"), ("aguardando_evidencia", "aguarda_comprovacao"), ("aguardando_regra", "aguarda_vinculo_com_a_regra"), ("falha_tecnica", "reavaliacao_com_falha")):
    sb.rodar("update public.reavaliacoes_pos_ia set situacao = %s where api_execucao_id = %s", (sit, x))
    r, m = estoque()
    conferir(f"estoque: IA concluída não basta; {sit} fica fora com o motivo", r["elegivel"] == 9 and m["est-em-reavaliacao"] == [motivo], m["est-em-reavaliacao"])
for sit in ("recalculado", "sem_alteracao"):
    sb.rodar("update public.reavaliacoes_pos_ia set situacao = %s where api_execucao_id = %s", (sit, x))
    conferir(f"estoque: {sit} volta a contar", estoque()[0]["elegivel"] == 10)
ev = pronta("pessoa", manual=88)
x = ia(ev)
conferir("estoque: nota de uma pessoa vale mesmo com reavaliação aberta", estoque()[1]["est-pessoa"] == [])
pronta("provisoria", estagio="preliminar", comp={"provisoria": True})
conferir("estoque: sem exigência de nota, a carteira decide pela prova, como hoje", estoque()[1]["est-provisoria"] == [])
novo("carteira_metas", empresa_id=EMP, carteira_id=CART, versao=99, criterios_estoque={"prioridades": ["A", "B"]}, status_estoque=["liberado_para_pre_release"], vigente=True)
r, m = estoque()
conferir("estoque: carteira que exige nota não conta nota provisória", m["est-provisoria"] == ["nota_provisoria"] and m["est-pessoa"] == [], m)
conferir("medir o estoque não muda nota nem status", sb.um("select count(*) from public.events where id_evento like 'est-%%' and status_editorial='liberado_para_pre_release'") == 14)
forte = pronta("repor-forte", nota=90); fraca = pronta("repor-fraca", nota=41)
sb.rodar("update public.events set status_editorial='em_apuracao' where id in (%s,%s)", (forte, fraca))
lista = [i["id_evento"] for i in sb.um("select public.carteira_reabastecimento(%s, 200)", CART)["itens"]]
conferir("reposição segue a relevância; o tema só desempata", lista.index("est-repor-forte") < lista.index("est-repor-fraca"), lista[:8])
