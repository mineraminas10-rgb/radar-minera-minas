"""Descoberta M7 CMI contra HTML real do índice COPAM (GET 22/12/2026).

Prova: filtro tipo_id=15 (CMI), linhas 2096/2090/2085, janela 30 dias + futuro,
e recusa de outras câmaras se o HTML vier misturado.
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "comum"))

import discovery  # noqa: E402

HTML_CMI_REAL = """
<div id="w4" class="grid-view"><div class="summary">A exibir <b>1-20</b> de <b>44</b> itens.</div>
<table class="table table-striped table-bordered"><thead>
<tr><th>Município</th><th>Data</th><th>Título da reunião</th><th>Sede/regional</th><th>Unidade colegiada</th><th></th></tr>
<tr id="w4-filters" class="filters"><td></td><td></td><td></td><td></td>
<td><select class="form-control" name="ReuniaoCopamSearch[tipo_id]">
<option value=""></option>
<option value="16">Câmara de Atividades Industriais - CID</option>
<option value="15" selected>Câmara de Atividades Minerárias - CMI </option>
</select></td><td></td></tr>
</thead>
<tbody>
<tr data-key="2096"><td>(não definido)</td><td>23/12/2026</td><td>143ª RO da CMI (Continuação)</td><td>Sede - Copam</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2096">Detalhes</a></td></tr>
<tr data-key="2090"><td>(não definido)</td><td>18/12/2026</td><td>143ª RO da CMI</td><td>Sede - Copam</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2090">Detalhes</a></td></tr>
<tr data-key="2085"><td>(não definido)</td><td>27/11/2026</td><td>142ª Reunião Ordinária da CMI</td><td>Sede - Copam</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2085">Detalhes</a></td></tr>
<tr data-key="2064"><td>(não definido)</td><td>23/10/2026</td><td>141ª Reunião Ordinária da CMI</td><td>Sede - Copam</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2064">Detalhes</a></td></tr>
</tbody></table>
<ul class="pagination">
<li class="active"><a href="/reunioes/reuniao-copam/index-externo?ReuniaoCopamSearch%5Btipo_id%5D=15&amp;page=1" data-page="0">1</a></li>
<li><a href="/reunioes/reuniao-copam/index-externo?ReuniaoCopamSearch%5Btipo_id%5D=15&amp;page=2" data-page="1">2</a></li>
</ul></div>
"""

HTML_MISTO = """
<tbody>
<tr data-key="2096"><td></td><td>23/12/2026</td><td>143ª RO da CMI (Continuação)</td><td>Sede</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2096">Detalhes</a></td></tr>
<tr data-key="2092"><td></td><td>17/12/2026</td><td>220ª RO da CNR</td><td>Sede</td><td>Câmara Normativa e Recursal - CNR</td><td><a href="/reunioes/reuniao-copam/view-externo?id=2092">Detalhes</a></td></tr>
<tr data-key="2090"><td></td><td>18/12/2026</td><td>143ª RO da CMI</td><td>Sede</td><td>Câmara de Atividades Minerárias - CMI </td><td><a href="/reunioes/reuniao-copam/view-externo?id=2090">Detalhes</a></td></tr>
</tbody>
"""


class TestDescobertaCmi(unittest.TestCase):
    def test_params_filtro_cmi(self):
        p = discovery.params_indice_cmi()
        self.assertEqual(p["ReuniaoCopamSearch[tipo_id]"], str(discovery.TIPO_ID_CMI))
        self.assertEqual(discovery.TIPO_ID_CMI, 15)

    def test_parse_reconhece_143_e_continuacao(self):
        itens = discovery.parse_indice(HTML_CMI_REAL)
        ids = [i.id_reuniao for i in itens]
        self.assertEqual(ids[:4], ["2096", "2090", "2085", "2064"])
        self.assertEqual(itens[0].titulo, "143ª RO da CMI (Continuação)")
        self.assertEqual(itens[0].data_iso, "2026-12-23")
        self.assertEqual(itens[1].titulo, "143ª RO da CMI")
        self.assertEqual(itens[1].data_iso, "2026-12-18")
        self.assertTrue(itens[0].url_view.endswith("view-externo?id=2096"))
        self.assertTrue(itens[0].eh_cmi)

    def test_janela_30_dias_mais_futuro_em_22_12(self):
        itens = discovery.parse_indice(HTML_CMI_REAL)
        janela = discovery.filtrar_janela(itens, hoje=date(2026, 12, 22), dias_atras=30, incluir_futuro=True)
        ids = [i.id_reuniao for i in janela]
        self.assertEqual(ids, ["2096", "2090", "2085"])
        self.assertNotIn("2064", ids)

    def test_html_misto_so_fica_cmi(self):
        itens = discovery.parse_indice(HTML_MISTO)
        self.assertEqual([i.id_reuniao for i in itens], ["2096", "2090"])
        self.assertTrue(all(i.eh_cmi for i in itens))

    def test_paginas_seguintes_preservam_filtro_cmi(self):
        urls = discovery.urls_outras_paginas(HTML_CMI_REAL)
        self.assertTrue(urls)
        self.assertTrue(all("tipo_id" in u and "15" in u for u in urls))
        self.assertTrue(any("page=2" in u for u in urls))

    def test_data_ilegivel_nao_e_inventada(self):
        html = '<tbody><tr data-key="1"><td></td><td>sem data</td><td>X CMI</td><td></td><td>Câmara de Atividades Minerárias - CMI</td><td><a href="/reunioes/reuniao-copam/view-externo?id=1">D</a></td></tr></tbody>'
        item = discovery.parse_indice(html)[0]
        self.assertIsNone(item.data_iso)
        janela = discovery.filtrar_janela([item], hoje=date(2026, 12, 22), dias_atras=30, incluir_futuro=True)
        self.assertEqual(janela, [])


if __name__ == "__main__":
    unittest.main()
