"""Regras do lote de temas (28/12/2026) contra linhas copiadas dos arquivos abertos da ANM no mesmo dia. Sem rede."""
import csv
import io
import json
import os
import unittest
from datetime import date

import motor_regras

AQUI = os.path.dirname(os.path.abspath(__file__))
BANDAS = {"A": 70, "B": 50, "C": 30}
HOJE = date(2026, 12, 28)
with open(os.path.join(AQUI, "..", "..", "cartas", "regras", "minera-minas-20261228-temas.json"), encoding="utf-8") as f:
    LOTE = json.load(f)
CONFIG = {r["config"]["chave"]: r["config"] for r in LOTE["regras"] if "config" in r}

AMB = """"Ano base","UF","Substância Mineral","Quantidade Produção - Minério ROM (t)","Quantidade Contido","Unidade de Medida - Contido","Quantidade Venda (t)","Valor Venda (R$)"
"2025","MG","Níquel",",000000",",000000000000000","t","0","0"
"2025","MG","Ferro","449303500,260000","205427461,100000000000000","t","16504368,540000001","985807507,32999992"
"2025","MG","Nióbio","7064837,000000","175552,951000000000000","t","0","0"
"2025","MG","Lítio","1981313,670000","23779,300000000000000","t","0","0"
"""
SOPLE = """Rodada;NumeroArea;ProcessoMinerario;Situacao;Modalidade;RegimeDisponibilidade;Municipio;UnidadeFederacao;AreaPoligonal;ValorLanceVencedorReais;NomeVencedor;CpfCnpjVencedor
8;131;300118/2020;Arrematada;Leilão - Proposta Fechada;Pesquisa;OURO PRETO;Minas Gerais;28085,00;2592800,00;3D MINERALS LTDA;556.**.***/****91
8;133;300120/2020;Arrematada;Leilão - Proposta Fechada;Pesquisa;DESTERRO DE ENTRE RIOS;Minas Gerais;165836,00;483000,00;3D MINERALS LTDA;556.**.***/****91
8;38;831537/2003;Conquistada;Leilão - Proposta Fechada;Lavra-Concessão;SERRANIA;Minas Gerais;4985,00;0,00;MINERACAO SERRA GRANDE LTDA;188.**.***/****69
"""


def linhas(chave, texto):
    cap = CONFIG[chave]["captura"]
    leitor = csv.DictReader(io.StringIO(texto), delimiter=cap["separador"])
    assert set(cap["campos"].values()) <= set(leitor.fieldnames), set(cap["campos"].values()) - set(leitor.fieldnames)
    return [{n: linha[c] for n, c in cap["campos"].items()} for linha in leitor]


def avaliar(config, campos):
    return motor_regras.avaliar(config, campos, BANDAS, HOJE)


class TestRegrasDosTemas(unittest.TestCase):
    def test_entram_so_como_rascunho_com_tema_declarado(self):
        self.assertEqual({t for c in CONFIG.values() for t in c["temas"]},
                         {"descaracterizacao", "normas-minerarias", "investimentos-e-negocios", "minerais-criticos"})
        for c in CONFIG.values():
            self.assertEqual(motor_regras.erros_regra_generica(c), [])
        self.assertEqual({r["chave"]: (r["versao"], r["temas"]) for r in LOTE["regras"] if "chave" in r},
                         {"outorgas-igam": (2, ["outorgas-de-agua"]), "pautas-copam-cmi": (2, ["copam-cmi"])})

    def test_minerais_criticos_deixa_fora_ferro_e_producao_zerada(self):
        fora = [l["substancia"] for l in linhas("producao-minerais-criticos", AMB)
                if avaliar(CONFIG["producao-minerais-criticos"], l).situacao != "selecionado"]
        self.assertEqual(fora, ["Níquel", "Ferro"])
        a = avaliar(CONFIG["producao-minerais-criticos"], linhas("producao-minerais-criticos", AMB)[3])
        self.assertEqual((a.campos_evento["titulo_fato"], a.pontos), ("Produção de Lítio em Minas no ano-base 2025", 55))

    def test_leilao_nao_traz_rodada_antiga_nem_pessoa_fisica(self):
        config, lote = CONFIG["areas-arrematadas-anm"], linhas("areas-arrematadas-anm", SOPLE)
        self.assertEqual([avaliar(config, l).situacao == "selecionado" for l in lote], [False] * 3)
        nova = {**lote[0], "rodada": "9"}
        self.assertEqual(avaliar(config, {**nova, "quantidade": 1}).situacao, "selecionado")
        self.assertNotEqual(avaliar(config, {**nova, "quantidade": 1, "documento": "***.123.456-**"}).situacao, "selecionado")
        soma, _ = motor_regras.combinar(config, [nova, {**lote[1], "rodada": "9"}])[:2]
        self.assertIn("3D MINERALS LTDA", json.dumps(soma, ensure_ascii=False, default=str))

    def test_descaracterizacao_so_minas_e_so_em_andamento(self):
        config = CONFIG["descaracterizacao-sigbm"]
        base = {n: "" for n in config["captura"]["campos"]}
        base.update(id="1", nome="B1", municipio="ITABIRA", uf="MG", situacao="Em Descaracterização", descaracterizacao="Executivo",
                    nivel="Sem emergência", dano="Alto", inicio_obra="23/07/2026")
        a = avaliar(config, base)
        self.assertEqual((a.situacao, a.pontos), ("selecionado", 25))
        self.assertNotEqual(a.hash_novidade, avaliar(config, {**base, "conclusao": "01/12/2026"}).hash_novidade)
        for troca in ({"uf": "PA"}, {"situacao": "Ativa"}):
            self.assertNotEqual(avaliar(config, {**base, **troca}).situacao, "selecionado")

    def test_normas_descarta_consulta_antiga(self):
        config = CONFIG["normas-participa-anm"]
        base = {n: "" for n in config["captura"]["campos"]}
        base.update(codigo="TS12021", numero="1/2021", inicio="19/01/2021 00:00:00", situacao="Encerrado", tipo="Tomada de Subsídio", resumo="x")
        self.assertNotEqual(avaliar(config, base).situacao, "selecionado")
        a = avaliar(config, {**base, "inicio": "10/12/2026 00:00:00", "tipo": "Consulta Pública"})
        self.assertEqual((a.situacao, a.pontos), ("selecionado", 50))


if __name__ == "__main__":
    unittest.main()
