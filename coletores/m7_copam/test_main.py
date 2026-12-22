"""Orquestração M7: janela 30d+futuro, GET injetado, sem INSERT."""
import inspect
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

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
        self.assertEqual(r2096["pautas"][0]["leitura"], "nao_e_pdf")

        import extractor

        itens = extractor.extrair_itens_pauta(te.TEXTO_PAUTA_143)
        i = next(x for x in itens if x.numero == "11.2")
        self.assertEqual(i.processo, "1317/2023")
        self.assertEqual(i.municipio, "Ouro Preto")
        self.assertIn("Doutor", i.texto)
        self.assertIn("Timbopeba", i.texto)

    def _coletar_2085(self, obter_bytes, texto_pdf, **kw):
        view = (
            "<h1 class='title-detalhes-reuniao'>142ª RO da CMI</h1>"
            "<h4 class='data-detalhes-reuniao'>27/11/2026</h4>"
            "<fieldset><legend>Pauta</legend>"
            "<a href='/reunioes/uploads/pauta.pdf'>Pauta</a>"
            "<a href='/reunioes/uploads/retificacao.pdf'>Retificação</a></fieldset>"
        )

        def obter_html(url, params=None):
            return view if "id=2085" in url else self._obter_html(url, params)

        with mock.patch.object(m.extractor, "texto_pdf", side_effect=texto_pdf):
            saida = m.coletar(hoje=date(2026, 12, 22), obter_html=obter_html, obter_bytes=obter_bytes, **kw)
        return next(r for r in saida if r["id_reuniao"] == "2085"), saida

    @staticmethod
    def _pdf_2085(url):
        return b"%PDF retificacao" if "retificacao" in url else b"%PDF pauta"

    @staticmethod
    def _texto_2085(conteudo):
        if b"retificacao" in conteudo:
            return "9.1 Empresa Dois - Matozinhos/MG - PA/SLA/Nº 2849/2022"
        return "9.1 Empresa Dois - Caeté/MG - PA/SLA/Nº 2849/2022"

    def test_le_todas_as_pautas_e_guarda_origem(self):
        r, _ = self._coletar_2085(self._pdf_2085, self._texto_2085)
        self.assertEqual([p["leitura"] for p in r["pautas"]], ["ok", "ok"])
        self.assertEqual(
            [(i["numero"], i["municipio"], i["pauta_nome"]) for i in r["itens_pauta"]],
            [("9.1", "Caeté", "Pauta"), ("9.1", "Matozinhos", "Retificação")],
        )

    def test_falha_em_um_pdf_e_registrada_e_nao_perde_o_outro(self):
        def obter_bytes(url):
            if "retificacao" in url:
                raise RuntimeError("HTTP 404")
            return self._pdf_2085(url)

        r, saida = self._coletar_2085(obter_bytes, self._texto_2085)
        self.assertEqual([p["leitura"] for p in r["pautas"]], ["ok", "falha_download"])
        self.assertIn("HTTP 404", r["pautas"][1]["erro"])
        self.assertEqual(len(r["itens_pauta"]), 1)
        falhas = m._resumo_aceite(saida)["pautas_com_falha"]
        self.assertIn(("2085", "Retificação"), [(f["id_reuniao"], f["nome"]) for f in falhas])

    @staticmethod
    def _versoes(r):
        return [(i["municipio"], i["trecho"], i["vigente"]) for i in r["itens_pauta"]]

    def _texto_com_retificacao(self, conteudo):
        return te.TEXTO_RETIFICACAO_142 if b"retificacao" in conteudo else self._texto_2085(conteudo)

    def test_leia_se_e_a_versao_valida_e_as_outras_ficam_no_historico(self):
        r, saida = self._coletar_2085(self._pdf_2085, self._texto_com_retificacao)
        self.assertEqual(self._versoes(r), [
            ("Caeté", None, False),
            ("Barão de Cocais e Caeté", "onde_se_le", False),
            ("Matozinhos", "leia_se", True),
        ])
        self.assertNotIn("2085", [i["id_reuniao"] for i in m._resumo_aceite(saida)["itens_sem_versao_definida"]])

    def test_versoes_repetidas_sem_leia_se_ficam_indefinidas(self):
        r, saida = self._coletar_2085(self._pdf_2085, self._texto_2085)
        self.assertEqual([i["vigente"] for i in r["itens_pauta"]], [None, None])
        self.assertIn({"id_reuniao": "2085", "numero": "9.1"},
                      m._resumo_aceite(saida)["itens_sem_versao_definida"])

    def test_dois_leia_se_do_mesmo_item_ficam_indefinidos(self):
        r, _ = self._coletar_2085(self._pdf_2085, lambda _: te.TEXTO_RETIFICACAO_142)
        self.assertEqual([i["vigente"] for i in r["itens_pauta"]], [False, None, False, None])

    def test_retificacao_nao_lida_nao_confirma_a_pauta_original(self):
        def obter_bytes(url):
            if "retificacao" in url:
                raise RuntimeError("HTTP 404")
            return self._pdf_2085(url)

        r, _ = self._coletar_2085(obter_bytes, self._texto_com_retificacao)
        self.assertEqual(self._versoes(r), [("Caeté", None, None)])

    def test_motivos_de_pdf_sem_itens(self):
        def quebrado(_):
            raise ValueError("PDF corrompido")

        for texto_pdf, esperado in (
            (quebrado, "falha_leitura"),
            (lambda _: "", "sem_texto"),
            (lambda _: "texto sem numeração", "sem_itens"),
        ):
            with self.subTest(esperado):
                r, _ = self._coletar_2085(self._pdf_2085, texto_pdf)
                self.assertEqual([p["leitura"] for p in r["pautas"]], [esperado] * 2)
                self.assertTrue(all(p["erro"] for p in r["pautas"]))

    def test_sem_pauta_nao_conta_como_falha(self):
        r, saida = self._coletar_2085(self._pdf_2085, self._texto_2085, baixar_pauta=False)
        self.assertEqual([p["leitura"] for p in r["pautas"]], ["nao_lida"] * 2)
        self.assertEqual(m._resumo_aceite(saida)["pautas_com_falha"], [])

    def test_coletar_nao_aceita_insert_por_assinatura(self):
        sig = inspect.signature(m.coletar)
        self.assertNotIn("supabase", sig.parameters)
        self.assertNotIn("sb", sig.parameters)
        self.assertNotIn("db", sig.parameters)


if __name__ == "__main__":
    unittest.main()
