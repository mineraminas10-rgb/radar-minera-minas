"""Motor das regras genéricas: filtros, janela, nota, tetos, identidade e validação. Sem rede e sem banco."""
import copy
import json
import os
import unittest
from datetime import date

import motor_regras as m

BANDAS = {"A": 85.0, "B": 65.0, "C": 45.0}
HOJE = date(2026, 12, 26)
REGRA = {
    "adaptador": "json-listagem",
    "captura": {"lista": ".", "campos": {"id": "id", "objeto": "o", "valor": "v", "data": "d", "situacao": "s", "doc": "c"}},
    "identidade": {"prefixo": "teste-item-", "campos": ["id"]},
    "filtros": {"incluir": [{"nome": "mineral", "campos": ["objeto"], "termos": ["mineração", "lavra"]}],
                "excluir": [{"nome": "teste", "campo": "situacao", "igual": ["teste"]}],
                "janela": {"campo": "data", "dias_atras": 30, "incluir_futuro": False, "sem_data": "pendencia"}},
    "novidade": {"vigiar": ["situacao", "valor"]},
    "evento": {"tipo_evento": "tipo_teste", "titulo": "Item {id}: {objeto}", "mapa": {"data_evento": "data", "cnpj": "doc"},
               "fixos": {"municipio": "Belo Horizonte"}, "url": "https://exemplo.gov.br/{id}"},
    "pontuacao": {"base": 50, "gatilhos": [{"nome": "alto", "quando": {"campo": "valor", "minimo": 1000}, "pontos": 40}],
                  "redutores": [{"nome": "sem_valor", "quando": {"campo": "valor", "preenchido": False}, "pontos": -20}],
                  "tetos": [{"nome": "arquivado", "quando": {"campo": "situacao", "igual": ["arquivado"]}, "maximo": 40}],
                  "pisos": [{"nome": "interdito", "quando": {"campos": ["objeto"], "termos": ["interdição"]}, "minimo": 70}]},
    "encaminhamento": {"status_inicial": "em_apuracao", "revisao_inicial": "Pendente", "prioridades_fila": ["A", "B"],
                       "ia": "clique_humano"},
}
ITEM = {"id": 7, "objeto": "Mineracao de ferro", "valor": "1.234,50", "data": "20/12/2026", "situacao": "aberto",
        "doc": "17.316.563/0001-96"}


def avaliar(regra=REGRA, **campos):
    return m.avaliar(regra, {**ITEM, **campos}, BANDAS, HOJE)


class TestAvaliacao(unittest.TestCase):
    def test_selecionado(self):
        a = avaliar()
        self.assertEqual((a.situacao, a.id_evento, a.pontos, a.prioridade), ("selecionado", "teste-item-7", 90, "A"))
        self.assertEqual(a.campos_evento["titulo_fato"], "Item 7: Mineracao de ferro")
        self.assertEqual(a.campos_evento["data_evento"], "2026-12-20")
        self.assertEqual(a.campos_evento["cnpj"], "17.316.563/0001-96")
        self.assertEqual(a.campos_evento["status_editorial"], "em_apuracao")
        self.assertTrue(a.componentes["elegibilidade_fila_editorial"]["selecionavel"])

    def test_cpf_nao_vai_para_o_evento(self):
        self.assertIsNone(avaliar(doc="123.456.789-09").campos_evento["cnpj"])

    def test_filtros_e_janela(self):
        for campos, situacao, motivo in (
                ({"objeto": "merenda"}, "descartado", "fora_do_criterio:mineral"),
                ({"situacao": "Teste"}, "descartado", "exclusao:teste"),
                ({"data": "2026-11-01"}, "descartado", "fora_da_janela:2026-11-01"),
                ({"data": "2027-01-02"}, "descartado", "data_futura:2027-01-02"),
                ({"data": None}, "pendencia", "sem_data:data"),
                ({"id": " "}, "pendencia", "sem_identidade:id")):
            with self.subTest(campos=campos):
                a = avaliar(**campos)
                self.assertEqual((a.situacao, a.motivo), (situacao, motivo))

    def test_redutor_teto_e_piso(self):
        self.assertEqual(avaliar(valor=None).pontos, 30)
        self.assertEqual(avaliar(situacao="arquivado").pontos, 40)
        a = avaliar(situacao="arquivado", objeto="Interdição de lavra")
        self.assertEqual((a.pontos, a.prioridade), (70, "B"))  # o piso prevalece sobre o teto

    def test_fora_da_fila_continua_registrado(self):
        a = avaliar(valor=10)
        self.assertEqual((a.situacao, a.prioridade), ("selecionado", "C"))
        self.assertFalse(a.componentes["elegibilidade_fila_editorial"]["selecionavel"])

    def test_novidade_so_olha_campos_vigiados(self):
        self.assertEqual(avaliar().hash_novidade, avaliar(objeto="Lavra de ferro").hash_novidade)
        self.assertNotEqual(avaliar().hash_novidade, avaliar(situacao="suspenso").hash_novidade)

    def test_numeros(self):
        for bruto, esperado in (("1.234,50", 1234.5), ("1234.5", 1234.5), ("R$ 2.000", 2000), (3, 3), ("abc", None), (True, None)):
            self.assertEqual(m.numero(bruto), esperado, bruto)

    def test_palavra_inteira(self):
        c = {"campos": ["objeto"], "termos": ["obra"], "palavra_inteira": True}
        self.assertFalse(m.atende(c, {"objeto": "manobra"}))
        self.assertTrue(m.atende(c, {"objeto": "a OBRA nova"}))


class TestValidacao(unittest.TestCase):
    def test_regra_valida(self):
        self.assertEqual(m.erros_regra_generica(REGRA), [])

    def _erro(self, caminho, valor):
        r = copy.deepcopy(REGRA)
        alvo = r
        for p in caminho[:-1]:
            alvo = alvo[p]
        alvo[caminho[-1]] = valor
        return " ".join(m.erros_regra_generica(r))

    def test_recusas(self):
        for caminho, valor, trecho in (
                (("encaminhamento", "ia"), "automatica", "IA automática não é permitida"),
                (("encaminhamento", "status_inicial"), "publicado", "status_inicial"),
                (("encaminhamento", "revisao_inicial"), "Aprovado", "Pendente"),
                (("identidade", "campos"), ["nao_existe"], "não é lido na captura"),
                (("evento", "mapa"), {"pre_release": "objeto"}, "não é campo de evento"),
                (("evento", "titulo"), "{sumiu}", "não é lido"),
                (("filtros", "incluir"), [{"campo": "valor", "minimo": 1, "maximo": 2}], "exatamente uma"),
                (("pontuacao", "gatilhos"), [{"nome": "x", "quando": {"campo": "valor", "minimo": 1}, "pontos": -5}], "positivo"),
                (("filtros", "janela"), {"campo": "data", "dias_atras": -1}, "janela")):
            with self.subTest(caminho=caminho):
                self.assertIn(trecho, self._erro(caminho, valor))


class TestSementes(unittest.TestCase):
    def test_todas_as_sementes_sao_validas(self):
        import gerar_sementes_regras
        import regras_config
        aqui = os.path.dirname(__file__)
        pastas = (os.path.join(aqui, "..", "..", "cartas", "regras"), os.path.join(aqui, "exemplos_regras"))
        total = 0
        for caminho in (os.path.join(p, n) for p in pastas for n in sorted(os.listdir(p))):
            with open(caminho, encoding="utf-8") as f:
                for r in json.load(f)["regras"]:
                    total += 1
                    cfg = gerar_sementes_regras.configuracao(r)
                    self.assertEqual(regras_config.erros_config(cfg), [], cfg["chave"])
        self.assertGreaterEqual(total, 7)


if __name__ == "__main__":
    unittest.main()
