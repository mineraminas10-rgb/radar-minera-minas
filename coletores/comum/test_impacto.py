"""Nota pelo impacto comprovado nas regras genéricas (RAD-077 a RAD-086): ato, porte e valor sozinhos valem zero."""
import copy
import unittest

import motor_regras as m
from test_motor_regras import BANDAS, HOJE, ITEM, REGRA

IMPACTO = {"campos": ["objeto"], "graus": {"grave": 80, "relevante": 65},
           "impactos": {"ambiental": [{"grau": "relevante", "termos": ["contaminou", "dano* ambienta*"]}],
                        "social": [{"grau": "grave", "termos": ["morte*"]}]},
           "causas": {"seguranca": ["barrage*"], "sancao": ["embarg*"]}, "negacoes": ["sem", "nao"],
           "ressalvas": ["risco*", "podera*"], "janela_negacao": 4, "ajuste_maximo": 20}


def regra(**impacto):
    r = copy.deepcopy(REGRA)
    r["filtros"]["incluir"] = []
    r["pontuacao"] = {"base": 0, "gatilhos": REGRA["pontuacao"]["gatilhos"], "redutores": [], "tetos": REGRA["pontuacao"]["tetos"], "pisos": [],
                      "impacto": {**IMPACTO, **impacto}}
    return r


def avaliar(objeto, r=None, **campos):
    a = m.avaliar(r or regra(), {**ITEM, "objeto": objeto, **campos}, BANDAS, HOJE)
    return a.pontos, a.componentes["impacto"]["resultado"], a.componentes["elegibilidade_fila_editorial"]["motivo"]


class TestImpacto(unittest.TestCase):
    def test_ato_e_valor_alto_sem_impacto_valem_zero(self):
        self.assertEqual(avaliar("licença deferida"), (0, "indeterminado", "abaixo_das_prioridades_da_fila"))

    def test_causa_sensivel_sem_consequencia_vai_para_apuracao_com_zero(self):
        for t in ("embargo da lavra", "obra em BARRAGENS", "TAC_barragem_x.pdf"):
            self.assertEqual(avaliar(t), (0, "a_apurar", "comprovar_causa_e_consequencia"), t)

    def test_impacto_possivel_nao_e_comprovado(self):
        self.assertEqual(avaliar("risco de dano ambiental")[:2], (0, "a_apurar"))
        self.assertEqual(avaliar("vistoria sem dano ambiental")[:2], (0, "indeterminado"))

    def test_impacto_comprovado_pontua_pelo_grau_e_o_ajuste_tem_limite(self):
        self.assertEqual(avaliar("contaminou o rio", valor="10")[:2], (65, "comprovado"))
        self.assertEqual(avaliar("contaminou o rio")[:2], (85, "comprovado"))              # o ajuste de 40 entra como 20
        self.assertEqual(avaliar("contaminou o rio e causou morte", valor="10")[:2], (80, "comprovado"))

    def test_teto_continua_valendo(self):
        self.assertEqual(avaliar("contaminou o rio", situacao="arquivado")[0], 40)

    def test_guarda_a_prova(self):
        a = m.avaliar(regra(), {**ITEM, "objeto": "lama contaminou o rio"}, BANDAS, HOJE)
        self.assertEqual([(p["termo"], p["origem"]) for p in a.componentes["impacto"]["provas"]], [("contaminou", "objeto")])

    def test_regra_sem_o_bloco_continua_igual(self):
        a = m.avaliar(REGRA, ITEM, BANDAS, HOJE)
        self.assertEqual((a.pontos, "impacto" in a.componentes), (90, False))

    def test_configuracao_e_conferida(self):
        self.assertEqual(m.erros_regra_generica(regra()), [])
        for ruim in ({"campos": ["inexistente"]}, {"graus": {}}, {"impactos": {"moral": []}}, {"negacoes": []}, {"ajuste_maximo": 200}, {"causas": {"x": []}},
                     {"impactos": {"social": [{"grau": "nenhum", "termos": ["x"]}]}}):
            self.assertTrue(m.erros_regra_generica(regra(**ruim)), ruim)
        for bloco in ({"base": 10}, {"pisos": REGRA["pontuacao"]["pisos"]}):
            r = regra()
            r["pontuacao"].update(bloco)
            self.assertTrue(m.erros_regra_generica(r), bloco)


if __name__ == "__main__":
    unittest.main()
