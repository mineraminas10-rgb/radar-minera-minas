"""Testes do M11 sem rede, sem banco e sem PDF (trechos literais do Diário de 20/11 e 4/12/2026).

O teste com os PDFs reais roda só se a variável M11_PDFS apontar para a pasta com L20261120.pdf e L20261204.pdf.

    cd coletores/m11_legislativo_almg
    python -m unittest -v test_m11.py
"""
import json
import os
import sys
import tempfile
import unittest
from collections import Counter

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import diario  # noqa: E402
import dossie  # noqa: E402
import main  # noqa: E402
import reconhecimento as r  # noqa: E402

CARTA = main.carregar_carta(main.CARTA_PADRAO)
ATOS = CARTA["modulos"]["M11"]["atos"]
PL = "PL-6309-2026"

# Trechos literais (quebras de linha do PDF mantidas), uma "página" por item.
DL_20_11 = [
    "Sumário: Comparecimento – Abertura – 1ª Parte: 1ª Fase (Expediente): Atas – Correspondência: Mensagem nº 305/2026\n"
    "(encaminhando o Projeto de Lei nº 6.309/2026), do governador do Estado; Ofícios",
    "– O deputado Vitório Júnior, 2º-secretário, nas funções de 1º-secretário, lê a seguinte correspondência:\n"
    "MENSAGEM Nº 305/2026\nBelo Horizonte, 14 de novembro de 2026.\n"
    "PROJETO DE LEI Nº 6.309/2026\nDesafeta as áreas que especifica.\n"
    "Página 7 de 125 www.almg.gov.br\nSexta-feira, 20 de novembro de 2026",
]
DL_04_12 = [
    "ATA DA 20ª REUNIÃO EXTRAORDINÁRIA DA COMISSÃO DE CONSTITUIÇÃO E JUSTIÇA\n"
    "Após votação, é aprovado o requerimento da deputada Maria Clara Marra em que\n"
    "solicita sejam apreciados em primeiro lugar da ordem do dia os Projetos de Lei nºs 6.309, 6.027, 6.232 e 5.616/2026; e são aprovados\n"
    "os requerimentos do deputado Doutor Jean Freire em que solicita sejam retirados da pauta os Projetos de Lei nºs 2.599/2024 e 5.616 e\n"
    "6.309/2026. Na fase de discussão do parecer do relator.",
    "O Projeto de Lei nº 6.309/2026 é retirado da pauta por\n"
    "determinação do presidente da comissão por não cumprir pressupostos regimentais.",
    "Cumprida a finalidade da reunião, a presidência agradece a presença de todos, convoca os membros da comissão para "
    "apreciar os Projetos de Lei nºs 3.772/2025, 6.309, 6.310 e 6.329/2026, no 1º turno, determina a lavratura da ata e encerra os trabalhos.",
    "ATA DA 18ª REUNIÃO EXTRAORDINÁRIA DA COMISSÃO DE ADMINISTRAÇÃO PÚBLICA\n"
    "Durante o encaminhamento da\nvotação do requerimento do deputado João Magalhães em que solicita seja o Projeto de Lei nº 6.309/2026 apreciado em último lugar\n"
    "na pauta, a reunião é suspensa por tempo indeterminado. Reabertos os trabalhos, a presidência retira por falta de pressupostos\n"
    "regimentais todos os projetos constantes na pauta. A presidência agradece a presença de todos.",
    "ATA DA 19ª REUNIÃO ORDINÁRIA DA COMISSÃO DE SAÚDE\n"
    "Reabertos os trabalhos, a presidência retira por falta de pressupostos regimentais todos os projetos constantes na pauta.",
]


def _rodar(paginas, data, filtro=frozenset({PL})):
    d = diario.montar(paginas, data, f"L{data.replace('-', '')}.pdf")
    return r.reconhecer(d, ATOS, set(filtro))


class TestNumeros(unittest.TestCase):
    def test_lista_com_ano_no_fim(self):
        ps = r.proposicoes_em("os Projetos de Lei nºs 6.309, 6.027, 6.232 e 5.616/2026; e")
        self.assertEqual([p.id for p in ps], ["PL-6309-2026", "PL-6027-2026", "PL-6232-2026", "PL-5616-2026"])

    def test_lista_com_dois_anos(self):
        ps = r.proposicoes_em("os Projetos de Lei nºs 2.599/2024 e 5.616 e 6.309/2026.")
        self.assertEqual([p.id for p in ps], ["PL-2599-2024", "PL-5616-2026", "PL-6309-2026"])

    def test_caixa_alta_e_complementar(self):
        self.assertEqual(r.proposicoes_em("PROJETO DE LEI Nº 6.309/2026")[0].id, PL)
        self.assertEqual(r.proposicoes_em("Projeto de Lei Complementar nº 96/2026")[0].id, "PLC-96-2026")

    def test_numero_sem_ano_fica_de_fora(self):
        self.assertEqual(r.proposicoes_em("o Projeto de Lei nº 6.309 em pauta"), [])


class TestAtos(unittest.TestCase):
    def test_abertura_e_vinculo_mensagem(self):
        atos, vinc = _rodar(DL_20_11, "2026-11-20")
        self.assertEqual([(a.tipo, a.pagina) for a in atos], [("sumario", 1), ("publicacao_texto", 2)])
        self.assertEqual([(m, p.id, pg) for m, p, pg in vinc], [("305/2026", PL, 1)])

    def test_tres_retiradas_distintas(self):
        atos, _ = _rodar(DL_04_12, "2026-12-04")
        retiradas = [(a.pagina, a.vinculo) for a in atos if a.tipo == "retirada_pauta"]
        self.assertEqual(retiradas, [(1, "citacao_direta"), (2, "citacao_direta"), (4, "contexto_da_reuniao")])

    def test_convocacao_e_ordem_de_pauta_nao_sao_retirada(self):
        atos, _ = _rodar(DL_04_12, "2026-12-04")
        tipos = Counter(a.tipo for a in atos)
        self.assertEqual(tipos["convocacao"], 1)
        self.assertEqual(tipos["requerimento_ordem_pauta"], 2)

    def test_retirada_coletiva_nao_vaza_para_outra_ata(self):
        # A 5ª página é outra ata, sem o PL 6.309: a retirada coletiva dela não pode contar.
        atos, _ = _rodar(DL_04_12, "2026-12-04")
        self.assertFalse(any(a.pagina == 5 for a in atos))

    def test_cabecalho_e_rodape_saem_do_texto(self):
        d = diario.montar(DL_20_11, "2026-11-20")
        self.assertNotIn("Página 7 de 125", d.texto)
        self.assertNotIn("Sexta-feira, 20 de novembro", d.texto)


class TestDossie(unittest.TestCase):
    def _dossies(self, contadores, dossies=None):
        dossies = {} if dossies is None else dossies
        for pags, data in ((DL_20_11, "2026-11-20"), (DL_04_12, "2026-12-04")):
            atos, vinc = _rodar(pags, data)
            dossie.acrescentar(dossies, data, f"L{data}.pdf", atos, vinc, contadores)
        dossie.fechar(dossies)
        return dossies

    def test_aceite_fi02(self):
        res = dossie.resumo(self._dossies(Counter()), [PL])[PL]
        self.assertEqual((res["dossies"], res["retiradas"], res["duplicados"], res["atos_sem_pagina"]), (1, 3, 0, 0))
        self.assertEqual(res["aberto_em"]["diario"], "2026-11-20")

    def test_rodar_de_novo_nao_duplica(self):
        c = Counter()
        d = self._dossies(c)
        n = len(d[PL]["atos"])
        c2 = Counter()
        self._dossies(c2, d)
        self.assertEqual(len(d[PL]["atos"]), n)
        self.assertEqual(c2["atos_novos"], 0)
        self.assertEqual(c2["atos_ja_existentes"], n)


class TestSeguranca(unittest.TestCase):
    def test_sem_banco_e_obrigatorio(self):
        self.assertEqual(main.main(["--pdfs", ".", "--saida", "x.json"]), 2)

    def test_carta_invalida_bloqueia(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruim = dict(CARTA, modulos={"M11": {"atos": dict(ATOS, atos_retirada_pauta=[])}})
            caminho = os.path.join(tmp, "c.json")
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump(ruim, f)
            with self.assertRaises(SystemExit):
                main.carregar_carta(caminho)


@unittest.skipUnless(os.environ.get("M11_PDFS"), "defina M11_PDFS com a pasta dos PDFs do Diário")
class TestPdfsReais(unittest.TestCase):
    def test_gabarito_pl_6309(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = main.run(os.environ["M11_PDFS"], ["2026-11-20", "2026-12-04"], [PL], "indisponivel",
                         os.path.join(tmp, "s1.json"))
            res = s["resumo"][PL]
            self.assertEqual((res["dossies"], res["retiradas"], res["duplicados"]), (1, 3, 0))
            self.assertEqual(res["retiradas_paginas"], ["2026-12-04 p.73", "2026-12-04 p.75", "2026-12-04 p.80"])


if __name__ == "__main__":
    unittest.main()
