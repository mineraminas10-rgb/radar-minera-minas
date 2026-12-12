"""Testes da validação bloqueante das cartas (validar_cartas.py). Sem rede, banco ou IA.

Rodar (a partir de coletores/comum):  python -m unittest -v test_validar_cartas.py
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


class TestValidarCartas(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        for nome in os.listdir(vc.DIR_PADRAO):
            shutil.copy(os.path.join(vc.DIR_PADRAO, nome), self.dir)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def mexer(self, tema, funcao):
        arq = os.path.join(self.dir, f"{tema}.json")
        with open(arq, encoding="utf-8") as f:
            carta = json.load(f)
        funcao(carta)
        with open(arq, "w", encoding="utf-8") as f:
            json.dump(carta, f, ensure_ascii=False)

    def rodar(self):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = vc.main(["--dir", self.dir])
        return codigo, saida.getvalue()

    def assertBloqueia(self, trecho):
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 1, saida)
        self.assertIn("BLOQUEADO", saida)
        self.assertIn(trecho, saida)

    def test_cartas_do_repositorio_passam(self):
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("OK", saida)

    def test_carta_ausente_bloqueia(self):
        os.remove(os.path.join(self.dir, "outorgas-agua.json"))
        self.assertBloqueia("outorgas-agua: carta obrigatória ausente")

    def test_json_quebrado_bloqueia(self):
        with open(os.path.join(self.dir, "descoberta.json"), "w", encoding="utf-8") as f:
            f.write("{ isto não é json")
        self.assertBloqueia("descoberta: JSON inválido")

    def test_tema_trocado_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c.update(tema="acidentes-ambientais"))
        self.assertBloqueia("não bate com o nome do arquivo")

    def test_status_desconhecido_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c.update(status="publicada"))
        self.assertBloqueia("status 'publicada'")

    def test_termo_repetido_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c["modulos"]["M6"]["vinculo"]["termos_mineral"].append("Mina "))
        self.assertBloqueia("termo repetido")

    def test_lista_vazia_bloqueia(self):
        self.mexer("acidentes-ambientais", lambda c: c["modulos"]["M8"]["gravidade"].update(termos_curso_dagua=[]))
        self.assertBloqueia("termos_curso_dagua: precisa ser uma lista")

    def test_peso_negativo_bloqueia(self):
        self.mexer("direitos-minerarios", lambda c: c["modulos"]["M9A"]["score"]["pesos"].update(empresa_relevante=-1))
        self.assertBloqueia("peso precisa ser inteiro positivo")

    def test_redutor_positivo_bloqueia(self):
        self.mexer("acidentes-ambientais", lambda c: c["modulos"]["M8"]["score"]["redutores_vinculo"].update(acidente_rodoviario_comum=3))
        self.assertBloqueia("redutor precisa ser inteiro negativo")

    def test_limiar_fora_de_0_a_1_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c["modulos"]["M6"]["checklist"].update(limiar_grau_alta=75))
        self.assertBloqueia("limiar precisa estar entre 0 e 1")

    def test_limiar_alta_menor_que_media_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c["modulos"]["M6"]["checklist"].update(limiar_grau_alta=0.3))
        self.assertBloqueia("precisa ser maior que limiar_grau_media")

    def test_faixa_com_buraco_bloqueia(self):
        self.mexer("outorgas-agua", lambda c: c["modulos"]["M6"]["score"].update(faixas_pontos=[[80, 100, "A"], [60, 78, "B"], [35, 59, "C"], [0, 34, "D"]]))
        self.assertBloqueia("deixa buraco ou sobrepõe")

    def test_valor_valido_mas_diferente_do_codigo_bloqueia(self):
        """Estrutura certa, mas a carta diz uma coisa e o código faz outra: a coleta não pode rodar."""
        self.mexer("outorgas-agua", lambda c: c["modulos"]["M6"]["vinculo"]["termos_mineral"].append("garimpo novo"))
        self.assertBloqueia("paridade")


if __name__ == "__main__":
    unittest.main()
