"""Os doze cenários pela regra genérica, com captura, motor, executor e banco reais. A regra usada é a PROPOSTA de nota por
impacto do Diário Oficial (Minera Minas): em 30/12/2026 nenhuma regra genérica cadastrada tem critério de impacto."""
import copy
import json
import threading
from datetime import date

from comum_pos_ia import AQUI, CART, EMP, EMP_B, conferir, consumir, fonte, ia, ligar, notas, novo, parar, regra, sb, tarefa, vencer_reservas

import adaptadores
import execucao_generica as eg
import reavaliacao_pos_ia
from banco import Banco
from regras_config import Regra

HOJE = date.today()
CFG = json.load(open(f"{AQUI}/regra_proposta_dou.json", encoding="utf-8"))
CFG["novidade"]["vigiar"] = ["data", "texto"]
FONTE = fonte("https://www.in.gov.br/leiturajornal")
CARTEIRA = sb.rodar("select * from public.carteiras where id = %s", (CART,))[0]
REGRA = regra(CFG, FONTE, "dou_a_triar")
ZERO = "Ato sobre mineração em Minas Gerais, sem detalhe do ocorrido."


def _regra(id_=REGRA, cfg=CFG):
    return Regra(id=id_, versao=1, nome="DOU", tipo_evento="dou_a_triar", config=cfg, empresa={"id": EMP}, carteira=CARTEIRA,
                 fonte={"id": FONTE, "nome": "DOU", "url_base": "https://www.in.gov.br/leiturajornal"})


def capturar(chave, texto, regra_=None):
    """A gravação do coletor por regras, a partir de um registro já lido (nada é buscado na rede)."""
    r = regra_ or _regra()
    campos = {"id": chave, "titulo": "Despacho sobre mineração", "texto": texto, "tipo": "Despacho", "orgao": "MME", "data": HOJE.strftime("%d/%m/%Y"), "secao": "DO1"}
    reg = adaptadores.Registro(campos, f"https://www.in.gov.br/web/dou/-/{chave}", str(abs(hash((chave, texto)))), json.dumps(campos, ensure_ascii=False))
    ex = novo("execucoes", id_execucao=f"T-{chave}-{abs(hash(texto))}", inicio=HOJE.isoformat(), empresa_id=EMP, carteira_id=CART)["id"]
    saida = eg._aplicar(sb, r, ex, adaptadores.Captura([reg]), HOJE)
    assert not saida["erros"] and not saida["pendencias"] and saida["selecionados"] == 1, saida
    achado = sb.um("select id from public.events where id_evento = %s and empresa_id = %s", "dou-triar-" + chave, EMP)
    assert achado, chave
    return achado


def situacao(x):
    return (tarefa(x) or {}).get("situacao")


def resumo(ev):
    return [(n["score_normalizado"], n["prioridade"], n["estagio"]) for n in notas(ev)]


# -- 1, 2, 3 e 4: sobe, desce e, sem prova, fica como está
ev = capturar("a1", ZERO)
sb.rodar("update public.events set pre_release = 'Texto do editor' where id = %s", (ev,))
conferir("captura nova nasce com carteira, fonte, regra e versão", sb.rodar("select 1 from public.events where id=%s and carteira_id=%s and fonte_id=%s and regra_evento_id=%s and regra_evento_versao=1", (ev, CART, FONTE, REGRA)))
inicial = notas(ev)[0]
conferir("zero preliminar na captura", resumo(ev) == [(0, "D", "preliminar")] or inicial["score_normalizado"] <= 5, resumo(ev))
x = ia(ev)
conferir("(1) análise válida abre uma tarefa sozinha", situacao(x) == "pendente", tarefa(x))
consumir(hoje=HOJE)
conferir("(4) sem evidência de impacto: nota preservada e pendência registrada", situacao(x) == "aguardando_evidencia" and [n["id"] for n in notas(ev)] == [inicial["id"]], tarefa(x))
capturar("a1", "Rompimento da barragem em Minas Gerais: houve contaminação de rio e morte de trabalhadores na mineração.")
conferir("prova nova retoma a pendência, sem outra IA", situacao(x) == "pendente")
consumir(hoje=HOJE)
alta = notas(ev)[0]
t = tarefa(x)
conferir("(2) zero preliminar sobe com prova e vira nota final", t["situacao"] == "recalculado" and alta["score_normalizado"] >= 80 and alta["estagio"] == "final", (t["motivo"], resumo(ev)))
conferir("a nota nova diz a regra, a versão, as provas e o motivo", alta["regra_evento_id"] == REGRA and alta["regra_evento_versao"] == 1 and alta["versao_score"] == "REGRA-dou-mineracao-a-triar-v1"
         and alta["justificativa_score"] and t["evidencias_validadas"] and t["score_resultante_id"] == alta["id"] and t["score_anterior_id"] == inicial["id"])
conferir("a nota anterior e o pré-release continuam lá", len(notas(ev, False)) == 2 and sb.um("select pre_release from public.events where id=%s", ev) == "Texto do editor")
capturar("a1", "Retificação: na mineração em Minas Gerais houve apenas assoreamento de um córrego.")
x2 = ia(ev)
consumir(hoje=HOJE)
baixa = notas(ev)[0]
conferir("(3) prova mais recente reduz a relevância e a nota desce", situacao(x2) == "recalculado" and baixa["score_normalizado"] < alta["score_normalizado"] and len(notas(ev, False)) == 3, (tarefa(x2)["motivo"], resumo(ev)))

# -- 7: repetição
x3 = ia(ev)
sb.rodar("update public.api_execucoes set metadata = metadata || '{\"x\":1}' where id = %s", (x3,))
consumir(hoje=HOJE); consumir(hoje=HOJE)
conferir("(7) outra análise do mesmo fato não repete a nota", situacao(x3) == "sem_alteracao" and len(notas(ev, False)) == 3 and sb.um("select count(*) from public.reavaliacoes_pos_ia where event_id=%s", ev) == 3, tarefa(x3))
conferir("(7) reenviar a conclusão devolve o mesmo resultado", sb.rpc("reavaliacao_pos_ia_concluir", {"p_execucao": x, "p_reserva": x, "p_situacao": "sem_alteracao", "p_motivo": "de novo"}).execute().data == alta["id"])
a, b = ia(capturar("a2", ZERO)), ia(capturar("a3", ZERO))
pegas = []
fios = [threading.Thread(target=lambda: pegas.append((Banco().rpc("reavaliacao_pos_ia_reservar", {"p_empresa": EMP}).execute().data or {}).get("api_execucao_id"))) for _ in range(4)]
[f.start() for f in fios]; [f.join() for f in fios]
conferir("(7) quatro executores ao mesmo tempo: cada tarefa sai uma vez", sorted(p for p in pegas if p) == sorted([a, b]), pegas)
parar()
ev = capturar("a4", ZERO)
x, y = ia(ev), ia(ev)
capturar("a4", "Vazamento de rejeito em mineração de Minas Gerais.")
consumir(hoje=HOJE)
conferir("duas análises na fila: a segunda parte da nota da primeira", (situacao(x), situacao(y)) == ("recalculado", "sem_alteracao") and len(notas(ev, False)) == 2, (tarefa(x)["motivo"], tarefa(y)["motivo"]))

# -- 5: regra ausente, desligada ou sem critério
solto = novo("events", id_evento="sem-regra", titulo_fato="Sem regra", empresa_id=EMP, carteira_id=CART, fonte_id=FONTE, status_editorial="em_apuracao")["id"]
x = ia(solto)
consumir(hoje=HOJE)
conferir("(5) evento sem regra: pendência, sem nota e sem regra inventada", situacao(x) == "aguardando_regra" and not notas(solto) and sb.um("select regra_evento_id from public.events where id=%s", solto) is None, tarefa(x))
CFG2 = {**CFG, "chave": "dou-desligada"}
REGRA2 = regra(CFG2, FONTE, "dou_desligada", ligada=False)
ev2 = capturar("a5", "Contaminação de rio pela mineração em Minas Gerais.", _regra(REGRA2, CFG2))
x = ia(ev2)
consumir(hoje=HOJE)
conferir("(5) regra desligada: pendência, nota intacta", situacao(x) == "aguardando_regra" and len(notas(ev2, False)) == 1, tarefa(x))
ligar(REGRA2)
conferir("ligar a regra homologada retoma só as tarefas dela", situacao(x) == "pendente" and sb.um("select count(*) from public.reavaliacoes_pos_ia where situacao='pendente'") == 1)
consumir(hoje=HOJE)
conferir("depois de ligada, a mesma tarefa é reavaliada sem outra IA", situacao(x) == "recalculado", tarefa(x))
SEM = {**copy.deepcopy(CFG), "chave": "dou-sem-impacto"}
SEM["pontuacao"].pop("impacto"); SEM["pontuacao"]["base"] = 70
ev3 = capturar("a6", "Contaminação de rio pela mineração em Minas Gerais.", _regra(regra(SEM, FONTE, "dou_sem_impacto"), SEM))
x = ia(ev3)
consumir(hoje=HOJE)
conferir("(5) regra sem critério de impacto: pendência, sem régua genérica no lugar", situacao(x) == "aguardando_regra" and len(notas(ev3, False)) == 1, tarefa(x))

# -- 6: porte e valor sem impacto
ev = capturar("a7", "Vale S.A. paga multa de R$ 900.000.000,00 por mineração em 40.000 hectares em Minas Gerais; 312 documentos anexados.")
x = ia(ev)
consumir(hoje=HOJE)
conferir("(6) empresa grande, valor e área sem impacto não pontuam", situacao(x) == "aguardando_evidencia" and notas(ev)[0]["score_normalizado"] <= 5, (tarefa(x)["motivo"], resumo(ev)))

# -- 8: outra empresa
IMPACTO = "Contaminação de rio pela mineração em Minas Gerais."
ev = capturar("a8", IMPACTO)
conferir("(8) análise registrada em nome de outra empresa não abre tarefa", tarefa(ia(ev, empresa=EMP_B, carteira=None)) is None)
x = ia(ev)
conferir("(8) executor de outra empresa não recebe a tarefa", consumir(EMP_B, HOJE) == {} and situacao(x) == "pendente")


def como(papel, usuario, consulta):
    c = Banco()
    c.rodar("select set_config('t.uid', %s, false)", (usuario,))
    try:
        return c.rodar(consulta, papel=papel)
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


B_USUARIO = "00000000-0000-0000-0000-00000000000b"
conferir("(8) usuário de outra empresa não vê o estado", como("authenticated", B_USUARIO, "select event_id from public.reavaliacoes_pos_ia") == [])
conferir("o master vê o estado", len(como("authenticated", "00000000-0000-0000-0000-00000000000a", "select event_id, situacao from public.reavaliacoes_pos_ia")) > 3)
conferir("pela tela ninguém lê motivo, provas ou reserva", como("authenticated", B_USUARIO, "select motivo from public.reavaliacoes_pos_ia") == "InsufficientPrivilege")
conferir("pela tela ninguém reserva, conclui nem escreve", [como(p, B_USUARIO, c) for p in ("authenticated", "anon") for c in (
    f"select public.reavaliacao_pos_ia_reservar('{EMP}')", "select public.reavaliacao_pos_ia_concluir(null,null,'sem_alteracao','x')", "update public.reavaliacoes_pos_ia set situacao='recalculado'")] == ["InsufficientPrivilege"] * 6)
conferir("nem a chave de serviço escreve direto na fila", como("service_role", B_USUARIO, "update public.reavaliacoes_pos_ia set situacao='recalculado'") == "InsufficientPrivilege")


# -- 9, 11 e 12: nota de uma pessoa, falha no meio e concorrência
def no_meio(nome, ev, x, antes, desfazer=None):
    """Muda algo entre o cálculo e a gravação. O resultado velho tem de ser recusado inteiro."""
    velhas = [n["id"] for n in notas(ev, False)]
    sb.antes_da_rpc["reavaliacao_pos_ia_concluir"] = antes
    r = consumir(hoje=HOJE)
    conferir(nome, any(k.startswith("erro_") for k in r) and situacao(x) == "pendente" and [n["id"] for n in notas(ev, False)][:len(velhas)] == velhas
             and not any(n["estagio"] == "final" for n in notas(ev, False)) and len(notas(ev)) >= 1, (r, tarefa(x)))
    if desfazer:
        desfazer()


def sql(q, *v):
    return lambda: sb.rodar(q, v)


falha = "create function t.falha_nota() returns trigger language plpgsql as $$ begin if new.estagio='final' then raise exception 'disco'; end if; return new; end $$; create trigger zz_falha before insert on public.event_scores for each row execute function t.falha_nota()"
no_meio("(11) falha ao gravar a nota desfaz tudo: a anterior segue vigente", ev, x, sql(falha), sql("drop trigger zz_falha on public.event_scores; drop function t.falha_nota()"))
conferir("(11) a nota anterior continua vigente depois da falha", len(notas(ev)) == 1 and notas(ev)[0]["estagio"] == "preliminar")
vencer_reservas()
no_meio("(12) régua alterada durante o cálculo: resultado recusado", ev, x, sql("update public.regras_evento set config_json = jsonb_set(config_json, '{pontuacao,base}', '50') where id = %s", REGRA),
        sql("update public.regras_evento set config_json = %s where id = %s", CFG, REGRA))
sb.rodar("update public.reavaliacoes_pos_ia set tentativas = 0"); vencer_reservas()
no_meio("(12) faixas da carteira alteradas durante o cálculo: recusado", ev, x, sql("update public.carteiras set banda_a_min = 81 where id = %s", CART), sql("update public.carteiras set banda_a_min = 80 where id = %s", CART))
vencer_reservas()
no_meio("(12) evidência nova durante o cálculo: recusado", ev, x, sql("insert into public.evidencias (event_id, empresa_id, trecho_literal, campo_sustentado) values (%s, %s, 'outra', 'x')", ev, EMP))
sb.rodar("update public.reavaliacoes_pos_ia set tentativas = 0"); vencer_reservas()
consumir(hoje=HOJE)
conferir("(12) na tentativa seguinte, com tudo parado, a nota sai", situacao(x) == "recalculado" and len(notas(ev)) == 1, tarefa(x))

ev = capturar("a9", IMPACTO)
x = ia(ev)
no_meio("(9) pessoa dá a nota durante o cálculo: a dela fica", ev, x, sql("insert into public.event_scores (event_id, empresa_id, versao_score, score_relevancia, estagio) values (%s, %s, 'EDITORIAL-V1', 15, 'preliminar')", ev, EMP))
vencer_reservas(); consumir(hoje=HOJE)
conferir("(9) nota de uma pessoa: decisão preservada e tarefa encerrada", situacao(x) == "sem_alteracao" and any(n["score_relevancia"] == 15 for n in notas(ev)) and len(notas(ev, False)) == 2, tarefa(x))

# -- 10: decisão editorial já tomada
sb.rodar("alter table public.events disable trigger user")
for st in ("publicado", "descartado", "arquivado", "pronto_para_publicar"):
    ev = capturar("b-" + st.replace("_", "-"), IMPACTO)
    sb.rodar("update public.events set status_editorial = %s where id = %s", (st, ev))
    x = ia(ev)
    consumir(hoje=HOJE)
    conferir(f"(10) evento {st}: nota, status e histórico intactos", situacao(x) == "sem_alteracao" and len(notas(ev, False)) == 1 and sb.um("select status_editorial::text from public.events where id=%s", ev) == st, tarefa(x))
ev = capturar("b-durante", IMPACTO)
x = ia(ev)
no_meio("(10) descartado durante o cálculo: recusado", ev, x, sql("update public.events set status_editorial = 'descartado' where id = %s", ev))
sb.rodar("alter table public.events enable trigger user")
parar()

# -- a fila em si
ev = capturar("c1", IMPACTO)
conferir("IA com validação reprovada, erro ou resposta reaproveitada não abre tarefa", [tarefa(ia(ev, ok=False)), tarefa(ia(ev, status="erro")), tarefa(ia(ev, status="reutilizado"))] == [None] * 3)
x = ia(ev)
for _ in range(3):
    sb.rpc("reavaliacao_pos_ia_reservar", {"p_empresa": EMP}).execute(); vencer_reservas()
sb.rpc("reavaliacao_pos_ia_reservar", {"p_empresa": EMP}).execute()
conferir("três tentativas sem concluir viram falha técnica visível", situacao(x) == "falha_tecnica" and len(notas(ev, False)) == 1)
sb.rodar("alter table public.carteiras rename column banda_a_min to banda_x")
x = ia(ev)
sb.rodar("alter table public.carteiras rename column banda_x to banda_a_min")
conferir("defeito ao abrir a tarefa não derruba a gravação da IA paga", sb.um("select status from public.api_execucoes where id=%s", x) == "sucesso" and situacao(x) == "falha_tecnica", tarefa(x))
longo = "Contaminação de rio pela mineração em Minas Gerais. " + "Considerando o processo administrativo. " * 400
x = ia(capturar("c2", longo))
consumir(hoje=HOJE)
conferir("ato longo do Diário Oficial tem prova inteira e é reavaliado", situacao(x) == "recalculado", tarefa(x))
parar()
