import ast
import copy
import pathlib
import unittest

# Carrega exclusivamente a função pura; importar db_writer exigiria SDK e configuração operacional.
SOURCE = pathlib.Path(__file__).with_name("db_writer.py")
tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
pure = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_coerencia_score_preliminar")
ns = {}
exec(compile(ast.Module(body=[pure], type_ignores=[]), str(SOURCE), "exec"), ns)
coerencia = ns["_coerencia_score_preliminar"]


class TestCoerenciaM9A(unittest.TestCase):
    def base(self):
        return dict(estagio="preliminar", versao_score="SCORE-M9A-V0.2", score_bruto=10,
                    score_normalizado=100, prioridade="A", piso_aplicado=8,
                    componentes={"elegibilidade_fila_editorial": {"selecionavel": False,
                    "motivo": "ato_de_titularidade_sem_impacto_publico_explicito"}})

    def test_bloqueada_zero_sem_mutar_original(self):
        linha = self.base()
        antes = copy.deepcopy(linha)
        nova = coerencia(linha)
        self.assertEqual(linha, antes)
        self.assertEqual((nova["score_bruto"], nova["score_normalizado"], nova["prioridade"]), (0, 0, "D"))
        self.assertEqual(nova["versao_score"], "SCORE-M9A-V0.2.1")
        self.assertEqual(nova["componentes"]["nota_preliminar_original"]["score_normalizado"], 100)
        self.assertIsNone(nova["piso_aplicado"])
        self.assertEqual(coerencia(nova), nova)

    def test_elegivel_intocada(self):
        linha = self.base()
        linha["componentes"]["elegibilidade_fila_editorial"]["selecionavel"] = True
        self.assertEqual(coerencia(linha), linha)

    def test_final_intocada(self):
        linha = self.base()
        linha["estagio"] = "final"
        self.assertEqual(coerencia(linha), linha)

    def test_score_editorial_intocado(self):
        linha = self.base()
        linha["score_relevancia"] = 90
        self.assertEqual(coerencia(linha), linha)

    def test_outro_motivo_intocado(self):
        linha = self.base()
        linha["componentes"]["elegibilidade_fila_editorial"]["motivo"] = "pendente_documento"
        self.assertEqual(coerencia(linha), linha)

    def test_outro_modulo_intocado(self):
        linha = self.base()
        linha["versao_score"] = "SCORE-M8-V1"
        self.assertEqual(coerencia(linha), linha)


if __name__ == "__main__":
    unittest.main()

