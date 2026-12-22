"""Extrator M7 CMI contra HTML real de view-externo e texto da pauta (22/12/2026).

Prova: 2096 traz pauta + item 11.2 Timbopeba; pauta textual traz barragem Doutor e PA/SLA 1317/2023;
2096 e 2090 sem decisão (campo vazio, nunca inventada).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "comum"))

import extractor  # noqa: E402

HTML_2096 = r"""
<div class="reuniao-view">
  <h1 class="title-detalhes-reuniao">143ª RO da CMI (Continuação)</h1>
  <h4 class="data-detalhes-reuniao">23/12/2026</h4>
  <fieldset>
    <legend>Convocação</legend>
    <span class='text-muted'>Esta reunião não possui convocações.</span>
  </fieldset>
  <fieldset>
    <legend>Pauta</legend>
    <ul>
      <li><a href="/reunioes/uploads/4Ixdok3kuULxzUHYfLlEEXiKOQkTjd6p.pdf" target="_blank">Continuidade da 143ª RO da CMI de 18.12.2026.pdf</a></li>
    </ul>
  </fieldset>
  <fieldset>
    <legend>Documento(s) inerente(s) à pauta</legend>
    <table class="table table-bordered table-striped">
      <tbody>
        <tr>
          <td>Item 11.1 CSN Cimentos Brasil SA.pdf</td>
          <td>Pedro Leopoldo</td>
          <td><a class="btn btn-primary" href="/reunioes/uploads/TGUYj-w9o7X6-ejMeezz4T7D7FBXNVIv.pdf">Baixar</a></td>
        </tr>
        <tr>
          <td>Item 11.2 Vale S.A. - Mina de Timbopeba.pdf</td>
          <td>Ouro Preto</td>
          <td><a class="btn btn-primary" href="/reunioes/uploads/CLTsRNK7_aeO36z2sOiTFUEYo_e-nhD5.pdf">Baixar</a></td>
        </tr>
      </tbody>
    </table>
  </fieldset>
  <fieldset>
    <legend>Decisão</legend>
    <span class='text-muted'>Esta reunião não possui decisões.</span>
  </fieldset>
</div>
"""

HTML_2090_PAUTA = r"""
<div class="reuniao-view">
  <h1 class="title-detalhes-reuniao">143ª RO da CMI</h1>
  <h4 class="data-detalhes-reuniao">18/12/2026</h4>
  <fieldset>
    <legend>Pauta</legend>
    <ul>
      <li><a href="/reunioes/uploads/GXtQ8zXG5jkhkw7RlszyIHASfxY-WjHC.pdf" target="_blank">Pauta assinada da 143ª RO da CMI de 18.12.2026.pdf</a></li>
    </ul>
  </fieldset>
  <fieldset>
    <legend>Decisão</legend>
    <span class='text-muted'>Esta reunião não possui decisões.</span>
  </fieldset>
</div>
"""

HTML_COM_DECISAO = r"""
<fieldset>
  <legend>Decisão</legend>
  <ul>
    <li><a href="/reunioes/uploads/decisao-fake.pdf">Decisão da 1ª RO.pdf</a></li>
  </ul>
</fieldset>
"""

TEXTO_PAUTA_143 = (
    "Pauta da 143ª Reunião Ordinária da Câmara de Atividades Minerárias (CMI) "
    "Data: 18 de dezembro de 2026, às 9h. "
    "11. Processos Administrativos para exame de Licença de Operação Corretiva: "
    "11.1 CSN Cimentos Brasil S.A. - Mina Campinho - Pedro Leopoldo/MG - PA/Nº 00160/1997/016/2007. "
    "11.2 Vale S.A. - Mina de Timbopeba (Obras emergenciais para descaracterização da barragem Doutor) "
    "- Atividades e empreendimentos não listados ou não enquadrados em outros códigos, com supressão "
    "de vegetação primária ou secundária nativa pertencente ao bioma Mata Atlântica, em estágios médio "
    "e/ou avançado de regeneração, sujeita a EIA/Rima nos termos da Lei Federal nº 11.428, de 22 de "
    "dezembro de 2006, exceto árvores isoladas - Ouro Preto/MG - PA/SLA/Nº 1317/2023 - Classe 4 "
    "(Conforme Lei nº 21.972/2016, art. 14, inc. III, alínea b). Apresentação: DGR/PLS. "
    "12. Processo Administrativo para exame de Renovação da Licença de Operação: "
    "12.1 Belmont Mineração Ltda."
)


class TestExtratorView(unittest.TestCase):
    def test_2096_pauta_e_item_11_2_na_tabela(self):
        det = extractor.parse_view(HTML_2096, id_reuniao="2096")
        self.assertEqual(det.titulo, "143ª RO da CMI (Continuação)")
        self.assertEqual(det.data_iso, "2026-12-23")
        self.assertEqual(len(det.pautas), 1)
        self.assertIn("4Ixdok3kuULxzUHYfLlEEXiKOQkTjd6p.pdf", det.pautas[0].url)
        self.assertFalse(det.decisao.presente)
        nomes = [d.nome for d in det.documentos]
        self.assertIn("Item 11.2 Vale S.A. - Mina de Timbopeba.pdf", nomes)
        item = next(d for d in det.documentos if "11.2" in d.nome)
        self.assertEqual(item.municipio, "Ouro Preto")
        self.assertIn("CLTsRNK7_aeO36z2sOiTFUEYo_e-nhD5.pdf", item.url)

    def test_2090_pauta_assinada_sem_decisao(self):
        det = extractor.parse_view(HTML_2090_PAUTA, id_reuniao="2090")
        self.assertEqual(det.titulo, "143ª RO da CMI")
        self.assertEqual(det.data_iso, "2026-12-18")
        self.assertTrue(det.pautas[0].url.endswith("GXtQ8zXG5jkhkw7RlszyIHASfxY-WjHC.pdf"))
        self.assertFalse(det.decisao.presente)
        self.assertEqual(det.decisao.links, [])

    def test_decisao_presente_quando_ha_arquivo(self):
        det = extractor.parse_view(HTML_COM_DECISAO, id_reuniao="1")
        self.assertTrue(det.decisao.presente)
        self.assertEqual(len(det.decisao.links), 1)
        self.assertIn("decisao-fake.pdf", det.decisao.links[0].url)


# Trecho real da retificação da 142ª RO (SEI 153631031, 13/11/2026).
TEXTO_RETIFICACAO_142 = """Onde se lê:
(...)
9. Processo Administrativo para exame de Licença de Operação Corretiva:
9.1 Mineração Belocal Ltda. - Lavra a céu aberto - Pilhas de rejeito/estéril - Barão de
Cocais e Caeté/MG - PA/SLA/Nº 2849/2022 - ANMs: 832.457/2004 e 805.089/1970 - Classe 5. Apresentação: DGR/PLS.
(...)
Leia-se:
(...)
9. Processo Administrativo para exame de Licença de Operação Corretiva:
9.1 Mineração Belocal Ltda. - Lavra a céu aberto - Pilhas de rejeito/estéril -
Matozinhos/MG - PA/SLA/Nº 2849/2022 - ANMs: 832.457/2004 e 805.089/1970 - Classe 5. Apresentação: DGR/PLS.
(...)
*As demais informações permanecem inalteradas.
"""


class TestItensPauta(unittest.TestCase):
    def test_retificacao_separa_onde_se_le_de_leia_se(self):
        itens = extractor.extrair_itens_pauta(TEXTO_RETIFICACAO_142)
        self.assertEqual(
            [(i.numero, i.trecho, i.municipio, i.processo) for i in itens],
            [
                ("9.1", "onde_se_le", "Barão de Cocais e Caeté", "2849/2022"),
                ("9.1", "leia_se", "Matozinhos", "2849/2022"),
            ],
        )
        self.assertTrue(all(i.texto.endswith("DGR/PLS.") for i in itens))

    def test_pauta_comum_nao_tem_trecho(self):
        self.assertTrue(all(i.trecho is None for i in extractor.extrair_itens_pauta(TEXTO_PAUTA_143)))

    def test_item_11_2_timbopeba_doutor_1317(self):
        itens = extractor.extrair_itens_pauta(TEXTO_PAUTA_143)
        nrs = [i.numero for i in itens]
        self.assertIn("11.2", nrs)
        i = next(x for x in itens if x.numero == "11.2")
        self.assertIn("Vale", i.texto)
        self.assertIn("Timbopeba", i.texto)
        self.assertIn("Doutor", i.texto)
        self.assertEqual(i.processo, "1317/2023")
        self.assertEqual(i.municipio, "Ouro Preto")


if __name__ == "__main__":
    unittest.main()
