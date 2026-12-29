"""RAD-002: rodada diária do M9A completa, com banco em memória. Sem ato novo da ANM, nada do evento é regravado."""
import copy
import os
import random
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "comum"))
sys.path.insert(0, AQUI)
import db_writer  # noqa: E402
import ingestao_scm  # noqa: E402
import main as m  # noqa: E402
from banco_falso import Banco  # noqa: E402
from test_ingestao_blocos import escrever  # noqa: E402
from test_main_run import ENV_OK, REG_OK  # noqa: E402

HOJE = date(2026, 12, 29)
CADUCIDADE = ["1", "2024-08-05", "Declara a caducidade do alvará de pesquisa.", ""]
CESSAO = ["2", "2026-12-28", "Averba a cessão total dos direitos minerários.", ""]
VIGIADAS = ("event_scores", "evidencias", "timeline_processual", "events")


def dump(d, atos, substancias=("OURO", "TERRAS RARAS", "NIÓBIO")):
    P = "830.791/2020"
    escrever(d, "Evento.txt", [["1", "AUT PESQ/TAH - DECLARAÇÃO CADUCIDADE ALVARÁ PESQUISA PUBL"], ["2", "AUT PESQ/TRANSF DIREITOS -CESSÃO TOTAL EFETIVADA"]])
    escrever(d, "Processo.txt", [[P, "1", "2020", "1", "n", "1", "1", "1", "1", "2020-01-01", "2020-01-01", "1998,99"]])
    escrever(d, "Municipio.txt", [["1", "Tapira", "MG"]])
    escrever(d, "ProcessoMunicipio.txt", [[P, "1"]])
    escrever(d, "Substancia.txt", [[str(i), s] for i, s in enumerate(sorted(substancias))])
    escrever(d, "ProcessoSubstancia.txt", [[P, str(sorted(substancias).index(s)), "1", "", "2020-01-01", ""] for s in substancias])
    escrever(d, "Pessoa.txt", [["1", "11111111000111", "J", "EMPRESA DE TESTE LTDA"]])
    escrever(d, "ProcessoPessoa.txt", [[P, "1", "1", "", "", "", "2020-01-01", ""]])
    escrever(d, "ProcessoEvento.txt", [[P, a[0], a[1], a[2], a[3]] for a in atos])


class TestSemFatoNovo(unittest.TestCase):
    def setUp(self):
        self.banco = Banco()
        for alvo, valor in {
            "buscar_fonte": lambda sb, **k: {"id": "SRC", "empresa_id": "EMP", "carteira_id": "CART"},
            "criar_execucao": lambda *a, **k: "EXEC", "finalizar_execucao": lambda *a, **k: None,
            "registrar_log_coleta": lambda *a, **k: None, "buscar_regra_evento": lambda *a, **k: None,
            "buscar_antecedentes_m9a": lambda *a, **k: [], "gravar_checklist_editorial": lambda *a, **k: {},
            "gravar_job_enriquecimento": lambda *a, **k: None, "upsert_m9a_estado": lambda *a, **k: None,
            "_escopo": lambda: mock.Mock(carteira_da_execucao=lambda *a: "CART")}.items():
            p = mock.patch.object(db_writer, alvo, valor)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(m.carteira_config, "carregar", lambda sb, **k: {
            "nome": "Carteira teste", "bandas": {"A": 80.0, "B": 60.0, "C": 35.0}, "pesos": [], "criterios": {}})
        p.start()
        self.addCleanup(p.stop)

    def rodar(self, atos, hoje=HOJE, **k):
        with tempfile.TemporaryDirectory() as d:
            dump(d, atos, **{x: k.pop(x) for x in ("substancias",) if x in k})
            r = m.run(d, sb=self.banco, env=ENV_OK, hoje=hoje, registro_download=REG_OK, **k)
        self.assertEqual([x for x in r["resultados"] if "erro" in x], [])
        return r["resumo"]

    def foto(self):
        return copy.deepcopy({t: self.banco.linhas(t) for t in VIGIADAS})

    def test_dia_seguinte_sem_ato_novo_nao_grava_nada(self):
        self.assertEqual(self.rodar([CADUCIDADE])["novos"], 1)
        antes = self.foto()
        self.assertTrue(antes["event_scores"])
        r = self.rodar([CADUCIDADE], hoje=date(2026, 12, 30))
        self.assertEqual((r["novos"], r["atualizados"], r["preservados"]), (0, 0, 1))
        self.assertEqual(self.foto(), antes)

    def test_ordem_das_substancias_no_arquivo_nao_muda_nota_nem_cria_outro_evento(self):
        ordem = ["OURO", "TERRAS RARAS", "NIÓBIO"]
        self.rodar([CADUCIDADE], substancias=ordem)
        antes = self.foto()
        for semente in range(3):
            random.Random(semente).shuffle(ordem)
            self.rodar([CADUCIDADE], substancias=ordem)
        self.assertEqual(self.foto(), antes)

    def test_ato_ja_guardado_com_outra_identidade_nao_vira_outro_evento(self):
        """Evento antigo, com uma só das substâncias na identidade (o caso do processo 830.791/2020)."""
        self.rodar([CADUCIDADE], substancias=["TERRAS RARAS"])
        antes = self.foto()
        r = self.rodar([CADUCIDADE])
        self.assertEqual((r["novos"], len(r["atos_ja_em_outro_evento"])), (0, 1))
        self.assertEqual(self.foto(), antes)

    def test_atos_diferentes_no_mesmo_despacho_nao_se_confundem(self):
        despacho = "Arquivo: rel_226-2024_COCAU.txt - Data 05/08/2024 17:00:06"
        self.rodar([["1", "2024-08-05", despacho, ""]], substancias=["OURO"])
        r = self.rodar([["1", "2024-08-05", despacho, ""], ["2", "2024-08-05", despacho, ""]], substancias=["OURO"])
        self.assertEqual(r["novos"] + r["atualizados"], 1)
        r = self.rodar([["1", "2024-08-05", despacho, ""], ["2", "2024-08-05", despacho, ""]], substancias=["OURO"])
        self.assertEqual(r["novos"] + r["atualizados"], 0)

    def test_ato_novo_do_mesmo_processo_entra(self):
        self.rodar([CADUCIDADE])
        r = self.rodar([CADUCIDADE, CESSAO])
        self.assertEqual((r["novos"], r["preservados"]), (1, 1))
        self.assertEqual(len(self.banco.linhas("events")), 2)

    def test_ato_novo_do_mesmo_caso_so_acrescenta_o_que_faltava(self):
        antigo = ["1", "2026-05-01", "Guia de Utilização Nº 61/2026 emitida.", ""]
        prorrogada = ["1", "2026-12-28", "Prorroga a Guia de Utilização Nº 61/2026.", ""]
        self.rodar([antigo])
        marcos = len(self.banco.linhas("timeline_processual"))
        evidencias = len(self.banco.linhas("evidencias"))
        r = self.rodar([antigo, prorrogada])
        self.assertEqual((r["novos"], r["atualizados"]), (0, 1))
        self.assertEqual(len(self.banco.linhas("timeline_processual")), marcos + 1)
        self.assertEqual(len(self.banco.linhas("evidencias")), 2 * evidencias)

    def test_recalculo_pedido_por_alguem_continua_regravando(self):
        self.rodar([CADUCIDADE])
        self.assertEqual(self.rodar([CADUCIDADE], somente_existentes=True)["atualizados"], 1)

    def test_todas_as_substancias_da_data_mais_recente(self):
        import pandas as pd
        ps = pd.DataFrame([["P", "1", "2020-01-01", ""], ["P", "2", "2024-01-01", ""], ["P", "3", "2024-01-01", None], ["P", "4", "2024-01-01", "2025-01-01"],
                           ["Q", "1", None, None]], columns=["DSProcesso", "IDSubstancia", "DTInicioVigencia", "DTFimVigencia"])
        s = pd.DataFrame([["1", "FERRO"], ["2", "OURO"], ["3", "AREIA"], ["4", "NIÓBIO"]], columns=["IDSubstancia", "NMSubstancia"])
        r = ingestao_scm._substancia_vigente(ps, s)
        self.assertEqual(dict(zip(r["DSProcesso"], r["substancia"])), {"P": "AREIA; OURO", "Q": "FERRO"})


if __name__ == "__main__":
    unittest.main()
