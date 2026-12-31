import unittest
from types import SimpleNamespace

import acesso
import documentos_licenca as d
from banco_falso import Banco

# recorte da página pública do processo 06402/2021 (view-externo?id=47038), 31/12/2026
PAGINA = """<a href="/licenciamento/site/consulta-licenca">Voltar</a>
<table><thead><tr><th>Parecer Único/Parecer de Licenciamento Ambiental Simplificado </th><th>Tamanho</th></tr></thead><tbody><tr><td><a href="/licenciamento/uploads/ui0.pdf">Parecer.pdf</a></td></tr></tbody></table>
<table><thead><tr><th>Ofício de Indeferimento/Certificado de Licença</th></tr></thead><tbody><tr><td><a href="/licenciamento/uploads/AIx.pdf">Certificado.pdf</a></td></tr></tbody></table>
<table><thead><tr><th>Outros Documentos</th></tr></thead><tbody><tr><td><a href="/licenciamento/uploads/aRS.pdf">Ofício - Envio de certificado.pdf</a><a href="/licenciamento/uploads/ui0.pdf">Parecer.pdf</a></td></tr></tbody></table>
<a href="https://outro.site/licenciamento/uploads/x.pdf">Parecer</a>"""


def ev(ide, tipo="licenca_ambiental_mineracao", status="em_apuracao", emp="A"):
    return {"id": ide, "id_evento": ide, "tipo_evento": tipo, "status_editorial": status, "empresa_id": emp}


def leitor(falha=None):
    lidas = []

    def ler(url):
        lidas.append(url)
        if falha:
            raise falha
        return SimpleNamespace(texto=PAGINA, registro={"hash": "h:" + url})
    ler.lidas = lidas
    return ler


class TestDocumentos(unittest.TestCase):
    def test_pagina_do_processo(self):
        r = d.documentos_da_pagina(PAGINA, d.SITE + "view-externo?id=47038")
        self.assertEqual([(u.rsplit("/", 1)[1], t) for u, t in r], [("ui0.pdf", "parecer_tecnico"), ("AIx.pdf", "certificado_de_licenca"), ("aRS.pdf", "oficio")])

    def test_nomes_reais_de_arquivamento(self):
        self.assertEqual(d.tipo("Papeleta de Arquivamento - G3 Material de Construção Ltda - PA SLA 18859-2026.pdf", ""), "folha_de_decisao")
        self.assertEqual(d.tipo("Publicação Arquivamento LAC1 - G3 Material de Construção Ltda - PA SLA 18859-2026.pdf", ""), "publicacao_diario_oficial")
        self.assertEqual(d.tipo("anexo.pdf", "Outros Documentos"), "outro_documento")

    def test_grava_so_o_que_falta_e_so_desta_empresa(self):
        sb = Banco(events=[ev("semad-licenca-1"), ev("semad-licenca-2"), ev("semad-licenca-3", status="arquivado"), ev("semad-licenca-4", emp="B"), ev("semad-audiencia-5", d.AUDIENCIA), ev("antigo")],
                   documentos=[{"event_id": "semad-licenca-1", "empresa_id": "A", "tipo": "registro_da_fonte", "url": "u", "hash_documento": "x"},
                               {"event_id": "semad-licenca-2", "empresa_id": "A", "tipo": "parecer_tecnico", "url": "u", "hash_documento": "y"}])
        t = d.executar(sb, "A", leitor())
        self.assertEqual((t["fatos"], t["documentos"], t["erros"]), (2, 4, []))
        novos = [x for tab, x in sb.gravadas if tab == "documentos"]
        self.assertEqual({x["event_id"] for x in novos}, {"semad-licenca-1", "semad-audiencia-5"})
        self.assertEqual({x["empresa_id"] for x in novos}, {"A"})
        self.assertEqual(sb.alteradas, [])
        self.assertEqual(d.executar(sb, "A", leitor())["fatos"], 0)     # a rodada seguinte não repete

    def test_barreira_para_a_rodada(self):
        sb = Banco(events=[ev("semad-licenca-1"), ev("semad-licenca-2")])
        ler = leitor(acesso.BarreiraDeAcesso("barreira", "403", {}))
        t = d.executar(sb, "A", ler)
        self.assertEqual((len(ler.lidas), len(t["erros"]), sb.gravadas), (1, 1, []))

    def test_erro_em_um_processo_nao_segura_os_outros(self):
        t = d.executar(Banco(events=[ev("semad-licenca-1"), ev("semad-licenca-2")]), "A", leitor(ValueError("x")))
        self.assertEqual((t["fatos"], len(t["erros"])), (2, 2))


if __name__ == "__main__":
    unittest.main()
