"""Casos prioritários: novidade entra uma vez, no topo; o já conhecido não entra; nada existente é alterado; fonte estranha falha."""
import copy, json, os, sys, unittest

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
    return Banco(carteiras=[{"id": "c4", "nome": "4 · Licenciamento e água", "empresa_id": E1, "ativa": True}, {"id": "c3", "nome": "3 · Direitos e regulação", "empresa_id": E1, "ativa": True}],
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

    def test_falha_aparece_na_execucao(self):
        sb = banco()
        t = cp.executar(sb, self.cfg, E1, "homologacao", [], ["ANM: fora do ar"])
        self.assertEqual((t["erros"], sb.linhas("execucoes")[0]["status_final"]), (1, "falha"))


class TestConfiguracao(unittest.TestCase):
    def test_retrato_tem_os_nove_processos_e_o_alteamento(self):
        k = CFG["ja_conhecido"]
        self.assertEqual(len([x for x in k if x.startswith("anm|")]), 9)
        self.assertTrue(any(x.startswith("audiencia|2335/2024|") for x in k))

    def test_ordem_e_carteira(self):
        self.assertEqual([(c["ordem"], c["id"]) for c in CASOS], [(1, "alteamento-minas-rio"), (2, "serra-da-serpentina")])


if __name__ == "__main__":
    unittest.main()
