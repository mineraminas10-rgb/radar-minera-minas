"""A rodada diária inteira, do cadastro da regra à nota reavaliada: SQL das versões 6 (ANM) e 4 (Semad), homologação, coletor.rodar,
módulo real em outro processo, IA fictícia e executor. Planilha da ANM inventada; nenhuma rede, IA ou evento de produção."""
import csv
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from types import SimpleNamespace
from unittest import mock

from comum_pos_ia import AQUI, RAIZ, conferir, consumir, ia, ligar, notas, novo, parar, sb, tarefa

sys.path[:0] = [os.path.join(RAIZ, "coletores"), os.path.join(RAIZ, "coletores", "m9a_movimentacoes")]
import adaptadores  # noqa: E402
import coletor  # noqa: E402
import ingestao_scm  # noqa: E402

HOJE = date.today()
DIA = (HOJE - timedelta(days=5)).isoformat()
MINERA = novo("empresas", nome="Minera Minas (teste)", slug="minera-minas")["id"]
CARTEIRAS = {}
for nome, fonte, url in (("3 · Direitos e regulação", "cda24b27-5a09-4b44-87f1-daa1100608d7", "https://dadosabertos.anm.gov.br/SCM/microdados/"),
                         ("2 · Emergências e geotecnia", "0beecf35-fb53-49b7-a2ca-1a503c51911e", adaptadores.CATALOGO["M8"]["url_fonte"])):
    CARTEIRAS[nome] = novo("carteiras", nome=nome, empresa_id=MINERA, ativa=True)["id"]
    novo("sources", id=fonte, nome="Fonte " + nome, url_base=url, empresa_id=MINERA, carteira_id=CARTEIRAS[nome], ativa=True, pode_comprovar=False)      # como em produção em 30/12/2026
    novo("carteira_fontes", carteira_id=CARTEIRAS[nome], source_id=fonte)
ANM = "cda24b27-5a09-4b44-87f1-daa1100608d7"


def aplicar(nome):
    with open(os.path.join(RAIZ, "supabase", "migrations_pendentes", nome + ".sql"), encoding="utf-8") as f:
        subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1"], input=f.read(), text=True, check=True)


ANTERIORES, NOVAS = "20261229_sementes_regras_minera_minas_impacto_comprovado", "20270109_sementes_regras_minera_minas_triagem_aprovada"
aplicar(ANTERIORES)
aplicar(NOVAS)
aplicar(NOVAS)
versoes = {(r["chave"], r["versao"]): r for r in sb.rodar("select * from public.regras_evento where carteira_id = any(%s::uuid[])", (list(CARTEIRAS.values()),))}
conferir("cadastro: as versões novas entram desligadas, em rascunho, ao lado das anteriores, e repetir não duplica",
         set(versoes) == {("movimentacoes-anm", 5), ("movimentacoes-anm", 6), ("acidentes-semad", 3), ("acidentes-semad", 4)}
         and not any(r["ativo"] or r["status_homologacao"] != "rascunho" for r in versoes.values()), list(versoes))
aplicar(NOVAS + "_rollback")
conferir("cadastro: o rollback tira só as versões novas", sb.um("select count(*) from public.regras_evento where versao in (4, 6) and carteira_id = any(%s::uuid[])", list(CARTEIRAS.values())) == 0
         and sb.um("select count(*) from public.regras_evento where carteira_id = any(%s::uuid[])", list(CARTEIRAS.values())) == 2)
aplicar(NOVAS)
V6 = versoes[("movimentacoes-anm", 6)]["id"]
filtro = next(r for r in json.load(open(os.path.join(RAIZ, "cartas", "regras", "minera-minas.json"), encoding="utf-8"))["regras"] if r["chave"] == "descoberta-p1-p12")
import gerar_sementes_regras  # noqa: E402
FILTRO = novo("regras_evento", nome="Filtro", fonte_id=ANM, tipo_evento=filtro["tipo_evento"], versao=1, carteira_id=CARTEIRAS["3 · Direitos e regulação"],
              config_json=gerar_sementes_regras.configuracao(filtro), ativo=False)["id"]

# ---- planilha da ANM inventada -----------------------------------------------------------------------------
TIPOS = {"281": "AUT PESQ/TRANSF DIREITOS-CESSÃO TOTAL APROVADA PUBL", "2130": "CONC LAV/SUSPENSÃO JUDICIAL DA PORTARIA DE LAVRA PUBL", "9": "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL"}
ATOS = [  # processo, tipo, titular, substância, texto
    ("831.001/2024", "281", "MINERACAO VALE DO PIRANGA LTDA", "MINÉRIO DE OURO", "Concede anuência e autoriza averbação da cessão total de direitos"),
    ("831.002/2024", "281", "MINERACAO VALE DO PIRANGA LTDA", "AREIA", "Concede anuência e autoriza averbação da cessão total de direitos"),
    ("831.003/2024", "2130", "VALE S.A.", "MINÉRIO DE FERRO", "Suspende os efeitos da Portaria de Lavra, com paralisação das atividades, por decisão judicial."),
    ("831.004/2024", "2130", "SAMARCO MINERACAO S.A.", "MINÉRIO DE FERRO", "Suspende os efeitos da Portaria de Lavra, por decisão judicial. Constatada contaminação do solo."),
]


def planilha(pasta, atos):
    def arquivo(nome, linhas):
        with open(os.path.join(pasta, nome), "w", encoding="latin-1", newline="") as f:
            f.write(";".join(ingestao_scm.COLUNAS_POR_ARQUIVO[nome]) + "\n")
            f.writelines(";".join(x) + "\n" for x in linhas)
    subst, donos = sorted({a[3] for a in atos}), sorted({a[2] for a in atos})
    arquivo("Evento.txt", [[k, v] for k, v in TIPOS.items()])
    arquivo("Processo.txt", [[a[0], "1", "2024", "1", "n", "1", "1", "1", "1", "2020-01-01", "2020-01-01", "12,5"] for a in atos])
    arquivo("Municipio.txt", [["1", "Itabira", "MG"]])
    arquivo("ProcessoMunicipio.txt", [[a[0], "1"] for a in atos])
    arquivo("Substancia.txt", [[str(i), s] for i, s in enumerate(subst)])
    arquivo("ProcessoSubstancia.txt", [[a[0], str(subst.index(a[3])), "1", "", "2020-01-01", ""] for a in atos])
    arquivo("Pessoa.txt", [[str(i), "11111111000111", "J", d] for i, d in enumerate(donos)])
    arquivo("ProcessoPessoa.txt", [[a[0], str(donos.index(a[2])), "1", "", "", "", "2020-01-01", ""] for a in atos])
    arquivo("ProcessoEvento.txt", [[a[0], a[1], DIA, a[4], a[4]] for a in atos])


chamadas = []


def chamar(cmd, cwd, env):
    chamadas.append((os.path.basename(cmd[1]), env.get("RADAR_REGRA_ID"), cwd))
    if os.path.basename(cmd[1]) != "main.py":        # download da ANM: não há rede no teste
        return SimpleNamespace(returncode=0)
    r = subprocess.run([sys.executable, os.path.join(AQUI, "rodada_m9a.py")] + cmd[2:], cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode:
        print(r.stdout[-1500:], r.stderr[-1500:])
    return r


def rodada(origem="supabase", atos=ATOS):
    chamadas.clear()
    with tempfile.TemporaryDirectory() as pasta:
        planilha(pasta, atos)
        os.environ.update(RADAR_REGRAS_ORIGEM=origem, RADAR_EMPRESA_ID=MINERA, RADAR_CARTEIRA_ID=CARTEIRAS["3 · Direitos e regulação"], TESTE_MICRODADOS=pasta)
        with mock.patch.object(coletor, "subprocess", SimpleNamespace(run=chamar)):
            return coletor.rodar("direitos-minerarios", "MINERAMINAS", "homologacao", None, False, sb=sb)


def casos():
    return {e["processo"]: e for e in sb.rodar("select * from public.events where empresa_id = %s order by created_at", (MINERA,))}


def crit(ev):
    return [n for n in notas(ev) if n["versao_score"].startswith("CRIT-")][0]


# 1. variável já em supabase e regra ainda desligada: tudo segue pela carta, sem vínculo
c = rodada(atos=ATOS[1:2])
antigo = casos()["831.002/2024"]
conferir("rodada: variável ligada sem regra ligada continua pela carta, sem vínculo inventado", c == 0 and [x[1] for x in chamadas] == [None, None] and antigo["regra_evento_id"] is None
         and all(n["regra_evento_id"] is None for n in notas(antigo["id"], False)), (c, chamadas))
antes = notas(antigo["id"], False)

# 2. regra ligada e variável em carta: a coleta pela carta não carimba a regra que não calculou a nota
ligar(FILTRO)
ligar(V6)
c = rodada(origem="carta", atos=[("831.009/2024", "9", "VALE S.A.", "MANGANÊS", "Alvará outorgado")])
solto = casos()["831.009/2024"]
conferir("rodada: com a variável em carta, a nota não é carimbada com a regra ligada", c == 0 and [x[1] for x in chamadas] == [None, None] and all(n["regra_evento_id"] is None for n in notas(solto["id"], False)), chamadas)

# 3. as duas ligadas: a regra coleta no lugar da carta
c = rodada()
ev = casos()
conferir("rodada: com regra e variável ligadas, a coleta roda uma vez só, pela regra", c == 0 and [x[1] for x in chamadas] == [V6, V6], chamadas)
novos = [ev[a[0]] for a in ATOS if a[0] != "831.002/2024"]
conferir("rodada: caso novo nasce com carteira, regra, versão, fonte e execução", all((e["carteira_id"], e["regra_evento_id"], e["regra_evento_versao"], e["fonte_id"]) == (CARTEIRAS["3 · Direitos e regulação"], V6, 6, ANM)
         and (sb.rodar("select totais from public.execucoes where id = %s", (e["execucao_criacao_id"],))[0]["totais"].get("regra") or {}).get("id") == V6 for e in novos), novos)
conferir("rodada: as duas notas levam regra e versão, e há prova literal do ato", all({(n["regra_evento_id"], n["regra_evento_versao"]) for n in notas(e["id"])} == {(V6, 6)} and len(notas(e["id"])) == 2
         and sb.um("select count(*) from public.evidencias where event_id = %s", e["id"]) > 0 for e in novos))
conferir("rodada: caso que já existia fica como estava, sem vínculo retroativo", ev["831.002/2024"]["regra_evento_id"] is None and [n["id"] for n in notas(antigo["id"], False)] == [n["id"] for n in antes])
conferir("lista a apurar: cessão recente de mineral estratégico fica em apuração com nota zero e texto para a editora",
         ev["831.001/2024"]["status_editorial"] == "em_apuracao" and (ev["831.001/2024"]["status_enriquecimento"] or "").startswith("A apurar:") and crit(ev["831.001/2024"]["id"])["score_normalizado"] == 0, ev["831.001/2024"])
conferir("nome Vale: 'Vale do Piranga' não conta como empresa grande", crit(ev["831.001/2024"]["id"])["componentes"].get("empresa_grande_porte") in (False, None) and crit(ev["831.003/2024"]["id"])["componentes"].get("empresa_grande_porte") is True,
         (crit(ev["831.001/2024"]["id"])["componentes"].get("empresa_grande_porte"), crit(ev["831.003/2024"]["id"])["componentes"].get("empresa_grande_porte")))
total = sb.um("select count(*) from public.event_scores")
c = rodada()
conferir("rodada: repetir a coleta no mesmo dia não cria caso nem nota", c == 0 and sb.um("select count(*) from public.event_scores") == total and len(casos()) == len(ev))

# 4. depois da análise da IA: a nota sobe, fica ou desce só pela régua
def editorial(processo):
    e = ev[processo]["id"]
    sb.rodar("update public.events set status_editorial = 'em_apuracao' where id = %s", (e,))
    return e


def analisar(e):
    x = ia(e, empresa=MINERA, carteira=CARTEIRAS["3 · Direitos e regulação"])
    consumir(empresa=MINERA, hoje=HOJE)
    return tarefa(x)


e = editorial("831.003/2024")
t = analisar(e)
conferir("fonte sem a marca de prova: a reavaliação não anda e nada muda", t["situacao"] == "aguardando_regra" and crit(e)["score_normalizado"] == 0, t)
COMPROVAM = "select count(*) from public.sources where empresa_id = %s and pode_comprovar"
aplicar("20270109_fontes_que_comprovam")
aplicar("20270109_fontes_que_comprovam_rollback")
voltou = sb.um(COMPROVAM, MINERA)
aplicar("20270109_fontes_que_comprovam")
conferir("fontes: o SQL marca só as duas, e o rollback desfaz", (voltou, sb.um(COMPROVAM, MINERA)) == (0, 2))
t = analisar(e)
conferir("nota mantida: sem consequência comprovada, o zero preliminar fica", t["situacao"] == "aguardando_evidencia" and crit(e)["score_normalizado"] == 0, t)
dou = novo("sources", nome="Diário Oficial", url_base="https://www.in.gov.br/consulta", empresa_id=MINERA, ativa=True, pode_comprovar=True)["id"]
novo("carteira_fontes", carteira_id=CARTEIRAS["3 · Direitos e regulação"], source_id=dou)


def prova(e, texto, url):
    d = novo("documentos", event_id=e, url=url, hash_documento=str(abs(hash(texto))), status="processado", empresa_id=MINERA)["id"]
    return novo("evidencias", event_id=e, documento_id=d, empresa_id=MINERA, trecho_literal=texto, campo_sustentado="consequencia_comprovada", tipo_afirmacao="fato", metodo_extracao="documento_oficial")["id"]


p1 = prova(e, "Laudo judicial: houve contaminação do rio pela lavra.", "https://www.in.gov.br/web/dou/-/laudo")
consumir(empresa=MINERA, hoje=HOJE)
alta = crit(e)
conferir("nota aumentada: consequência comprovada sobe a nota, com regra, versão, prova e análise rastreáveis", alta["score_normalizado"] >= 65 and (alta["regra_evento_id"], alta["regra_evento_versao"]) == (V6, 6) and alta["estagio"] == "final"
         and str(p1) in json.dumps(alta["componentes"], default=str) + json.dumps(sb.rodar("select * from public.reavaliacoes_pos_ia where event_id = %s order by concluida_em desc nulls last limit 1", (e,)), default=str), (alta["score_normalizado"], alta["componentes"]))
sb.rodar("update public.evidencias set superseded = true where id = %s", (p1,))
prova(e, "Retificação do laudo: houve assoreamento do córrego pela lavra.", "https://www.in.gov.br/web/dou/-/retifica")
t = analisar(e)
baixa = crit(e)
conferir("nota reduzida: prova retificada para consequência menor baixa a nota", t["situacao"] == "recalculado" and 0 < baixa["score_normalizado"] < alta["score_normalizado"], (t["situacao"], t["motivo"], alta["score_normalizado"], baixa["score_normalizado"]))
hist = notas(e, False)
conferir("histórico: as notas anteriores continuam guardadas, só uma vale", [n["score_normalizado"] for n in hist if n["versao_score"].startswith("CRIT-")] == [0, alta["score_normalizado"], baixa["score_normalizado"]]
         and [n["vigente"] for n in hist if n["versao_score"].startswith("CRIT-")] == [False, False, True], hist)
e = editorial("831.004/2024")
antes_ia = crit(e)
t = analisar(e)
conferir("nota mantida: consequência já escrita no ato chega ao mesmo valor", t["situacao"] in ("recalculado", "sem_alteracao") and crit(e)["score_normalizado"] == antes_ia["score_normalizado"] > 0, (t["situacao"], antes_ia["score_normalizado"], crit(e)["score_normalizado"]))
sb.rodar("update public.events set status_editorial = 'descartado', justificativa_editorial = 'decisão da editora' where id = %s", (ev["831.001/2024"]["id"],))
rodada()
conferir("decisão humana: descarte da editora não é desfeito pela coleta seguinte", casos()["831.001/2024"]["status_editorial"] == "descartado" and casos()["831.001/2024"]["justificativa_editorial"] == "decisão da editora")

# 5. voltar atrás: apagar a variável devolve a coleta pela carta, e nada do que foi gravado muda
fotografia = sb.rodar("select id, vigente, score_normalizado from public.event_scores order by id")
c = rodada(origem="carta", atos=ATOS[2:3])
conferir("voltar atrás: com a variável em carta a coleta volta à carta e as notas da regra ficam", c == 0 and [x[1] for x in chamadas] == [None, None]
         and [n for n in notas(ev["831.003/2024"]["id"]) if n["versao_score"].startswith("CRIT-")][0]["id"] == baixa["id"], (c, chamadas, len(fotografia)))
parar()
