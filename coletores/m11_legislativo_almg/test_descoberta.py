"""Descoberta das edições do Diário e leitura pela rede. Sem rede real: respostas montadas aqui, no formato da página oficial."""
import os
import sys
import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [AQUI, os.path.join(os.path.dirname(AQUI), "comum")]

import acesso  # noqa: E402
import adaptadores  # noqa: E402
import captura  # noqa: E402
import descoberta  # noqa: E402
import diario  # noqa: E402
import motor_regras  # noqa: E402

LISTA = "https://www.almg.gov.br/transparencia/diario-do-legislativo/index.html"
PDF = "https://diariolegislativo.almg.gov.br/2026/L{}.pdf"
ERRATA = "https://mediaserver.almg.gov.br/acervo/700/587/2700587.pdf"
ATOS = {k: ["termo inexistente"] for k in captura.ATOS_OBRIGATORIOS}


def artigo(dia: str, erratas=()) -> str:
    d, m, a = dia.split("/")
    extra = "".join(f'<a href="{u}" class="btn" title="Errata">Errata</a>' for u in erratas)
    return (f'<article class="col-12"> <div class="h4 mb-1">Diário do Legislativo</div> {dia}</div>'
            f'<a href="{PDF.format(a + m + d)}" target="_blank" title="Download" class="btn"> Edição </a>{extra}</article>')


class Falso:
    """Acessador de mentira: guarda o que foi pedido."""
    def __init__(self, paginas, pdfs=None):
        self.paginas, self.pdfs, self.pedidos = paginas, pdfs or {}, []

    def get(self, url, params=None, metodo_acesso=""):
        self.pedidos.append((url, params))
        if url == LISTA:
            return SimpleNamespace(texto=self.paginas[(params or {}).get("pagina", 1) - 1])
        corpo = self.pdfs[url]
        if isinstance(corpo, Exception):
            raise corpo
        return SimpleNamespace(corpo=corpo, registro={"url_requisitada": url, "hash": str(len(corpo))})


def _ler_bytes(corpo, data, arquivo):
    return diario.montar([corpo[4:].decode()], data, arquivo, "hash-" + arquivo)


class TestDescoberta(unittest.TestCase):
    P1 = artigo("22/12/2026") + artigo("19/12/2026") + artigo("18/12/2026", [ERRATA])
    P2 = artigo("17/12/2026") + artigo("10/12/2026")

    def test_janela_atravessa_paginas_e_nao_inventa_dia_sem_diario(self):
        f = Falso([self.P1, self.P2])
        ed, inteira = descoberta.descobrir(f, LISTA, date(2026, 12, 16), date(2026, 12, 22))
        self.assertTrue(inteira)
        self.assertEqual([e.data for e in ed], ["2026-12-17", "2026-12-18", "2026-12-19", "2026-12-22"])
        self.assertEqual(ed[1].erratas, [ERRATA])
        self.assertEqual([p for _, p in f.pedidos], [None, {"pagina": 2}])

    def test_pagina_que_mudou_e_erro_e_nao_zero(self):
        with self.assertRaises(descoberta.PaginaMudou):
            descoberta.ler_lista("<html>manutenção</html>", LISTA)
        with self.assertRaises(descoberta.PaginaMudou):
            descoberta.descobrir(Falso([self.P1, self.P1]), LISTA, date(2026, 12, 1), date(2026, 12, 22))


class TestCapturaPelaRede(unittest.TestCase):
    TEXTO = "%PDFO Projeto de Lei nº 6.309/2026 foi recebido.".encode()

    def _capturar(self, pdfs, dias=5):
        with mock.patch.object(diario, "ler_bytes", _ler_bytes):
            return adaptadores.capturar("almg-diario", {"janela_dias": dias, "atos": ATOS}, LISTA,
                                        Falso([TestDescoberta.P1, TestDescoberta.P2], pdfs), date(2026, 12, 22))

    def test_edicao_e_errata_com_pagina_trecho_e_endereco(self):
        c = self._capturar({PDF.format(d): self.TEXTO for d in ("20261217", "20261218", "20261219", "20261222")}
                           | {ERRATA: self.TEXTO})
        self.assertTrue(c.completa)
        self.assertEqual(len(c.registros), 5)
        e = [r for r in c.registros if r.campos["errata"] == "sim"]
        self.assertEqual([(r.url_documento, r.campos["pagina"], r.campos["data"]) for r in e], [(ERRATA, 1, "2026-12-18")])
        self.assertTrue(all("6.309/2026" in r.trecho for r in c.registros))
        self.assertEqual(set(c.registros[0].campos), motor_regras.campos_lidos({"adaptador": "almg-diario"}))

    def test_edicao_que_falha_fica_registrada_e_nao_apaga_as_outras(self):
        pdfs = {PDF.format(d): self.TEXTO for d in ("20261217", "20261218", "20261219")}
        c = self._capturar({**pdfs, PDF.format("20261222"): b"<html>", ERRATA: acesso.AcessoInterrompido("erro_http", "HTTP 404", {})})
        self.assertFalse(c.completa)
        self.assertEqual((len(c.registros), len(c.avisos)), (3, 2))
        # a errata não foi entregue; a edição foi entregue e não abriu: são etapas diferentes da recuperação
        self.assertEqual({url: bool(lido) for url, _, lido in c.falhas}, {PDF.format("20261222"): True, ERRATA: False})

    def test_barreira_interrompe_e_tudo_fora_do_ar_e_falha(self):
        todas = [PDF.format(d) for d in ("20261217", "20261218", "20261219", "20261222")] + [ERRATA]
        with self.assertRaises(acesso.BarreiraDeAcesso):
            self._capturar(dict.fromkeys(todas, acesso.BarreiraDeAcesso("barreira", "captcha", {})))
        with self.assertRaises(adaptadores.ErroAdaptador):
            self._capturar(dict.fromkeys(todas, acesso.AcessoInterrompido("erro_http", "HTTP 503", {})))

    def test_sem_edicao_na_janela_e_zero_comprovado(self):
        with mock.patch.object(diario, "ler_bytes", _ler_bytes):
            c = adaptadores.capturar("almg-diario", {"janela_dias": 2, "atos": ATOS}, LISTA,
                                     Falso([TestDescoberta.P1]), date(2026, 12, 27))
        self.assertTrue(c.completa)
        self.assertEqual((c.registros, len(c.avisos)), ([], 1))

    def test_origem_e_uma_so(self):
        for cap, n in (({}, 1), ({"janela_dias": 3}, 0), ({"pasta_pdfs": "x"}, 0), ({"janela_dias": 3, "pasta_pdfs": "x"}, 1)):
            self.assertEqual(len([e for e in adaptadores.erros_captura("almg-diario", {**cap, "atos": ATOS}) if "exatamente um" in e]), n)


if __name__ == "__main__":
    unittest.main()
