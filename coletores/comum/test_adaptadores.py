"""Adaptadores genéricos (JSON, CKAN, CSV): paginação, datas, formato e falha. Sem rede."""
import json
import unittest
from datetime import date
from types import SimpleNamespace

import acesso
import adaptadores as ad

HOJE = date(2026, 12, 26)
URL = "https://dados.exemplo.gov.br/api"


class Sessao:
    def __init__(self, responder):
        self.responder, self.pedidos = responder, []

    def _pedir(self, url, params=None, json=None, **_):
        self.pedidos.append({"url": url, "params": dict(params or {}), "corpo": dict(json or {})})
        r = self.responder(self.pedidos[-1])
        status, corpo = r if isinstance(r, tuple) else (200, r)
        dados = corpo if isinstance(corpo, bytes) else __import__("json").dumps(corpo).encode()
        return SimpleNamespace(status_code=status, url=url, headers={"Content-Type": "application/json"}, content=dados, request=None)

    get = post = _pedir


def ler(adaptador, captura, responder, url=URL):
    s = Sessao(responder)
    a = acesso.Acessador("REGRAS", session=s, hosts_autorizados=("dados.exemplo.gov.br",), espera=lambda x: None)
    return ad.capturar(adaptador, captura, url, a, HOJE), s


class TestJson(unittest.TestCase):
    CAMPOS = {"id": "id", "nome": "dono.nome"}

    def test_paginas_no_corpo_ate_o_total(self):
        def r(p):
            i = p["corpo"]["offset"]
            return {"data": [{"id": n, "dono": {"nome": "x"}} for n in range(i, min(i + 2, 5))], "meta": {"count": 5}}
        c, s = ler("json-listagem", {"metodo": "POST", "corpo": {"filtro": 1}, "lista": "data", "campos": self.CAMPOS,
                                     "pagina": {"onde": "corpo", "campo": "offset", "inicio": 0, "passo": 2, "total_registros": "meta.count"}}, r)
        self.assertEqual([x.campos["id"] for x in c.registros], [0, 1, 2, 3, 4])
        self.assertEqual((c.completa, c.paginas, len(s.pedidos)), (True, 3, 3))
        self.assertEqual(c.registros[0].campos["nome"], "x")

    def test_limite_de_paginas_marca_leitura_incompleta(self):
        c, _ = ler("json-listagem", {"lista": ".", "campos": self.CAMPOS, "pagina": {"campo": "p", "max_paginas": 2}},
                   lambda p: [{"id": p["params"]["p"]}])
        self.assertEqual((c.completa, len(c.registros)), (False, 2))
        self.assertIn("limite de 2 páginas", c.avisos[0])

    def test_paginacao_que_nao_anda_e_erro(self):
        with self.assertRaises(ad.ErroAdaptador):
            ler("json-listagem", {"lista": ".", "campos": self.CAMPOS, "pagina": {"campo": "p"}}, lambda p: [{"id": 1}])

    def test_sem_conteudo_e_lista_vazia_mas_formato_novo_e_erro(self):
        c, _ = ler("json-listagem", {"lista": "data", "campos": self.CAMPOS}, lambda p: (204, b""))
        self.assertEqual((c.registros, c.completa), ([], True))
        for corpo in ({"outra": []}, b"<nao json>"):
            with self.assertRaises(ad.ErroAdaptador):
                ler("json-listagem", {"lista": "data", "campos": self.CAMPOS}, lambda p: corpo)

    def test_barreira_sobe_como_excecao(self):
        with self.assertRaises(acesso.BarreiraDeAcesso):
            ler("json-listagem", {"lista": ".", "campos": self.CAMPOS}, lambda p: (403, b""))

    def test_datas_relativas(self):
        _, s = ler("json-listagem", {"lista": ".", "campos": self.CAMPOS, "parametros": {"ini": "{hoje-30}", "fim": "{hoje:%Y-%m-%d}"}},
                   lambda p: [])
        self.assertEqual(s.pedidos[0]["params"], {"ini": "20261126", "fim": "2026-12-26"})


class TestCkanECsv(unittest.TestCase):
    def test_ckan_pagina_por_offset(self):
        def r(p):
            i = p["params"]["offset"]
            return {"result": {"total": 3, "records": [{"_id": n} for n in range(i, min(i + 2, 3))]}}
        c, s = ler("ckan-datastore", {"resource_id": "abc", "limite": 2, "campos": {"id": "_id"}}, r)
        self.assertEqual([x.campos["id"] for x in c.registros], [0, 1, 2])
        self.assertEqual([p["params"]["resource_id"] for p in s.pedidos], ["abc", "abc"])

    def test_ckan_sem_recurso(self):
        with self.assertRaises(ad.ErroAdaptador):
            ler("ckan-datastore", {"campos": {"id": "_id"}}, lambda p: {})

    def test_csv(self):
        captura = {"campos": {"nome": "Nome", "valor": "Valor"}}
        c, _ = ler("csv-tabela", captura, lambda p: "Nome;Valor\nAção;1,50\n".encode("utf-8"))
        self.assertEqual(c.registros[0].campos, {"nome": "Ação", "valor": "1,50"})
        with self.assertRaises(ad.ErroAdaptador):
            ler("csv-tabela", captura, lambda p: b"Nome;Outra\na;b\n")


class TestConfiguracao(unittest.TestCase):
    def test_erros(self):
        for captura, trecho in (({"campos": {"a": "a"}}, "captura.lista: obrigatório"),
                                ({"lista": ".", "campos": {"a": "a"}, "metodo": "DELETE"}, "captura.metodo"),
                                ({"lista": ".", "campos": {"a": "a"}, "senha": "x"}, "não aceita"),
                                ({"lista": ".", "campos": {"a": "a"}, "pagina": {"passo": 1}}, "pagina.campo")):
            self.assertIn(trecho, " ".join(ad.erros_captura("json-listagem", captura)))

    def test_catalogo_bate_com_os_modulos(self):
        from registro_modulos import MODULOS
        self.assertEqual({k for k, v in ad.CATALOGO.items() if v["tipo"] == "modulo"}, set(MODULOS))
        self.assertEqual({k for k, v in ad.CATALOGO.items() if v["tipo"] == "generico"}, set(ad._GENERICOS))
        for nome, mod in MODULOS.items():
            self.assertEqual(set(ad.CATALOGO[nome]["parametros"]), set(mod["parametros"]), nome)


if __name__ == "__main__":
    unittest.main()
