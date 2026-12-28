"""Execução das regras genéricas do começo ao fim, com banco em memória e respostas montadas aqui."""
import json
import unittest
from datetime import date, timedelta
from types import SimpleNamespace

import execucao_generica as eg
import motor_regras
from banco_falso import Banco
from regras_config import Grupo, Regra

HOJE = date(2026, 12, 27)
EMP, CART = {"id": "emp", "slug": "e"}, {"id": "cart", "empresa_id": "emp", "nome": "C", "banda_a_min": 80, "banda_b_min": 60, "banda_c_min": 35}
FONTE = {"id": "fonte", "nome": "Fonte", "url_base": "https://dados.exemplo.gov.br/api", "empresa_id": "emp"}
CONFIG = {
    "schema": "radar-regra/1", "chave": "barragens-teste", "adaptador": "json-listagem",
    "execucao": {"dias_semana": ["seg"], "timeout_minutos": 10},
    "captura": {"lista": "itens", "campos": {"id": "id", "nivel": "nivel", "processo": "processo", "data": "data"}},
    "identidade": {"prefixo": "barragem-", "campos": ["id"]},
    "filtros": {"incluir": [], "excluir": [{"campo": "nivel", "igual": ["Sem emergência"]}]},
    "novidade": {"vigiar": ["nivel"]},
    "evento": {"tipo_evento": "barragem_teste", "titulo": "Barragem {id}: {nivel}", "mapa": {"processo": "processo"}},
    "pontuacao": {"base": 70},
    "encaminhamento": {"status_inicial": "em_apuracao", "revisao_inicial": "Pendente", "prioridades_fila": ["A", "B"], "ia": "nunca"}}


class Fonte:
    def __init__(self, itens, status=200):
        self.itens, self.status = itens, status

    def get(self, url, **_):
        return SimpleNamespace(status_code=self.status, url=url, headers={"Content-Type": "application/json"}, request=None,
                               content=json.dumps({"itens": self.itens}).encode())


def rodar(sb, itens, status=200, dia=HOJE, **mudar):
    r = Regra(id="regra", versao=1, nome="R", tipo_evento="barragem_teste", config={**CONFIG, **mudar}, empresa=EMP, carteira=CART, fonte=FONTE)
    return eg.executar(sb, Grupo(captura="c", regras=[r]), "teste", "m", dia, Fonte(itens, status))[0]


def item(i, nivel, processo=None):
    return {"id": i, "nivel": nivel, "processo": processo, "data": "2026-12-20"}


class TestExecucao(unittest.TestCase):
    def test_evento_que_saiu_do_filtro_continua_acompanhado(self):
        sb = Banco()
        r1 = rodar(sb, [item(1, "Nível 1"), item(2, "Sem emergência")])
        self.assertEqual((r1["novos"], r1["descartados"], r1["novidades"]), (1, 1, []))
        antes = dict(sb.linhas("events")[0])
        r2 = rodar(sb, [item(1, "Sem emergência"), item(2, "Sem emergência")])
        self.assertEqual((r2["atualizados"], r2["descartados"], len(r2["novidades"])), (1, 1, 1))
        self.assertEqual(r2["novidades"][0]["id_evento"], "barragem-1")
        self.assertEqual(sb.linhas("events"), [antes])                         # nada do evento mudou
        self.assertEqual(len(sb.linhas("event_scores")), 1)
        r3 = rodar(sb, [item(1, "Sem emergência")])
        self.assertEqual((r3["identicos"], r3["novidades"]), (1, []))

    def test_evento_de_antes_das_regras_nao_e_tocado(self):
        sb = Banco(events=[{"id": "velho", "id_evento": "barragem-1", "empresa_id": "emp", "carteira_id": "cart", "regra_evento_id": None}])
        for nivel, conta in (("Nível 2", "identicos"), ("Sem emergência", "descartados")):
            self.assertEqual(rodar(sb, [item(1, nivel)])[conta], 1)
        self.assertEqual(sb.linhas("evidencias"), [])

    def test_cpf_nao_fica_na_prova(self):
        for documento, guardado in (("111.222.333-44", "***.222.333-**"), ("11122233344", "***222333**"), ("17.316.563/0001-96", "17.316.563/0001-96")):
            with self.subTest(documento):
                sb = Banco()
                evento = {**CONFIG["evento"], "mapa": {"cnpj": "processo"}}
                rodar(sb, [item(1, "Nível 1", documento)], evento=evento, novidade={"vigiar": ["processo"]})
                trechos = [e["trecho_literal"] for e in sb.linhas("evidencias")]
                self.assertEqual([guardado in t for t in trechos], [True, True])
                self.assertEqual(any(documento in t for t in trechos), documento == guardado)
                regra = SimpleNamespace(config={"evento": evento})
                do_grupo = eg._trechos(regra, [eg.adaptadores.Registro({"processo": documento}, "u", "h", f"credor {documento}")])
                self.assertEqual(do_grupo[0][1], f"credor {guardado}")

    def test_mesmo_processo_liga_ao_mais_antigo(self):
        sb = Banco()
        rodar(sb, [item(i, "Nível 1", "PA 10") for i in (1, 2, 3)])
        primeiro = next(e["id"] for e in sb.linhas("events") if e["id_evento"] == "barragem-1")
        self.assertEqual([x["event_relacionado_id"] for x in sb.linhas("eventos_relacionados")], [primeiro, primeiro])

    def test_sessoes_atravessam_execucoes_e_a_fonte_fora_do_ar(self):
        sessao = {"chave": ["id"], "casa_fixa": "AL", "inicio": "data", "situacao": "nivel",
                  "situacoes": {"prevista": ["Convocada"], "cancelada": ["Cancelada"], "realizada": ["Encerrada"]}}
        filtros = {"incluir": [], "excluir": []}
        sb = Banco()
        r1 = rodar(sb, [item(7, "Convocada")], dia=date(2026, 12, 19), sessao=sessao, filtros=filtros)
        self.assertEqual(r1["sessoes"]["resumo"], {"prevista": 1})
        r2 = rodar(sb, [], status=404, dia=date(2026, 12, 20), sessao=sessao, filtros=filtros)
        self.assertEqual(r2["status"], "falha")
        gravada = [e for e in sb.linhas("execucoes") if e["status_final"] == "falha"][0]["totais"]["sessoes"]
        self.assertEqual((gravada["resumo"], gravada["zero_confirmado"]), ({"fonte_indisponivel": 1}, False))
        r3 = rodar(sb, [item(7, "Encerrada")], dia=date(2026, 12, 21), sessao=sessao, filtros=filtros)
        i = r3["sessoes"]["itens"][0]
        self.assertEqual((i["estado"], sorted(i["conferencias"])), ("realizada_documentos_pendentes", ["D+1", "fechamento"]))
        r4 = rodar(sb, [item(7, "Encerrada")], dia=HOJE + timedelta(days=0), sessao=sessao, filtros=filtros)
        self.assertIn("D+3", r4["sessoes"]["itens"][0]["conferencias"])

    def test_um_evento_por_empresa_soma_so_o_que_passa_no_filtro(self):
        def cobranca(i, cnpj, valor, uf="MG", cidade="ITABIRA"):
            return {"id": i, "cnpj": cnpj, "valor": valor, "uf": uf, "cidade": cidade}
        campos = {c: c for c in ("id", "cnpj", "valor", "uf", "cidade")}
        cfg = {"captura": {"lista": "itens", "campos": campos}, "identidade": {"prefixo": "cfem-empresa-", "campos": ["cnpj"]},
               "agrupar": {"somar": ["valor"], "juntar": ["cidade"]},
               "filtros": {"incluir": [{"campo": "uf", "igual": ["MG"]}], "excluir": []}, "novidade": {"vigiar": ["quantidade", "valor"]},
               "evento": {"tipo_evento": "cfem_teste", "titulo": "R$ {valor} em {quantidade}", "mapa": {"municipio": "cidade", "cnpj": "cnpj"}},
               "pontuacao": {"base": 20, "gatilhos": [{"nome": "milhao", "quando": {"campo": "valor", "minimo": 1000000}, "pontos": 60}]}}
        self.assertEqual(motor_regras.erros_regra_generica({**CONFIG, **cfg}), [])
        a, b = "11.111.111/0001-11", "22.222.222/0001-22"
        itens = [cobranca(1, a, "600000,0050", cidade="NAZARENO"), cobranca(2, a, "600000,0050"), cobranca(3, a, "9", uf="PA"),
                 cobranca(4, b, "10,00"), cobranca(5, "33", "5", uf="PA")]
        sb = Banco()
        r = rodar(sb, itens, **cfg)
        self.assertEqual((r["novos"], r["agrupados"], r["descartados"], r["erros"]), (2, 1, 2, []))
        ev = {e["id_evento"]: e for e in sb.linhas("events")}
        grande = ev["cfem-empresa-11-111-111-0001-11"]
        self.assertEqual((grande["titulo_fato"], grande["municipio"]), ("R$ 1.200.000,01 em 2", "ITABIRA; NAZARENO"))
        self.assertEqual([s["prioridade"] for s in sb.linhas("event_scores")], ["A", "D"])
        prova = next(x["trecho_literal"] for x in sb.linhas("evidencias") if x["event_id"] == grande["id"] and x["campo_sustentado"] == "registro_da_fonte")
        self.assertEqual([json.loads(x)["id"] for x in prova.split("\n")], [1, 2])          # a cobrança do Pará não entra
        r = rodar(sb, itens[::-1], **cfg)                                                    # a ordem da fonte não é novidade
        self.assertEqual((r["identicos"], r["atualizados"], r["novidades"]), (2, 0, []))
        r = rodar(sb, itens + [cobranca(6, a, "1,00")], **cfg)
        self.assertEqual((r["identicos"], r["atualizados"], r["novidades"][0]["id_evento"]), (1, 1, grande["id_evento"]))
        r = rodar(sb, itens + [cobranca(6, a, "a definir")], **cfg)                           # parcela ilegível não vira total menor
        self.assertEqual([p["motivo"] for p in r["pendencias"]], ["soma_ilegivel:valor"])
        r = rodar(sb, itens[2:], **cfg)                                                       # a empresa ficou sem cobrança em Minas
        self.assertEqual((r["atualizados"], r["descartados"]), (1, 1))
        zerado = json.loads([x for x in sb.linhas("evidencias") if x["event_id"] == grande["id"]][-1]["trecho_literal"])
        self.assertEqual(zerado, {"quantidade": 0, "valor": "0,00"})
        self.assertEqual((len(sb.linhas("events")), ev[grande["id_evento"]]["titulo_fato"]), (2, "R$ 1.200.000,01 em 2"))

    def test_leitura_incompleta_nao_vira_total(self):
        r = Regra(id="regra", versao=1, nome="R", tipo_evento="t", empresa=EMP, carteira=CART, fonte=FONTE,
                  config={**CONFIG, "agrupar": {"juntar": ["processo"]}})
        reg = eg.adaptadores.Registro({"id": 1, "nivel": "Nível 1", "processo": "P", "data": ""}, "u", "h", "{}")
        a = eg.avaliar_registros(r, eg.adaptadores.Captura([reg], completa=False), HOJE)[0][1]
        self.assertEqual((a.situacao, a.motivo), ("pendencia", "leitura_incompleta"))

    def test_prova_do_grupo_nao_corta_registro(self):
        membros = [eg.adaptadores.Registro({}, "u", "h", str(i % 10) * 1500) for i in range(5)]
        partes = [t for _, t in eg._trechos(SimpleNamespace(config=CONFIG), membros)]
        self.assertEqual([len(p) for p in partes], [3001, 3001, 1500])
        self.assertEqual("\n".join(partes).split("\n"), [m.trecho for m in membros])


if __name__ == "__main__":
    unittest.main()
