"""M9A de ponta a ponta com a regra cadastrada da carteira 3 (versão 5, régua CRIT-V3.1): o coletor real grava o caso, a IA
fictícia termina e o executor recalcula. Atos inventados; nenhum evento de produção, nem os 86 corrigidos, é lido."""
import json
import os
import tempfile
from datetime import date, timedelta

from comum_pos_ia import CART, EMP, RAIZ, conferir, consumir, fonte, ia, notas, novo, parar, regra, sb, tarefa

import gerar_sementes_regras
import regras_config

HOJE = date.today()
ATO = (HOJE - timedelta(days=5)).isoformat()


def semente(arquivo, chave):
    with open(os.path.join(RAIZ, "cartas", "regras", arquivo), encoding="utf-8") as f:
        return next(r for r in json.load(f)["regras"] if (r.get("chave") or r["config"]["chave"]) == chave)


S = semente("minera-minas-20261229-impacto-comprovado.json", "movimentacoes-anm")
CFG = gerar_sementes_regras.configuracao(S)
FONTE = fonte("https://dadosabertos.anm.gov.br/SCM/microdados/")
DOU = fonte("https://www.in.gov.br/consulta")
REGRA = regra(CFG, FONTE, S["tipo_evento"], versao=5)
F = semente("minera-minas.json", "descoberta-p1-p12")
m9a = regras_config.Regra(id=REGRA, versao=5, nome="ANM", tipo_evento=S["tipo_evento"], config=CFG, empresa={"id": EMP}, carteira={"id": CART}, fonte={})
filtro = regras_config.Regra(id="f", versao=1, nome="F", tipo_evento=F["tipo_evento"], config=gerar_sementes_regras.configuracao(F), empresa={"id": EMP}, carteira={"id": CART}, fonte={})
pasta = tempfile.mkdtemp()
regras_config.materializar(m9a, [m9a, filtro], pasta)
os.environ.update(RADAR_CARTAS_DIR=pasta, RADAR_REGRA_ID=REGRA, RADAR_REGRA_VERSAO="5", RADAR_PRESERVAR_EXISTENTES="1", SUPABASE_URL="http://nada", SUPABASE_SERVICE_ROLE_KEY="nada")
import sys  # noqa: E402
sys.path.insert(0, os.path.join(RAIZ, "coletores", "m9a_movimentacoes"))
os.chdir(os.path.join(RAIZ, "coletores", "m9a_movimentacoes"))
import consolidacao  # noqa: E402
import criticidade_caso  # noqa: E402
import criticidade_db  # noqa: E402
import main as coletor  # noqa: E402
import regua  # noqa: E402

PAR = regua.carregar("direitos-minerarios", "M9A")
CONFIG = {"nome": "3 · Direitos e regulação", "bandas": {"A": 80.0, "B": 60.0, "C": 35.0}, "pesos": [], "criterios": {}}
SUSP = "CONC LAV/SUSPENSÃO JUDICIAL DA PORTARIA DE LAVRA PUBL"
PADRAO = "Suspende os efeitos da Portaria de Lavra, com paralisação das atividades, por decisão judicial."


def ato(processo, texto=PADRAO, tipo=SUSP, titular="VALE S.A.", municipio="Itabira; Mariana", area=5000.0):
    return consolidacao.Ato(processo=processo, descricao=tipo, data_evento=ATO, empresa=titular, substancia="MINÉRIO DE FERRO", municipio=municipio, id_tipo_evento=2130, texto_narrativo=texto, area_ha=area)


def coletar(*atos):
    ex = novo("execucoes", id_execucao=f"M9A-{atos[0].processo}-{len(sb.rodar('select 1 from public.execucoes'))}", inicio=HOJE.isoformat(), empresa_id=EMP, carteira_id=CART)["id"]
    crit = criticidade_caso.criticidade_do_caso(list(atos), PAR, HOJE)
    r = coletor.processar_caso(sb, ex, list(atos), empresa_id=EMP, fonte_id=FONTE, crit=crit, config_carteira=CONFIG)
    return sb.um("select id from public.events where id_evento = %s and empresa_id = %s", r["id_evento"], EMP)


def documento(ev, campo, texto, url, metodo="validacao_editorial"):
    d = novo("documentos", event_id=ev, url=url, hash_documento=str(abs(hash(texto))), status="processado", empresa_id=EMP)["id"]
    novo("evidencias", event_id=ev, documento_id=d, empresa_id=EMP, trecho_literal=texto, campo_sustentado=campo, tipo_afirmacao="fato", metodo_extracao=metodo)


def crit(ev):
    return [n for n in notas(ev) if n["versao_score"].startswith("CRIT-")][0]


def rodar(ev):
    sb.rodar("update public.events set status_editorial = 'em_apuracao' where id = %s", (ev,))
    x = ia(ev)
    consumir(hoje=HOJE)
    return x, tarefa(x)


ev = coletar(ato("001.001/1950"))
duas = notas(ev)
conferir("M9A: o caso nasce com carteira, fonte, regra e versão nas duas notas", len(duas) == 2 and {(n["regra_evento_id"], n["regra_evento_versao"]) for n in duas} == {(REGRA, 5)}
         and sb.rodar("select 1 from public.events where id=%s and fonte_id=%s and carteira_id=%s and regra_evento_id=%s", (ev, FONTE, CART, REGRA)), duas)
inicial = crit(ev)
conferir("M9A: suspensão judicial de empresa grande, área grande e dois municípios vale zero", inicial["score_normalizado"] == 0 and inicial["estagio"] == "preliminar" and inicial["versao_score"] == "CRIT-V3.1", inicial)
x, t = rodar(ev)
conferir("M9A: sem consequência comprovada a nota fica e a pendência aparece", t["situacao"] == "aguardando_evidencia" and crit(ev)["id"] == inicial["id"] and t["score_anterior_id"] == inicial["id"], t)
documento(ev, "consequencia_comprovada", "Laudo judicial: houve contaminação do solo e da água pela lavra.", "https://site-qualquer.example/laudo")
consumir(hoje=HOJE)
conferir("M9A: documento fora das fontes que podem comprovar não conta", tarefa(x)["situacao"] == "aguardando_evidencia", tarefa(x))
documento(ev, "consequencia_comprovada", "Laudo judicial: há risco de contaminação do solo.", "https://www.in.gov.br/web/dou/-/risco")
consumir(hoje=HOJE)
conferir("M9A: impacto só possível não pontua", tarefa(x)["situacao"] == "aguardando_evidencia", tarefa(x))
documento(ev, "consequencia_comprovada", "Laudo judicial: houve contaminação do solo pela lavra.", "https://www.in.gov.br/web/dou/-/laudo")
consumir(hoje=HOJE)
t, nova = tarefa(x), crit(ev)
conferir("M9A: consequência comprovada em fonte oficial da empresa dá nota final pela CRIT-V3.1", t["situacao"] == "recalculado" and nova["estagio"] == "final" and nova["versao_score"] == "CRIT-V3.1" and nova["score_normalizado"] >= 65
         and nova["regra_evento_id"] == REGRA, (t["motivo"], nova["score_normalizado"], nova["componentes"]["motivos"]))
conferir("M9A: porte, área e municípios só ajustam a nota do impacto", nova["score_normalizado"] <= 85, nova["score_normalizado"])
conferir("M9A: a nota de sinais do módulo e a CRIT anterior continuam no histórico", len(notas(ev, False)) == 3 and [n["versao_score"][:8] for n in notas(ev)].count("SCORE-M9") == 1)
conferir("a fila lê a nota da régua, não a de sinais", sb.um("select public.fila_decisao_score(%s)", ev)["score_versao"] == "CRIT-V3.1" and sb.um("select public.fila_decisao_score(%s)", ev)["score_decisorio"] is True)
sb.rodar("update public.event_scores set created_at = now() + interval '1 hour' where event_id = %s and versao_score like 'SCORE-%%'", (ev,))
conferir("a fila lê a nota da régua mesmo com a de sinais mais nova", sb.um("select public.fila_decisao_score(%s)", ev)["score_versao"] == "CRIT-V3.1")
coleta = criticidade_db.gravar_criticidade(sb, ev, criticidade_caso.criticidade_do_caso([ato("001.001/1950")], PAR, HOJE), empresa_id=EMP)
conferir("M9A: a coleta seguinte, que não lê o laudo, não desfaz a nota reavaliada", coleta == "preservado" and crit(ev)["id"] == nova["id"], coleta)

ev = coletar(ato("001.002/1950", PADRAO + " Constatada contaminação do solo.", titular="Areal Pequeno Ltda", municipio="Itabira", area=10.0))
x, t = rodar(ev)
conferir("M9A: consequência escrita no próprio ato da ANM vale sem outro documento", t["situacao"] in ("recalculado", "sem_alteracao") and crit(ev)["estagio"] == "final" and crit(ev)["score_normalizado"] >= 65, (t, crit(ev)["score_normalizado"]))
for i, tipo in enumerate(("CONC LAV/CADUCIDADE DA CONCESSÃO DE LAVRA PUBL", "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "REQ LAV/REQUERIMENTO DE LAVRA PROTOCOLIZADO")):
    ev = coletar(ato(f"002.00{i}/1950", None, tipo, titular=("SAMARCO MINERAÇÃO S.A.", "CSN MINERAÇÃO S.A.", "ANGLO AMERICAN S.A.")[i]))
    x, t = rodar(ev)
    conferir(f"M9A: {tipo.split('/')[1].lower()} sozinho não pontua", t["situacao"] == "aguardando_evidencia" and crit(ev)["score_normalizado"] == 0 and len(notas(ev, False)) == 2, (t["motivo"], crit(ev)["score_normalizado"]))
ev = coletar(ato("003.001/1950", titular="USIMINAS"))
gemeo = sb.rodar("insert into public.events (id_evento, titulo_fato, processo, data_evento, modulo, empresa_id, carteira_id, fonte_id) select 'gemeo', titulo_fato, processo, data_evento, modulo, empresa_id, carteira_id, fonte_id from public.events where id = %s returning id", (ev,))[0]["id"]
documento(ev, "consequencia_comprovada", "Houve contaminação do solo.", "https://www.in.gov.br/web/dou/-/dup")
x, t = rodar(ev)
conferir("M9A: ato duplicado em dois eventos espera conciliação", t["situacao"] == "aguardando_evidencia" and "duplicada" in t["motivo"], t)
legado = sb.rodar("insert into public.events (id_evento, titulo_fato, processo, data_evento, modulo, empresa_id, carteira_id, fonte_id, status_editorial) values ('legado','x','9',%s,'M9A_anm_movimentacoes',%s,%s,%s,'em_apuracao') returning id", (ATO, EMP, CART, FONTE))[0]["id"]
for v, n in (("SCORE-M9A-V0.2.1", 0), ("CRIT-V1.4", 30)):
    novo("event_scores", event_id=legado, empresa_id=EMP, versao_score=v, score_normalizado=n, estagio="preliminar", componentes={})
x, t = rodar(legado)
conferir("M9A: evento anterior às regras (como os 86 corrigidos) fica com as notas que tem", t["situacao"] == "aguardando_regra" and len(notas(legado, False)) == 2 and sb.um("select regra_evento_id from public.events where id=%s", legado) is None, t)
parar()
