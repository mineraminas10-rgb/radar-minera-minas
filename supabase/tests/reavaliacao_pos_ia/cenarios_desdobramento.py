"""Desdobramento comprovado num processo acompanhado pede o recálculo da nota pela MESMA fila, executor e régua da pós-IA, sem análise de
IA. Banco, migrações 20270124 e 20270125, executor e motor reais; processo e atos fictícios."""
import os
import re
import subprocess

from comum_pos_ia import AQUI, CART, EMP, EMP_B, RAIZ, conferir, consumir, novo, notas, parar, sb

# só o preparo da regra genérica (fonte, regra proposta e captura), sem repetir os cenários dela
exec(open(os.path.join(AQUI, "cenarios_generica.py"), encoding="utf-8").read().split("# -- 1, 2, 3 e 4")[0].replace("FONTE = ", "CFG['chave'] = 'dou-desdobramento'\nFONTE = ", 1))  # noqa: S102

PEND = os.path.join(RAIZ, "supabase", "migrations_pendentes")
EDITOR = "00000000-0000-0000-0000-0000000000ed"


def psql(*arquivos):
    for a in arquivos:
        subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-o", "/dev/null", "-f", a], check=True)


parar()
antes_ia = sb.um("select count(*) from public.api_execucoes")
antes_tarefas = sb.rodar("select api_execucao_id, situacao, score_resultante_id from public.reavaliacoes_pos_ia order by 1")
fila = open(os.path.join(RAIZ, "20261019_fila_regras_no_banco.sql"), encoding="utf-8").read()
for f in ("fila_ts_seguro", "fila_bloqueios_core", "fila_ia_core", "fila_item"):     # o que as migrações usam e esta réplica não tem
    sb.rodar(re.search(rf"create or replace function public\.{f}\(.*?\n(end )?\$\$;", fila, re.S).group(0), None)
sb.rodar(open(os.path.join(AQUI, "..", "regras_editoriais", "05_producao.sql"), encoding="utf-8").read().split("create function t.ev")[0], None)
sb.rodar("alter table public.fila_parametros add column if not exists versao_parametros text", None)
sb.rodar("select set_config('t.editor', 'sim', false)")
psql(os.path.join(PEND, "20270124_regras_editoriais.sql"), os.path.join(PEND, "20270125_acompanhamento_processos.sql"))
conferir("instalar não cria tarefa nem muda as que já existiam", sb.rodar("select api_execucao_id, situacao, score_resultante_id from public.reavaliacoes_pos_ia order by 1") == antes_tarefas)
sb.rodar("select set_config('t.uid', %s, false)", (EDITOR,))
CFG = {"exclusividade": {"sem_diferencial": "so_avisar", "busca_vale_dias": 7}, "situacao": {"dias": 7, "movimentacao_recente_dias": 15, "prazo_relevante_dias": 30, "dias_sensivel": {"CRITICO": 1, "ALTA": 2, "demais": 3}},
       "acompanhamento": {"ativo": True, "piloto": True, "iniciar": "sugerir", "sinais": ["liminar"], "criterios": {"criticidades": ["CRITICO"], "prioridades": ["alta"], "riscos": ["contamina"], "nota": 60}, "leitura_dias": 1,
                          "intervalo_dias": {"nota_a": 1, "nota_b": 2, "demais": 5}, "movimentacao": {"janela_dias": 30, "alta": 1, "media": 3}, "rever_sem_movimento_dias": 180}}
sb.rodar("insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config) values (%s, %s, 1, 'previa', %s)", (EMP, CART, CFG))


def acompanhar(ev, numero):
    sb.rodar("select public.acompanhamento_incluir(%s, 'TJMG', %s)", (ev, numero))
    return sb.um("select id from public.processos_acompanhados where event_id = %s", ev)


def ato(proc, **campos):
    return sb.rodar("select public.acompanhamento_ato(%s, %s) as r", (proc, {"tipo": "decisao", "data": HOJE.isoformat(), "texto": "decisão registrada nos autos", "url": "https://autos.br/1", "fonte": "autos", "provisorio": True, **campos}))[0]["r"]


def tarefas(ev):
    return sb.rodar("select * from public.reavaliacoes_pos_ia where event_id = %s order by criada_em", (ev,))


ev = capturar("d1", ZERO)
sb.rodar("update public.events set pre_release = 'Texto do editor' where id = %s", (ev,))
inicial = notas(ev)[0]
p = acompanhar(ev, "5000001-11.2026.8.13.0000")
ato(p, fonte="imprensa")
conferir("imprensa não pede recálculo", tarefas(ev) == [])
ato(p)
t = tarefas(ev)
conferir("desdobramento nos autos abre uma tarefa, sem análise de IA", len(t) == 1 and t[0]["situacao"] == "pendente" and t[0]["origem"] == "desdobramento" and t[0]["execucao_ref"] is None, t)
conferir("tarefa de outra empresa não é entregue", consumir(EMP_B, HOJE) == {})
consumir(hoje=HOJE)
conferir("decisão registrada sem prova de impacto: nota fica e a pendência aparece", tarefas(ev)[0]["situacao"] == "aguardando_evidencia" and [n["id"] for n in notas(ev)] == [inicial["id"]], tarefas(ev))
capturar("d1", "Rompimento da barragem em Minas Gerais: houve contaminação de rio e morte de trabalhadores na mineração.")
r = ato(p, tipo="julgamento", texto="julgamento registrado nos autos")
consumir(hoje=HOJE)
nova = notas(ev)[0]
conferir("com a prova, a régua da carteira recalcula e a nota anterior fica guardada", tarefas(ev)[0]["situacao"] == "recalculado" and nova["score_normalizado"] > inicial["score_normalizado"] and nova["versao_score"] == "REGRA-dou-desdobramento-v1" and len(notas(ev, False)) == 2, tarefas(ev))
conferir("texto e status do caso não mudam", sb.rodar("select pre_release, status_editorial::text as s from public.events where id = %s", (ev,))[0] == {"pre_release": "Texto do editor", "s": "em_apuracao"})
z = r["reavaliacoes"]
conferir("os dois atos ficaram na mesma reavaliação aberta", len(z) == 1 and len(z[0]["atos"]) == 2, z)
r = sb.rodar("select public.acompanhamento_reavaliar(%s, 'texto revisto com a decisão nova') as r", (z[0]["id"],))[0]["r"]["reavaliacoes"][0]
conferir("ao concluir, o dossiê registra que a nota foi revista", r["resultado"] == "nota_revista" and r["recalculo"] == "recalculado", r)
ato(p, tipo="recurso", texto="recurso registrado nos autos", provisorio=False)
consumir(hoje=HOJE)
conferir("desdobramento seguinte abre outra tarefa e não repete a nota igual", [x["situacao"] for x in tarefas(ev)] == ["recalculado", "sem_alteracao"] and len(notas(ev, False)) == 2, tarefas(ev))

ev = capturar("d2", "Contaminação de rio pela mineração em Minas Gerais.")
sb.rodar("update public.event_scores set score_relevancia = 77 where event_id = %s", (ev,))
ato(acompanhar(ev, "5000002-22.2026.8.13.0000"))
conferir("nota dada por uma pessoa: só reavaliação editorial, sem recálculo", tarefas(ev) == [] and sb.um("select count(*) from public.reavaliacoes_acompanhamento where event_id = %s and tarefa_id is null", ev) == 1)
ev = capturar("d3", "Contaminação de rio pela mineração em Minas Gerais.")
sb.rodar("update public.events set status_editorial = 'publicado' where id = %s", (ev,))
ato(acompanhar(ev, "5000003-33.2026.8.13.0000"))
conferir("caso publicado: a nota não é recalculada, a reavaliação editorial abre", tarefas(ev) == [] and sb.um("select count(*) from public.reavaliacoes_acompanhamento where event_id = %s", ev) == 1)
conferir("nenhuma chamada de IA foi criada", sb.um("select count(*) from public.api_execucoes") == sb.um("select count(*) from public.api_execucoes where operacao = 'analise_editorial'") and sb.um("select count(distinct execucao_ref) from public.reavaliacoes_pos_ia where origem = 'desdobramento'") == 0)
