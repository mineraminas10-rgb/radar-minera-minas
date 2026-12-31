"""Casos prioritários: novidade entra uma vez, no topo; o já conhecido não entra; nada existente é alterado; fonte estranha falha."""
import copy, json, os, sys, unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import casos_prioritarios as cp  # noqa: E402
from banco_falso import Banco  # noqa: E402

CFG = cp.carregar()
CASOS = CFG["casos"]
E1 = "empresa-1"


def anm(evento="365 - REQ LAV/CUMPRIMENTO EXIGÊNCIA PROTOC EM 11/12/2026", mudam=(), novo=None, menos=0):
    ps = CASOS[1]["anm"]["processos"]
    return json.dumps({"features": [{"attributes": {"PROCESSO": p.replace(".", ""), "FASE": "REQUERIMENTO DE LAVRA", "NOME": "ANGLO",
                                                    "ULT_EVENTO": novo if p in mudam else evento}} for p in ps[menos:]]})


def linha(*cs, id=1):
    return f'<table><tr data-key="{id}">' + "".join(f"<td>{c}</td>" for c in cs) + f'<td><a href="/licenciamento/site/view-externo?id={id}">Ver</a></td></tr></table>'


def licenca(proc="02335/2024/___/____", classe="classe 6", dec="Deferida", cnpj="02.***.***/****-59"):
    return linha("URA", "Conceição", "ANG** */A", cnpj, proc, "", "LAT - LP", classe, "A-05-03-7-Barragem", "2027", "Março", "10/03/2027", dec)


def reuniao(texto, processo, links=(), leitura="ok"):
    return {"id_reuniao": "9", "titulo": "142ª RO da CMI", "data_iso": "2027-01-29", "url_view": "https://x/9", "decisao": {"links": list(links)},
            "pautas": [{"leitura": leitura}], "itens_pauta": [{"numero": "6.1", "processo": processo, "texto": texto, "vigente": True}]}


def banco():
    return Banco(carteiras=[{"id": "c4", "nome": "4 · Licenciamento e água", "empresa_id": E1, "ativa": True}, {"id": "c3", "nome": "3 · Direitos e regulação", "empresa_id": E1, "ativa": True},
                             {"id": "c5", "nome": "5 · Fiscalização e justiça", "empresa_id": E1, "ativa": True}],
                 events=[{"id": "velho", "id_evento": "anm-m9a-1", "empresa_id": E1, "processo": "806.066/1977", "status_editorial": "em_apuracao"}])


class TestLeitura(unittest.TestCase):
    def test_decisao_do_alteamento_vai_para_o_caso_um_e_licenca_pequena_fica_fora(self):
        self.assertEqual([a.caso for a in cp.ler_semad(CASOS, lambda *_: licenca(), "licenca")], ["alteamento-minas-rio"])
        self.assertEqual([a.caso for a in cp.ler_semad(CASOS, lambda *_: licenca("777/2027/_/_"), "licenca")], ["serra-da-serpentina"])
        self.assertEqual(cp.ler_semad(CASOS, lambda *_: licenca("777/2027/_/_", "classe 3"), "licenca"), [])

    def test_fonte_vazia_ou_sem_filtro_falha(self):
        for html in ("<table></table>", licenca(cnpj="18.***.***/****-51"), linha("a", "b")):
            with self.assertRaises(cp.FonteMudou):
                cp.ler_semad(CASOS, lambda *_: html, "licenca")
        with self.assertRaises(cp.FonteMudou):
            cp.ler_anm(CASOS, lambda *_: anm(menos=1))
        with self.assertRaises(cp.FonteMudou):
            cp.ler_copam(CASOS, [reuniao("x", None, leitura="falha")])

    def test_copam_pauta_e_decisao(self):
        r = cp.ler_copam(CASOS, [reuniao("6.1 Anglo American - Barragem", "02335/2024", [{"url": "u"}]), reuniao("6.2 AngloGold Ashanti - Barragem", "1/2026")])
        self.assertEqual([(a.caso, a.fato.split(":")[0]) for a in r], [("alteamento-minas-rio", "Em pauta no Copam"), ("alteamento-minas-rio", "Decisão do Copam publicada")])


class TestGravacao(unittest.TestCase):
    def setUp(self):
        self.cfg = {**copy.deepcopy(CFG), "ja_conhecido": [a.chave for a in cp.ler_anm(CASOS, lambda *_: anm())]}

    def rodar(self, sb, achados):
        return cp.executar(sb, self.cfg, E1, "homologacao", achados, [])

    def test_conhecido_nao_entra_e_ato_igual_em_varios_processos_vira_um_fato(self):
        sb = banco()
        self.assertEqual(self.rodar(sb, cp.ler_anm(CASOS, lambda *_: anm()))["novos"], 0)
        dois = cp.ler_anm(CASOS, lambda *_: anm(mudam=("806.066/1977", "810.565/1976"), novo="361 - REQ LAV/EXIGÊNCIA PUBLICADA EM 05/01/2027"))
        self.assertEqual(self.rodar(sb, dois)["novos"], 1)
        e = sb.linhas("events")[-1]
        self.assertEqual((e["status_editorial"], e["carteira_id"], e["data_evento"], e["processo"]), ("em_apuracao", "c3", "2027-01-05", "806.066/1977; 810.565/1976"))
        self.assertTrue(e["status_enriquecimento"].startswith("Caso prioritário 2:"))
        self.assertIn("em 2 processos", e["titulo_fato"])
        self.assertEqual(self.rodar(sb, dois)["novos"], 0)      # segunda rodada não repete
        self.assertEqual(len(sb.linhas("events")), 2)
        self.assertEqual(len(sb.linhas("evidencias")), 2)
        self.assertEqual(sb.linhas("eventos_relacionados")[0]["event_relacionado_id"], "velho")
        self.assertEqual({t for t, _, _ in sb.alteradas}, {"execucoes"})      # nenhum fato existente foi alterado
        self.assertEqual(sb.linhas("event_scores"), [])

    def test_banco_de_teste_recusa_modulo_que_o_banco_real_nao_tem(self):
        with self.assertRaisesRegex(RuntimeError, "22P02"):
            banco().table("events").insert({"id_evento": "x", "empresa_id": E1, "modulo": "ACOMPANHAMENTO"}).execute()

    def test_falha_aparece_na_execucao(self):
        sb = banco()
        t = cp.executar(sb, self.cfg, E1, "homologacao", [], ["ANM: fora do ar"])
        self.assertEqual((t["erros"], sb.linhas("execucoes")[0]["status_final"]), (1, "falha"))


def pagina_aud(*linhas, total=None):
    n = len(linhas)
    return f"<div class='summary'>A exibir <b>1-{n}</b> de <b>{total or n}</b> itens.</div><table>" + "".join(linhas) + "</table>"


def aud(proc, sit="Audiência Solicitada", classe="classe 6", pub="01/10/2026", id=1):
    return f'<tr data-key="{id}">' + "".join(f"<td>{c}</td>" for c in ("URA", "VALE S.A.", "33.592.510/0164-09", proc, "A-05-03-7", pub, classe, sit, "20/11/2026")) + f'<td><a href="/licenciamento/site/view-audiencia?id={id}">Ver</a></td></tr>'


TCE = """<h2><span class="data-noticia-internas">15/12/2026 - </span><a href="/a.html/Noticia/1">Falta de estudo motiva suspensão de exploração</a></h2><a href="/a.html/Noticia/1">projeto de terras raras em Caldas</a>
<h2><span class="data-noticia-internas">16/12/2026 - </span><a href="/b.html/Noticia/2">Sempre um Papo com mineiros</a></h2><a href="/b.html/Noticia/2">evento cultural no auditório</a>
<h2><span class="data-noticia-internas">17/12/2026 - </span><a href="/c.html/Noticia/3">TCE decide sobre barragem em Conceição do Mato Dentro</a></h2>
<h2><span class="data-noticia-internas">01/12/2026 - </span><a href="/d.html/Noticia/4">Barragem antiga</a></h2>"""
FEED = """<?xml version="1.0"?><rss version="2.0"><channel>%s</channel></rss>"""
ITEM = "<item><title>%s</title><link>https://nacab.org.br/%s/</link><pubDate>%s</pubDate><description>%s</description></item>"


class TestVigias(unittest.TestCase):
    V, T = CFG["vigias"]

    def test_licenciamento_de_qualquer_empresa_menos_o_que_ja_e_caso_e_o_antigo(self):
        html = pagina_aud(aud("53729/2026/_/_"), aud("02335/2024/_/_", id=2), aud("9/2019/_/_", pub="01/10/2019", id=3))
        v = {**self.V, "semad_grandes": {**self.V["semad_grandes"], "classes": ["classe 6"]}}
        r = cp.ler_vigia_semad(v, CASOS, lambda *_: html, "audiencia", date(2027, 1, 5))
        self.assertEqual([(a.caso, a.processo, a.quem) for a in r], [("vigia-licenciamentos", "53729/2026", "VALE S.A.")])
        cheio = cp.completar_audiencia(r[0], lambda *_: "<th>Município(s) do Empreendimento</th><td>Itabira</td>")
        self.assertEqual(cp.titulo(v, [cheio]), "VALE S.A. em Itabira: Audiência pública do licenciamento: Audiência Solicitada")

    def test_semad_sem_filtro_falha(self):
        for html in ("<p>erro</p>", pagina_aud(aud("1/2026", classe="classe 2"))):
            with self.assertRaises(cp.FonteMudou):
                cp.ler_vigia_semad(self.V, CASOS, lambda *_: html, "audiencia", date(2027, 1, 5))

    def test_janeiro_sem_decisao_no_ano_nao_e_falha(self):
        self.assertEqual(cp.ler_vigia_semad(self.V, CASOS, lambda *_: "Não foram encontrados resultados", "licenca", date(2027, 3, 1)), [])

    def test_tribunal_de_contas(self):
        r = cp.ler_tce(self.T, CASOS, lambda *_: TCE)
        self.assertEqual([(a.caso, a.data) for a in r], [("vigia-tribunal-de-contas", "2026-12-15"), ("alteamento-minas-rio", "2026-12-17")])
        with self.assertRaises(cp.FonteMudou):
            cp.ler_tce(self.T, CASOS, lambda *_: "Untrusted Connection")

    def test_assessoria_so_o_que_fala_do_licenciamento_e_depois_do_inicio(self):
        feed = FEED % "".join((ITEM % ("Incra visita quilombo", "a", "Mon, 04 Jan 2027 10:00:00 +0000", "Conceição do Mato Dentro, alteamento"),
                               ITEM % ("Capela reaberta", "b", "Mon, 04 Jan 2027 10:00:00 +0000", "Conceição do Mato Dentro"),
                               ITEM % ("TJMG decide alteamento", "c", "Mon, 21 Dec 2026 10:00:00 +0000", "Conceição do Mato Dentro")))
        self.assertEqual([(a.caso, a.url) for a in cp.ler_assessoria(CASOS, lambda *_: feed)], [("alteamento-minas-rio", "https://nacab.org.br/a/")])

    def test_vigia_entra_como_a_apurar_sem_topo_na_carteira_certa(self):
        cfg = {**copy.deepcopy(CFG), "vigias": [{**v, "ativo": True} for v in CFG["vigias"]]}
        sb = banco()
        t = cp.executar(sb, cfg, E1, "homologacao", cp.ler_tce(self.T, [], lambda *_: TCE)[:1], [], ["Nacab: fora do ar"])
        e = sb.linhas("events")[-1]
        self.assertEqual((t["novos"], e["carteira_id"], e["status_enriquecimento"][:9], e["empresa"]), (1, "c5", "A apurar:", None))
        self.assertEqual(sb.linhas("execucoes")[0]["status_final"], "concluída")      # leitura complementar fora do ar não reprova a rodada

    def test_desligados_nao_leem_nada_a_mais(self):
        lidos = []

        class A:
            def get(self, url, params=None):
                lidos.append(url)
                raise RuntimeError("x")
        cp.ler_tudo({**CFG, "vigias": [{**v, "ativo": False} for v in CFG["vigias"]]}, A())
        self.assertFalse([u for u in lidos if "tce.mg" in u])


class TestConfiguracao(unittest.TestCase):
    def test_retrato_tem_os_nove_processos_e_o_alteamento(self):
        k = CFG["ja_conhecido"]
        self.assertEqual(len([x for x in k if x.startswith("anm|")]), 9)
        self.assertTrue(any(x.startswith("audiencia|2335/2024|") for x in k))

    def test_ordem_e_carteira(self):
        self.assertEqual([(c["ordem"], c["id"]) for c in CASOS], [(1, "alteamento-minas-rio"), (2, "serra-da-serpentina")])


if __name__ == "__main__":
    unittest.main()
