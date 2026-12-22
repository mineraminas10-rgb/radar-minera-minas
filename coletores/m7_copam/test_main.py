"""Orquestração M7: janela 30d+futuro, GET injetado, sem INSERT."""
import inspect
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "comum"))

import main as m  # noqa: E402
import test_discovery as td  # noqa: E402
import test_extractor as te  # noqa: E402


class TestMainSemBanco(unittest.TestCase):
    def test_fonte_nao_grava_banco(self):
        src = Path(m.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+db_writer\b")
        self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+supabase\b")
        self.assertNotIn("import db_writer", src)
        self.assertNotIn("from db_writer", src)
        # sys.path.insert não é gravação; recusa insert/upsert de cliente
        self.assertNotRegex(src, r"(?<!path)\.insert\s*\(")
        self.assertNotRegex(src, r"\.upsert\s*\(")
        self.assertIn("SEM INSERT", src)


class TestColetarJanela(unittest.TestCase):
    def _obter_html(self, url, params=None):
        u = url or ""
        if "index-externo" in u:
            return td.HTML_CMI_REAL
        if "id=2096" in u:
            return te.HTML_2096
        if "id=2090" in u:
            return te.HTML_2090_PAUTA
        if "id=2085" in u:
            return (
                "<div class='reuniao-view'>"
                "<h1 class='title-detalhes-reuniao'>142ª Reunião Ordinária da CMI</h1>"
                "<h4 class='data-detalhes-reuniao'>27/11/2026</h4>"
                "<fieldset><legend>Decisão</legend>"
                "<span class='text-muted'>Esta reunião não possui decisões.</span>"
                "</fieldset></div>"
            )
        raise AssertionError(f"GET inesperado: {url} {params}")

    def test_janela_22_12_traz_143_e_continuacao_nao_141(self):
        saida = m.coletar(
            hoje=date(2026, 12, 22),
            obter_html=self._obter_html,
            obter_bytes=None,
            baixar_pauta=False,
        )
        ids = [r["id_reuniao"] for r in saida]
        self.assertEqual(ids, ["2096", "2090", "2085"])
        r2090 = next(r for r in saida if r["id_reuniao"] == "2090")
        self.assertEqual(r2090["data_iso"], "2026-12-18")
        self.assertIn("143", r2090["titulo"])
        r2096 = next(r for r in saida if r["id_reuniao"] == "2096")
        nomes = [d["nome"] for d in r2096["documentos"]]
        self.assertTrue(any("11.2" in n and "Timbopeba" in n for n in nomes))
        self.assertFalse(r2096["decisao"]["presente"])
        self.assertFalse(r2090["decisao"]["presente"])

    def test_pauta_textual_item_11_2(self):
        def obter_bytes(url):
            self.assertIn(".pdf", url)
            return b"nao-e-pdf"

        saida = m.coletar(
            hoje=date(2026, 12, 22),
            obter_html=self._obter_html,
            obter_bytes=obter_bytes,
            baixar_pauta=True,
        )
        r2096 = next(r for r in saida if r["id_reuniao"] == "2096")
        self.assertEqual(r2096["itens_pauta"], [])

        import extractor

        itens = extractor.extrair_itens_pauta(te.TEXTO_PAUTA_143)
        i = next(x for x in itens if x.numero == "11.2")
        self.assertEqual(i.processo, "1317/2023")
        self.assertEqual(i.municipio, "Ouro Preto")
        self.assertIn("Doutor", i.texto)
        self.assertIn("Timbopeba", i.texto)

    def test_coletar_nao_aceita_insert_por_assinatura(self):
        sig = inspect.signature(m.coletar)
        self.assertNotIn("supabase", sig.parameters)
        self.assertNotIn("sb", sig.parameters)
        self.assertNotIn("db", sig.parameters)


if __name__ == "__main__":
    unittest.main()
