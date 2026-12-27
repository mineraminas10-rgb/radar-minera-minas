"""Execução das regras genéricas do começo ao fim, com banco em memória e respostas montadas aqui."""
import json
import unittest
from datetime import date, timedelta
from types import SimpleNamespace

import execucao_generica as eg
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


if __name__ == "__main__":
    unittest.main()
