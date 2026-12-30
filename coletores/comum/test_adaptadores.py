"""Adaptadores genéricos (JSON, CKAN, CSV): paginação, datas, formato e falha. Sem rede."""
import io
import json
import unittest
import zipfile
from datetime import date
from types import SimpleNamespace

import acesso
import adaptadores as ad

HOJE = date(2026, 12, 26)
URL = "https://dados.exemplo.gov.br/api"


class Sessao:
    def __init__(self, responder):
        self.responder, self.pedidos = responder, []

    def _pedir(self, url, params=None, json=None, data=None, **_):
        self.pedidos.append({"url": url, "params": dict(params or {}), "corpo": dict(json or data or {})})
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

    EXPANDIR = {"url": URL + "/{id}/pauta", "lista": "dados", "campos": {"item": "ordem"}}

    def test_expandir_junta_item_e_detalhe_sem_repetir_consulta(self):
        def r(p):
            return {"dados": [{"ordem": 1}, {"ordem": 2}]} if p["url"].endswith("/7/pauta") else {"dados": [{"id": 7}, {"id": 7}]}
        c, s = ler("json-listagem", {"lista": "dados", "campos": {"id": "id"}, "expandir": self.EXPANDIR}, r)
        self.assertEqual([(x.campos["id"], x.campos["item"]) for x in c.registros], [(7, 1), (7, 2)] * 2)
        self.assertEqual((c.completa, len(s.pedidos)), (True, 2))
        self.assertTrue(c.registros[0].url_documento.endswith("/7/pauta"))

    def test_detalhe_que_falha_nao_some_nem_vira_vazio(self):
        def r(p):
            return {"dados": [{"id": 1}, {"id": 2}, {"id": 3}]} if "pauta" not in p["url"] else {"dados": []} if "/1/" in p["url"] else (500, b"")
        c, _ = ler("json-listagem", {"lista": "dados", "campos": {"id": "id"}, "expandir": {**self.EXPANDIR, "max_itens": 2}}, r)
        self.assertEqual([x.campos for x in c.registros], [{"id": i, "item": None} for i in (1, 2, 3)])
        self.assertFalse(c.completa)
        self.assertEqual(len(c.avisos), 2)  # um que falhou e um acima do limite; o vazio respondido não é aviso
        with self.assertRaises(acesso.BarreiraDeAcesso):
            ler("json-listagem", {"lista": "dados", "campos": {"id": "id"}, "expandir": self.EXPANDIR},
                lambda p: (403, b"") if "pauta" in p["url"] else {"dados": [{"id": 1}]})

    def test_recorte_tira_parte_do_campo_e_nao_inventa_o_que_falta(self):
        campos = {"data": "d", "dia": "d", "mes": "d", "seq": "n"}
        rec = {"dia": r"^\d{4}-\d{2}-(\d{2})", "mes": r"^\d{4}-(\d{2})", "seq": r"-0*(\d+)/"}
        c, _ = ler("json-listagem", {"lista": ".", "campos": campos, "recortes": rec},
                   lambda p: [{"d": "2026-12-14", "n": "175-1-000090/2026"}, {"d": None, "n": 7}])
        self.assertEqual([x.campos for x in c.registros], [{"data": "2026-12-14", "dia": "14", "mes": "12", "seq": "90"},
                                                           {"data": None, "dia": None, "mes": None, "seq": None}])
        self.assertIn("não é um campo lido", " ".join(ad.erros_captura("json-listagem", {"lista": ".", "campos": {"a": "a"}, "recortes": {"b": "(x)"}})))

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

    def test_ckan_por_conjunto_le_os_arquivos_mais_recentes(self):
        recursos = [{"id": "out", "datastore_active": True, "last_modified": "2026-11-19"}, {"id": "dez", "datastore_active": True, "last_modified": "2026-12-15T13:52"},
                    {"id": "pdf", "datastore_active": False, "last_modified": "2026-12-20"}, {"id": "nov", "datastore_active": True, "last_modified": "2026-12-15T13:37"}]

        def r(p):
            if p["url"].endswith("/package_show"):
                return {"result": {"resources": recursos if p["params"]["id"] == "licitacoes" else []}}
            return {"result": {"total": 1, "records": [{"_id": p["params"]["resource_id"]}]}}
        url, campos = "https://dados.exemplo.gov.br/api/3/action/datastore_search", {"id": "_id"}
        c, s = ler("ckan-datastore", {"conjunto": "licitacoes", "ultimos_recursos": 2, "campos": campos}, r, url)
        self.assertEqual(([x.campos["id"] for x in c.registros], c.completa), (["dez", "nov"], True))
        self.assertEqual(s.pedidos[0]["url"], "https://dados.exemplo.gov.br/api/3/action/package_show")
        self.assertEqual(len(ler("ckan-datastore", {"conjunto": "licitacoes", "campos": campos}, r, url)[0].registros), 1)
        for ruim in ({"conjunto": "vazio"}, {"conjunto": "licitacoes", "resource_id": "x"}):
            with self.assertRaises(ad.ErroAdaptador):
                ler("ckan-datastore", {**ruim, "campos": campos}, r, url)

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


class TestZipDatasEPedidoDeJson(unittest.TestCase):
    CAP = {"campos": {"id": "ID", "valor": "VALOR"}, "codificacao": "latin-1", "arquivo_zip": "Dados.csv"}

    @staticmethod
    def pacote(*nomes):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for n in nomes:
                z.writestr(n, "ID;VALOR\n1;São João\n".encode("latin-1"))
        return b.getvalue()

    def test_csv_dentro_do_zip(self):
        c, _ = ler("csv-tabela", self.CAP, lambda p: self.pacote("2030_Dados.csv", "Leiame.txt"))
        self.assertEqual([r.campos for r in c.registros], [{"id": "1", "valor": "São João"}])
        for corpo in (self.pacote("Outro.csv"), self.pacote("a_Dados.csv", "b_Dados.csv"), b"ID;VALOR"):
            with self.assertRaises(ad.ErroAdaptador):
                ler("csv-tabela", self.CAP, lambda p, corpo=corpo: corpo)

    def test_data_no_endereco(self):
        _, s = ler("json-listagem", {"url": URL + "/{hoje-1}/{hoje+7:%Y-%m}", "lista": ".", "campos": {"id": "id"}}, lambda p: [])
        self.assertEqual(s.pedidos[0]["url"], URL + "/20261225/2027-01")

    def test_mais_urls_le_cada_endereco_uma_vez(self):
        cap = {"url": URL + "/{hoje:%Y%m}", "mais_urls": [URL + "/{hoje-3:%Y%m}", URL + "/{hoje-30:%Y%m}"], "lista": ".", "campos": {"id": "id"}}
        c, s = ler("json-listagem", cap, lambda p: [{"id": p["url"][-6:]}])
        self.assertEqual([r.campos["id"] for r in c.registros], ["202612", "202611"])
        self.assertTrue(ad.erros_captura("json-listagem", {**cap, "mais_urls": ["http://x"]}))

    def test_lista_ausente_so_e_zero_quando_o_formato_e_o_conhecido(self):
        cap = {"lista": "Agenda.Sessoes.Sessao", "campos": {"id": "id"}, "lista_ausente": "vazio"}
        c, _ = ler("json-listagem", cap, lambda p: {"Agenda": {"Metadados": {}}})
        self.assertEqual((c.registros, c.completa), ([], True))
        for captura, corpo in ((cap, {"erro": 1}), ({**cap, "lista_ausente": "erro"}, {"Agenda": {}})):
            with self.assertRaises(ad.ErroAdaptador):
                ler("json-listagem", captura, lambda p, corpo=corpo: corpo)

    def test_pede_json_quando_o_adaptador_diz(self):
        self.assertEqual(ad.CATALOGO["json-listagem"]["aceitar"], "application/json")
        self.assertEqual(acesso.Acessador("X", aceitar="application/json").cabecalhos["Accept"], "application/json")
        self.assertNotIn("Accept", acesso.Acessador("X").cabecalhos)


class TestHtml(unittest.TestCase):
    """Os dois formatos lidos ao vivo em 28/12/2026: tabela da Semad e busca por formulário da Câmara de BH."""
    TABELA = """<div class="summary">A exibir</div><table><thead><tr><th>Município</th></tr></thead><tbody>%s</tbody></table>"""
    LINHA = """<tr data-key="%d"><td>Acaiaca</td><td>A-02-09-7-Extração de rocha</td><td>%s</td><td><a href="/licenciamento/site/view-externo?id=%d">Visualizar</a></td></tr>"""
    CAPTURA = {"item": "table tbody tr[data-key]", "sem_resultado": "Nenhum resultado foi encontrado", "campos": {
        "id": "@data-key", "municipio": "td:nth-of-type(1)", "codigo": "td:nth-of-type(2)", "publicacao": "td:nth-of-type(3)", "link": "a@href"},
        "recortes": {"codigo": r"^([A-H]-\d{2}-\d{2}-\d)"}}

    def test_recado_curto_da_fonte_aparece_no_erro(self):
        with self.assertRaisesRegex(ad.ErroAdaptador, "a fonte respondeu: Pesquisa não autorizada"):
            ler("html-lista", self.CAPTURA, lambda p: b"<p>Pesquisa n\xc3\xa3o autorizada.</p>")

    def test_tabela_com_recorte_link_absoluto_e_parada_por_data(self):
        datas = {1: "24/12/2026", 2: "01/09/2026", 3: "01/01/2020"}
        c, s = ler("html-lista", {**self.CAPTURA, "pagina": {"campo": "page", "parar_antes_de": {"campo": "publicacao", "dias": 60}}},
                   lambda p: (self.TABELA % (self.LINHA % (p["params"]["page"], datas[p["params"]["page"]], 7))).encode())
        self.assertEqual((len(s.pedidos), c.completa), (2, True))
        self.assertEqual(c.registros[0].campos, {"id": "1", "municipio": "Acaiaca", "codigo": "A-02-09-7", "publicacao": "24/12/2026",
                                                 "link": "https://dados.exemplo.gov.br/licenciamento/site/view-externo?id=7"})

    def test_formulario_com_rotulos(self):
        html = """<ul class='lista-pesquisas'><li><h3><span class='detalhar' data-caminho='https://x/proposicao?id=9'>Requerimento de Comissão - 4409/2026</span></h3>
          <div><p><strong>Autoria: </strong>Ver.(a) Fulana</p><p><strong>Solicitação: </strong>Pedido de informação</p></div></li></ul>"""
        c, s = ler("html-lista", {"metodo": "POST", "corpo": {"ano": "{hoje:%Y}"}, "item": "ul.lista-pesquisas > li", "sem_resultado": "Nenhum resultado encontrado",
                                  "campos": {"titulo": "h3 span.detalhar", "id": "h3 span@data-caminho", "autoria": "Autoria:", "pedido": "Solicitação:", "fase": "Fase Atual:"},
                                  "recortes": {"id": r"id=(\w+)"}}, lambda p: html.encode())
        self.assertEqual(s.pedidos[0]["corpo"], {"ano": "2026"})
        self.assertEqual(c.registros[0].campos, {"titulo": "Requerimento de Comissão - 4409/2026", "id": "9", "autoria": "Ver.(a) Fulana",
                                                 "pedido": "Pedido de informação", "fase": None})

    def test_vazio_dito_pela_pagina_nao_e_formato_mudado(self):
        c, _ = ler("html-lista", self.CAPTURA, lambda p: b"<div>Nenhum resultado foi encontrado.</div>")
        self.assertEqual((c.registros, c.completa), ([], True))
        for corpo in (b"<div>pagina nova</div>", "<table><tbody><tr data-key=''><td></td></tr></tbody></table>".encode()):
            with self.assertRaises(ad.ErroAdaptador):
                ler("html-lista", {**self.CAPTURA, "campos": {"municipio": "td:nth-of-type(1)"}, "recortes": {}}, lambda p: corpo)

    def test_ultima_pagina_repetida_encerra_e_limite_marca_incompleta(self):
        c, _ = ler("html-lista", {**self.CAPTURA, "pagina": {"campo": "page", "max_paginas": 5}},
                   lambda p: (self.TABELA % (self.LINHA % (min(p["params"]["page"], 2), "24/12/2026", 7))).encode())
        self.assertEqual((len(c.registros), c.completa), (2, True))
        c, _ = ler("html-lista", {**self.CAPTURA, "pagina": {"campo": "page", "max_paginas": 2}},
                   lambda p: (self.TABELA % (self.LINHA % (p["params"]["page"], "24/12/2026", 7))).encode())
        self.assertEqual((len(c.registros), c.completa), (2, False))

    def test_json_dentro_da_pagina(self):
        cap = {"elemento": "params", "lista": "jsonArray", "campos": {"id": "urlTitle"}}
        c, _ = ler("json-listagem", cap, lambda p: b'<html><script id="params" type="application/json">{"jsonArray":[{"urlTitle":"a-1"}]}</script></html>')
        self.assertEqual(c.registros[0].campos["id"], "a-1")
        with self.assertRaises(ad.ErroAdaptador):
            ler("json-listagem", cap, lambda p: b"<html></html>")

    def test_data_relativa_no_endereco_do_detalhe(self):
        cap = {"lista": "list", "campos": {"id": "id"}, "expandir": {"url": URL + "/{id}/{hoje-30:%Y}/{hoje-30:%m}", "lista": "list", "campos": {"valor": "v"}}}
        self.assertEqual(ad.erros_captura("json-listagem", cap), [])
        _, s = ler("json-listagem", cap, lambda p: {"list": [{"id": 5, "v": 1}]})
        self.assertTrue(s.pedidos[1]["url"].endswith("/5/2026/11"))

    def test_configuracao_errada_e_recusada(self):
        for extra, trecho in (({"recortes": {"nao": "(a)"}}, "não é um campo"), ({"recortes": {"id": "a"}}, "um grupo"),
                              ({"pagina": {"campo": "p", "parar_antes_de": {"campo": "x", "dias": 1}}}, "parar_antes_de"), ({"sem_resultado": ""}, "obrigatório")):
            self.assertTrue(any(trecho in e for e in ad.erros_captura("html-lista", {**self.CAPTURA, **extra})), extra)


if __name__ == "__main__":
    unittest.main()
