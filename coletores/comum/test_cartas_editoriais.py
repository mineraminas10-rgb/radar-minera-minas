"""Testes das 7 cartas editoriais da Mineraminas (validar_cartas.py --editoriais). Sem rede, banco ou IA.

Rodar (a partir de coletores/comum):  python -m unittest -v test_cartas_editoriais.py
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validar_cartas as vc  # noqa: E402

CARTA_1 = "carta-1-descoberta"
CARTA_2 = "carta-2-emergencias-geotecnia"


class TestCartasEditoriais(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for nome in os.listdir(vc.DIR_EDITORIAIS):
            shutil.copy(os.path.join(vc.DIR_EDITORIAIS, nome), self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def mexer(self, nome, funcao):
        arq = os.path.join(self.dir, f"{nome}.json")
        with open(arq, encoding="utf-8") as f:
            carta = json.load(f)
        funcao(carta)
        with open(arq, "w", encoding="utf-8") as f:
            json.dump(carta, f, ensure_ascii=False)

    def rodar(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = vc.main(["--editoriais", "--dir", self.dir])
        return codigo, saida.getvalue()

    def assertProblema(self, trecho):
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 1, saida)
        self.assertIn(trecho, saida)

    def test_cartas_do_repositorio_passam(self):
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0, saida)

    def test_todas_em_rascunho(self):
        for nome in os.listdir(vc.DIR_EDITORIAIS):
            with open(os.path.join(vc.DIR_EDITORIAIS, nome), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["status"], "rascunho", nome)

    def test_carta_ausente(self):
        os.remove(os.path.join(self.dir, f"{CARTA_2}.json"))
        self.assertProblema("carta editorial ausente")

    def test_fonte_aprovada_fora_dos_hosts_oficiais(self):
        self.mexer(CARTA_2, lambda c: c["fontes_aprovadas"].append(
            {"nome": "Portal de notícias", "url": "https://exemplo.com.br/noticia", "modulo": "M8"}))
        self.assertProblema("fora dos hosts oficiais")

    def test_destino_invalido(self):
        self.mexer(CARTA_2, lambda c: c["nao_entra"].append({"o_que": "x", "vai_para": 9}))
        self.assertProblema("destino precisa ser uma carta de 2 a 7")

    def test_destino_para_a_propria_carta(self):
        self.mexer(CARTA_2, lambda c: c["nao_entra"].append({"o_que": "x", "vai_para": 2}))
        self.assertProblema("não pode mandar para a própria carta")

    def test_roteamento_sem_caminho_para_uma_carta(self):
        self.mexer(CARTA_1, lambda c: c["roteamento"].update(
            regras=[r for r in c["roteamento"]["regras"] if r["carta"] != 7]))
        self.assertProblema("nenhuma regra leva às cartas [7]")

    def test_multa_por_acidente_vai_para_a_carta_5(self):
        # Decisão em aberto, mas o caso de referência precisa existir e apontar para a carta 5.
        with open(os.path.join(vc.DIR_EDITORIAIS, f"{CARTA_1}.json"), encoding="utf-8") as f:
            casos = json.load(f)["roteamento"]["casos_referencia"]
        self.assertTrue(any("Auto de infração" in c["descricao"] and c["carta_esperada"] == 5 for c in casos))

    def test_validacao_padrao_ignora_cartas_editoriais(self):
        # Uma carta editorial quebrada não pode bloquear a coleta.
        self.mexer(CARTA_2, lambda c: c.update(status="publicada"))
        self.assertProblema("status 'publicada'")
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            self.assertEqual(vc.main([]), 0, saida.getvalue())


if __name__ == "__main__":
    unittest.main()
