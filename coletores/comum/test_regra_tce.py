"""Régua das decisões do TCE-MG: o que pesa é o efeito da decisão; evento e palestra não entram. Títulos e resumos reais."""
import json
import os
import unittest
from datetime import date
from types import SimpleNamespace

import adaptadores as ad
import gerar_sementes_regras as g
import motor_regras as m
import regras_config

with open(os.path.join(g.DIR_REGRAS, "minera-minas-20270121-tce.json"), encoding="utf-8") as f:
    DADOS = json.load(f)
CFG = DADOS["regras"][0]["config"]
BANDAS = {"A": 80, "B": 60, "C": 35}
TERRAS = ("15/12/2026", "Falta de estudo sobre herança radioativa e escuta a comunidades tradicionais motivam suspensão de exploração de terras raras",
          "Com a confirmação da medida cautelar, os processos administrativos referentes às licenças de instalação permanecem suspensos.", "1111629406")
ANGLO = ("07/01/2026", "Presidente do TCE suspende licenciamento ambiental em Conceição do Mato Dentro por ameaçar comunidade quilombola",
         "suspendeu, liminarmente, o licenciamento do segundo alteamento da barragem de rejeitos do Sistema Minas-Rio, da mineradora Anglo American", "1")


def avaliar(data, titulo, resumo, ide="1", hoje=None):
    return m.avaliar(CFG, {"id": ide, "data": data, "titulo": titulo, "resumo": resumo}, BANDAS, hoje or m.data(data))


class TestRegraTce(unittest.TestCase):
    def test_valida_e_entra_desligada(self):
        self.assertEqual(regras_config.erros_config(CFG), [])
        sql = g.sql(DADOS, "minera-minas-20270121-tce.json")
        self.assertIn("1, false, 'rascunho'", sql)
        with open(os.path.join(g.DIR_SQL, g.nome_base(DADOS) + ".sql"), encoding="utf-8") as f:
            self.assertEqual(f.read(), sql)

    def test_decisao_com_efeito_vai_para_a_fila(self):
        a = avaliar(*TERRAS)
        self.assertEqual((a.pontos, a.prioridade, a.id_evento), (85, "A", "tce-mg-noticia-1111629406"))
        self.assertEqual((avaliar(*ANGLO).pontos, avaliar(*ANGLO).prioridade), (75, "B"))

    def test_decisao_sem_efeito_e_auditoria_ficam_para_avaliar(self):
        for t, r, pontos in (("TCEMG determina que Codemig apresente contas da Comipa", "contas da Companhia Mineradora do Pirocloro de Araxá", 40),
                             ("TCE aponta que municípios mineradores sofrem mais com doenças respiratórias", "Um levantamento realizado pelo Tribunal", 50),
                             ("Tribunal nega suspensão de licença de mineradora", "O pedido de cautelar citava barragem de rejeitos", 45)):
            a = avaliar("11/06/2025", t, r)
            self.assertEqual((a.pontos, a.prioridade), (pontos, "C"), t)

    def test_evento_e_assunto_alheio_nao_entram(self):
        for t, r in (("As terras raras e o tabuleiro geopolítico contemporâneo", "O painel contou com o assessor da Financiadora de Estudos e Projetos (Finep)"),
                     ("Mineração e tragédia de Brumadinho: reflexões do Junho Verde TCEMG", "palestra que abriu o evento"),
                     ("TCEMG suspende licitação bilionária da Copasa após indícios de irregularidades", "saneamento"),
                     ("Tribunal rejeita contas do município", "Abertura de créditos barra contas da Prefeitura")):
            self.assertEqual(avaliar("22/05/2026", t, r).situacao, "descartado", t)

    def test_noticia_antiga_nao_entra_ao_ligar(self):
        self.assertTrue(avaliar(*TERRAS, hoje=date(2027, 1, 4)).motivo.startswith("fora_da_janela"))

    def test_le_titulo_e_resumo_que_vem_no_bloco_seguinte(self):
        html = """<div class="conteudo"><h2>Você está aqui</h2><h2><span class="data-noticia-internas">15/12/2026  -  </span>
          <a href="/Falta.html/Noticia/1111629406">TCE suspende</a></h2><p><a href="/x">Resumo da decisão</a></p>
          <h2><span class="data-noticia-internas">01/12/2026  -  </span><a href="/Outra.html/Noticia/7">Sem resumo</a></h2></div>"""
        fonte = SimpleNamespace(get=lambda url, params=None, metodo_acesso=None: SimpleNamespace(corpo=html.encode(), url_final=url, registro={"hash": "h"}))
        r = ad.capturar("html-lista", CFG["captura"], "https://tce.mg.gov.br/Noticia/", fonte, date(2026, 12, 31)).registros
        self.assertEqual(r[0].campos, {"id": "1111629406", "data": "15/12/2026", "titulo": "TCE suspende", "resumo": "Resumo da decisão"})
        self.assertTrue(r[0].trecho.endswith("Resumo da decisão"))
        self.assertIsNone(r[1].campos["resumo"])


if __name__ == "__main__":
    unittest.main()
