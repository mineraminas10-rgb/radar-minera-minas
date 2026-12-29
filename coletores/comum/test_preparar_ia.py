"""Testes da preparação sem custo da IA assistida (preparar_ia.py). Sem rede, banco ou IA.

Rodar (a partir de coletores/comum):  python -m unittest -v test_preparar_ia.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preparar_ia as p  # noqa: E402


class TestVersaoDoPrompt(unittest.TestCase):
    def setUp(self):
        self.raiz = tempfile.mkdtemp()
        for rel in ("index.html", "supabase/functions/_shared/prompts.ts", "supabase/functions/tests/prompts_congelados.json"):
            os.makedirs(os.path.dirname(os.path.join(self.raiz, rel)) or self.raiz, exist_ok=True)
            shutil.copy(os.path.join(p.RAIZ, rel), os.path.join(self.raiz, rel))

    def tearDown(self):
        shutil.rmtree(self.raiz)

    def trocar(self, rel, antes, depois):
        arq = os.path.join(self.raiz, rel)
        with open(arq, encoding="utf-8") as f:
            s = f.read()
        self.assertIn(antes, s)
        with open(arq, "w", encoding="utf-8") as f:
            f.write(s.replace(antes, depois))

    def test_repositorio_atual_passa(self):
        self.assertEqual(p.checar_prompts(self.raiz), [])

    def test_site_pedindo_versao_inexistente_bloqueia(self):
        self.trocar("index.html", "m8: 'M8_ANALISE_EDITORIAL_V6'", "m8: 'M8_ANALISE_EDITORIAL_V7'")
        erros = p.checar_prompts(self.raiz)
        self.assertTrue(any("M8_ANALISE_EDITORIAL_V7" in e and "prompts.ts" in e for e in erros), erros)

    def test_versao_sem_hash_congelado_bloqueia(self):
        arq = os.path.join(self.raiz, "supabase/functions/tests/prompts_congelados.json")
        with open(arq, encoding="utf-8") as f:
            d = json.load(f)
        d.pop("M9A_ANALISE_EDITORIAL_V6")
        with open(arq, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertTrue(any("congelado" in e for e in p.checar_prompts(self.raiz)))

    def test_versao_inativa_no_catalogo_bloqueia(self):
        self.trocar("supabase/functions/_shared/prompts.ts",
                    "{ nome: 'M6_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm6', operacao: 'analise_editorial', ativo: true",
                    "{ nome: 'M6_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm6', operacao: 'analise_editorial', ativo: false")
        self.assertTrue(any("M6_ANALISE_EDITORIAL_V6" in e for e in p.checar_prompts(self.raiz)))


class TestFila(unittest.TestCase):
    EV = [{"id": "e1", "id_evento": "A1", "modulo": "M8_acidentes_ambientais"},
          {"id": "e2", "id_evento": "A2", "modulo": "M8_acidentes_ambientais"},
          {"id": "e3", "id_evento": "A3", "modulo": "M9A_anm_movimentacoes"},
          {"id": "e4", "id_evento": "A4", "modulo": "M6_outorgas"}]
    ELIG = [{"event_id": "e1", "elegivel": True}, {"event_id": "e2", "elegivel": True},
            {"event_id": "e3", "elegivel": True}, {"event_id": "e4", "elegivel": False}]

    def test_faixa_d_nunca_entra_na_fila_da_ia(self):
        sc = [{"event_id": "e1", "prioridade": "B"}, {"event_id": "e2", "prioridade": "D"}]
        f = p.montar_fila(self.EV, self.ELIG, sc)
        self.assertEqual([i["id_evento"] for i in f["pronto_para_ia"]], ["A1", "A3"])
        self.assertEqual([i["id_evento"] for i in f["faixa_d_so_clique_humano"]], ["A2"])
        self.assertEqual(f["dispensados_pre_ia"], 1)

    def test_resumo_separa_fato_novo_desdobramento_e_historico(self):
        elig = [{"event_id": "e1", "elegivel": True, "atualidade": {"classe": "fato_novo"}}, {"event_id": "e2", "elegivel": True, "atualidade": {"classe": "desdobramento"}},
                {"event_id": "e3", "elegivel": False, "atualidade": {"classe": "historico"}}, {"event_id": "e4", "elegivel": False, "atualidade": {"classe": "historico"}}]
        f = p.montar_fila(self.EV, elig, [])
        self.assertEqual(f["por_atualidade"], {"desdobramento": 1, "fato_novo": 1, "historico": 2})
        self.assertEqual([i["atualidade"] for i in f["pronto_para_ia"]], ["fato_novo", "desdobramento"])
        self.assertIn("historico 2", p.resumo_md("x", f, []))

    def test_banco_sem_a_classificacao_nao_mostra_atualidade(self):
        f = p.montar_fila(self.EV, self.ELIG, [])
        self.assertEqual(f["por_atualidade"], {})
        self.assertNotIn("Atualidade", p.resumo_md("x", f, []))

    def test_dois_scores_com_um_d_fica_do_lado_seguro(self):
        sc = [{"event_id": "e1", "prioridade": "B", "estagio": "final"}, {"event_id": "e1", "prioridade": "D", "estagio": "preliminar"}]
        f = p.montar_fila(self.EV, self.ELIG, sc)
        self.assertIn("A1", [i["id_evento"] for i in f["faixa_d_so_clique_humano"]])
        self.assertEqual(f["com_prioridades_diferentes"], ["A1"])

    def test_preparacao_nao_grava_nem_chama_ia(self):
        """O banco falso só aceita leitura: qualquer insert/update/delete ou chamada a outra RPC falha."""
        class Q:
            def __init__(s, dados): s.dados = dados
            def __getattr__(s, nome):
                if nome in ("insert", "update", "upsert", "delete"):
                    raise AssertionError(f"preparar_ia tentou {nome}")
                return lambda *a, **k: s
            def execute(s):
                class R: pass
                r = R(); r.data = s.dados; return r
        class SB:
            def table(s, nome):
                return Q(TestFila.EV if nome == "events" else [{"event_id": "e1", "prioridade": "A"}])
            def rpc(s, nome, args):
                if nome != "ia_elegibilidade_eventos_para_ia":
                    raise AssertionError(f"RPC não permitida: {nome}")
                return Q(TestFila.ELIG)
            def functions(s): raise AssertionError("não pode chamar edge function")
        f = p.ler_banco(SB(), "EMP")
        self.assertEqual(len(f["pronto_para_ia"]), 3)


if __name__ == "__main__":
    unittest.main()
