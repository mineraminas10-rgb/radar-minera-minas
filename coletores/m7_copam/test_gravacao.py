"""Gravação do M7: regras aprovadas, repetição sem duplicar e parada por bloqueio. Banco e rede simulados."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "comum"))

import acesso  # noqa: E402
import db_writer  # noqa: E402
import discovery  # noqa: E402
import extractor  # noqa: E402
import gravar  # noqa: E402
import planejamento as pl  # noqa: E402

EMP, CART, FONTE = "empresa-1", "carteira-4", "fonte-copam"
OBRIGATORIAS = {  # colunas sem valor padrão no banco (consulta de 26/12/2026)
    "events": ("empresa_id", "id_evento"), "documentos": ("empresa_id", "hash_documento", "url"),
    "evidencias": ("empresa_id", "trecho_literal"), "timeline_processual": ("event_id", "tipo_marco"),
}
UNICAS = {"events": ("empresa_id", "id_evento"), "documentos": ("empresa_id", "url", "hash_documento")}


class Consulta:
    def __init__(self, banco, tabela):
        self.banco, self.tabela, self.filtros, self.faixa = banco, tabela, [], None
        self.acao, self.dados = "select", None

    def select(self, *_):
        return self

    def order(self, *_, **__):
        return self

    def eq(self, coluna, valor):
        self.filtros.append((coluna, valor))
        return self

    def limit(self, n):
        self.faixa = (0, n - 1)
        return self

    def range(self, ini, fim):
        self.faixa = (ini, fim)
        return self

    def insert(self, linha):
        self.acao, self.dados = "insert", linha
        return self

    def update(self, dados):
        self.acao, self.dados = "update", dados
        return self

    def execute(self):
        linhas = self.banco.tabelas.setdefault(self.tabela, [])
        achadas = [x for x in linhas if all(x.get(c) == v for c, v in self.filtros)]
        if self.acao == "insert":
            for c in OBRIGATORIAS.get(self.tabela, ()):
                if self.dados.get(c) is None:
                    raise RuntimeError(f"{self.tabela}.{c} é obrigatória")
            if self.tabela in ("documentos", "evidencias"):  # gatilho trg_deriva_empresa
                if not any(e["id"] == self.dados.get("event_id") for e in self.banco.tabelas["events"]):
                    raise RuntimeError("evento_inexistente_ou_sem_empresa")
            chave = UNICAS.get(self.tabela)
            if chave and any(all(x[c] == self.dados[c] for c in chave) for x in linhas):
                raise RuntimeError(f"duplicate key em {self.tabela}")
            achadas = [{"id": f"{self.tabela}-{len(linhas) + 1}", **self.dados}]
            linhas.extend(achadas)
        elif self.acao == "update":
            self.banco.updates.append((self.tabela, self.dados))
            for x in achadas:
                x.update(self.dados)
        elif self.faixa:
            achadas = achadas[self.faixa[0]:self.faixa[1] + 1]
        return mock.Mock(data=[dict(x) for x in achadas])


class Banco:
    def __init__(self, eventos=()):
        self.updates = []
        self.tabelas = {
            "sources": [{"id": FONTE, "empresa_id": EMP, "url_base": discovery.URL_BASE}],
            "carteira_fontes": [{"source_id": FONTE, "empresa_id": EMP, "carteira_id": CART}],
            "events": [{"id": f"ev-antigo-{i}", "empresa_id": EMP, "modulo": "M7_copam_cmi", **e}
                       for i, e in enumerate(eventos)],
        }

    def table(self, nome):
        return Consulta(self, nome)

    def n(self, tabela):
        return len(self.tabelas.get(tabela, []))


class Acesso:
    """Faz o papel do Acessador: registra cada GET e pode falhar ou bloquear numa URL."""

    def __init__(self, bloquear=(), falhar=()):
        self.registros, self.sink, self.bloquear, self.falhar = [], None, bloquear, falhar

    def get(self, url, params=None):
        reg = {"url_original": url, "url_requisitada": url, "resultado": "ok", "hash": "h-" + url, "motivo_interrupcao": None}
        if url in self.bloquear or url in self.falhar:
            reg.update(resultado="barreira" if url in self.bloquear else "erro_http", hash=None)
        self.registros.append(reg)
        if self.sink:
            self.sink(reg)
        if url in self.bloquear:
            raise acesso.BarreiraDeAcesso("barreira", "403:proibido", reg)
        if url in self.falhar:
            raise acesso.AcessoInterrompido("erro_http", "HTTP 500", reg)
        return mock.Mock(corpo=b"%PDF-1.4", texto="")


def item(numero="11.2", processo="1317/2023", municipio="Ouro Preto", trecho=None, vigente=True, pauta="p.pdf", **k):
    return {"numero": numero, "processo": processo, "municipio": municipio, "empresa": "Vale S.A.",
            "projeto": "Mina de Timbopeba", "texto": f"{numero} Vale S.A. - {municipio}/MG - {processo}",
            "pauta_nome": pauta, "pauta_url": pauta, "trecho": trecho, "vigente": vigente, **k}


def reuniao(id_="2096", data="2026-12-23", itens=None, documentos=(), decisoes=(), titulo="143ª RO da CMI (Continuação)"):
    itens = [item()] if itens is None else itens
    return {"id_reuniao": id_, "titulo": titulo, "data_iso": data, "url_view": f"https://x/view-externo?id={id_}",
            "pautas": [{"nome": u, "url": u, "leitura": "ok", "erro": None} for u in dict.fromkeys(i["pauta_url"] for i in itens)],
            "documentos": list(documentos), "decisao": {"presente": bool(decisoes), "links": list(decisoes)},
            "itens_pauta": itens}


class TestPlanejamento(unittest.TestCase):
    def test_evento_novo(self):
        plano = pl.planejar([reuniao()], [])
        (e,) = plano["eventos"]
        self.assertEqual((e["acao"], e["id_evento"]), ("criar", "copam-cmi-proc-1317-2023"))
        self.assertEqual(e["campos"], {
            "titulo_fato": "Vale S.A. - Mina de Timbopeba: em pauta na 143ª RO da CMI (Continuação)",
            "empresa": "Vale S.A.", "municipio": "Ouro Preto", "processo": "1317/2023",
            "tipo_evento": "pauta_copam_cmi", "data_evento": "2026-12-23", "url_oficial": "https://x/view-externo?id=2096",
            "status_editorial": "em_apuracao", "revisao_humana": "Pendente"})

    def test_zeros_a_esquerda_nao_criam_outro_evento(self):
        existente = {"id": "e1", "id_evento": "copam-cmi-143-vale-brucutu", "processo": "00022/1995/066/2014",
                     "municipio": "Ouro Preto"}
        plano = pl.planejar([reuniao(itens=[item(processo="22/1995/66/2014")])], [existente])
        (e,) = plano["eventos"]
        self.assertEqual((e["acao"], e["id_evento"], e["campos"]), ("reaproveitar", "copam-cmi-143-vale-brucutu", None))
        self.assertEqual(plano["pendencias"], [])

    def test_numero_sei_nao_e_confundido_com_processo(self):
        self.assertEqual(pl.processos_do_texto("PA/SEI/Nº 2100.01.0006383/2025-28"), set())
        self.assertEqual(pl.processos_do_texto("PA 00237/1994/084/2008; 188/2024"), {"237/1994/84/2008", "188/2024"})

    def test_processo_143_2025_nao_se_confunde_com_a_143a_reuniao(self):
        self.assertEqual(pl.id_evento("143/2025"), "copam-cmi-proc-143-2025")

    def test_mesmo_processo_em_duas_reunioes_e_um_evento_com_a_data_mais_recente(self):
        plano = pl.planejar([reuniao(), reuniao("2090", "2026-12-18", titulo="143ª RO da CMI")], [])
        (e,) = plano["eventos"]
        self.assertEqual(len(e["aparicoes"]), 2)
        self.assertEqual(e["campos"]["data_evento"], "2026-12-23")

    def test_retificacao_usa_leia_se_e_guarda_as_outras_versoes(self):
        versoes = [item("9.1", "2849/2022", "Barão de Cocais", vigente=False),
                   item("9.1", "2849/2022", "Barão de Cocais", "onde_se_le", False, "r.pdf"),
                   item("9.1", "2849/2022", "Matozinhos", "leia_se", True, "r.pdf")]
        (e,) = pl.planejar([reuniao(itens=versoes)], [])["eventos"]
        self.assertEqual(e["campos"]["municipio"], "Matozinhos")
        self.assertEqual([v["campo"] for v in e["aparicoes"][0]["evidencias"]],
                         ["item_pauta", "item_pauta_onde_se_le", "item_pauta_leia_se"])

    def test_o_que_nao_e_seguro_vira_pendencia(self):
        r = reuniao(itens=[item("1.1", vigente=None), item("1.2", None), item("1.3", "5/2020")])
        r["pautas"].append({"nome": "ret", "url": "ret", "leitura": "falha_leitura", "erro": "x"})
        plano = pl.planejar([r], [{"id": "a", "id_evento": "a", "processo": "5/2020"}, {"id": "b", "id_evento": "b", "processo": "05/2020"}])
        self.assertEqual(plano["eventos"], [])
        self.assertEqual([p["motivo"] for p in plano["pendencias"]],
                         ["pauta_nao_lida", "versao_indefinida", "sem_numero_de_processo", "processo_com_mais_de_um_evento"])

    def test_municipio_diferente_do_gravado_e_avisado(self):
        ex = {"id": "e1", "id_evento": "antigo", "processo": "1317/2023", "municipio": "Mariana"}
        self.assertEqual([p["motivo"] for p in pl.planejar([reuniao()], [ex])["pendencias"]], ["municipio_diferente_do_gravado"])
        ex["municipio"] = "Itinga / Araçuaí"
        plano = pl.planejar([reuniao(itens=[item(municipio="Itinga e Araçuaí")])], [ex])
        self.assertEqual(plano["pendencias"], [])

    def test_documento_do_item_com_zero_a_esquerda(self):
        docs = [{"nome": "Item 06.1 AMG.pdf", "url": "d1"}, {"nome": "Item 16. Exame da Ata.pdf", "url": "d2"}]
        (e,) = pl.planejar([reuniao(itens=[item("6.1")], documentos=docs)], [])["eventos"]
        self.assertEqual([d["url"] for d in e["aparicoes"][0]["documentos"]], ["d1"])


class TestGravacao(unittest.TestCase):
    DOC = {"nome": "Item 11.2 Vale.pdf", "url": "doc.pdf"}
    DEC = {"nome": "Decisão assinada.pdf", "url": "dec.pdf"}

    def rodar(self, banco, reunioes, acessador=None):
        acessador = acessador or Acesso()

        def ler(a, *_):
            for r in reunioes:
                for p in r["pautas"]:
                    a.get(p["url"])
            return reunioes

        with mock.patch.object(gravar, "ler_fonte", ler), mock.patch.dict("os.environ", {}, clear=True):
            return gravar.executar(banco, acessador)

    def test_grava_evento_documentos_evidencias_e_marco(self):
        b = Banco()
        r = self.rodar(b, [reuniao(documentos=[self.DOC], decisoes=[self.DEC])])
        self.assertEqual((r["novo"], r["erros"], r["pendencias"]), (1, [], []))
        (ev,) = b.tabelas["events"]
        self.assertEqual((ev["modulo"], ev["empresa_id"], ev["carteira_id"], ev["fonte_id"]),
                         ("M7_copam_cmi", EMP, CART, FONTE))
        docs = {d["url"]: d for d in b.tabelas["documentos"]}
        self.assertEqual({u: d["event_id"] for u, d in docs.items()}, dict.fromkeys(("p.pdf", "doc.pdf", "dec.pdf"), ev["id"]))
        self.assertEqual([e["campo_sustentado"] for e in b.tabelas["evidencias"]], ["item_pauta", "decisao_da_reuniao_publicada"])
        (marco,) = b.tabelas["timeline_processual"]
        self.assertEqual((marco["tipo_marco"], marco["data_marco"]), ("documento", "2026-12-23"))
        self.assertEqual(marco["evidencia_id"], b.tabelas["evidencias"][0]["id"])
        self.assertEqual(b.tabelas["execucoes"][0]["status_final"], "concluída")
        (log,) = b.tabelas["log_coleta"]
        self.assertEqual(log["analisados"], log["novos"] + log["atualizados"] + log["identicos"] + log["descartados"])
        self.assertEqual(b.n("log_busca"), 3)

    def test_segunda_rodada_nao_grava_nada_de_novo(self):
        b = Banco()
        reunioes = [reuniao(documentos=[self.DOC], decisoes=[self.DEC])]
        self.rodar(b, reunioes)
        antes = {t: b.n(t) for t in ("events", "documentos", "evidencias", "timeline_processual")}
        r = self.rodar(b, reunioes)
        self.assertEqual((r["novo"], r["atualizado"], r["identico"]), (0, 0, 1))
        self.assertEqual({t: b.n(t) for t in antes}, antes)

    def test_evento_existente_so_recebe_acrescimos(self):
        antigo = {"id_evento": "copam-cmi-143-vale", "processo": "01317/2023", "municipio": "Ouro Preto",
                  "titulo_fato": "Título da redação", "status_editorial": "pronto_para_publicar", "revisao_humana": "Aprovado"}
        b = Banco([antigo])
        copia = dict(b.tabelas["events"][0])
        r = self.rodar(b, [reuniao(documentos=[self.DOC])])
        self.assertEqual((r["novo"], r["atualizado"]), (0, 1))
        self.assertEqual(b.tabelas["events"], [copia])
        self.assertEqual({t for t, _ in b.updates}, {"execucoes"})
        self.assertEqual(b.tabelas["timeline_processual"][0]["event_id"], copia["id"])

    def test_pauta_compartilhada_entra_uma_vez_e_fica_no_primeiro_evento(self):
        b = Banco()
        self.rodar(b, [reuniao(itens=[item(), item("12.1", "18251/2026", "Itabira")])])
        self.assertEqual((b.n("events"), b.n("documentos"), b.n("evidencias")), (2, 1, 2))
        self.assertEqual(b.tabelas["documentos"][0]["event_id"], b.tabelas["events"][0]["id"])
        self.assertEqual({v["documento_id"] for v in b.tabelas["evidencias"]}, {b.tabelas["documentos"][0]["id"]})

    def test_nova_rodada_completa_evento_que_ficou_sem_documentos(self):
        b = Banco()
        reunioes = [reuniao(documentos=[self.DOC])]
        with mock.patch.object(db_writer, "garantir_documento", side_effect=RuntimeError("banco recusou")):
            self.assertEqual(len(self.rodar(b, reunioes)["erros"]), 1)
        self.assertEqual((b.n("events"), b.n("documentos")), (1, 0))
        copia = dict(b.tabelas["events"][0])
        r = self.rodar(b, reunioes)
        self.assertEqual((r["novo"], r["atualizado"], r["erros"]), (0, 1, []))
        self.assertEqual([b.n(t) for t in ("events", "documentos", "evidencias", "timeline_processual")], [1, 2, 1, 1])
        self.assertEqual(b.tabelas["events"], [copia])

    def test_bloqueio_nao_grava_evento_e_fica_registrado(self):
        b = Banco()
        with self.assertRaises(acesso.BarreiraDeAcesso):
            self.rodar(b, [reuniao(documentos=[self.DOC])], Acesso(bloquear=["doc.pdf"]))
        self.assertEqual([b.n(t) for t in ("events", "documentos", "evidencias", "timeline_processual")], [0, 0, 0, 0])
        self.assertEqual(b.tabelas["execucoes"][0]["status_final"], "falha")

    def test_documento_que_nao_abre_vira_pendencia(self):
        b = Banco()
        r = self.rodar(b, [reuniao(documentos=[self.DOC])], Acesso(falhar=["doc.pdf"]))
        self.assertEqual((r["novo"], [p["motivo"] for p in r["pendencias"]]), (1, ["documento_nao_aberto"]))
        self.assertEqual([d["url"] for d in b.tabelas["documentos"]], ["p.pdf"])

    def test_erro_em_um_evento_nao_impede_os_demais(self):
        b = Banco()
        original = db_writer.criar_evento

        def criar(sb, id_evento, *a):
            if id_evento.endswith("1317-2023"):
                raise RuntimeError("banco recusou")
            return original(sb, id_evento, *a)

        with mock.patch.object(db_writer, "criar_evento", criar):
            r = self.rodar(b, [reuniao(itens=[item(), item("12.1", "18251/2026", "Itabira")])])
        self.assertEqual((r["novo"], len(r["erros"])), (1, 1))
        self.assertEqual(b.tabelas["execucoes"][0]["status_final"], "parcial")

    def test_sem_carteira_definida_nao_le_nem_grava(self):
        b, a = Banco(), Acesso()
        b.tabelas["carteira_fontes"] = []
        with self.assertRaises(Exception):
            self.rodar(b, [reuniao()], a)
        self.assertEqual((a.registros, b.n("execucoes")), ([], 0))


class TestPreservarSemPerderNovidade(unittest.TestCase):
    """Rodada por regras: o processo que já tem evento fica intacto, mas o que a Copam publicar de novo entra."""

    def setUp(self):
        p = mock.patch.dict("os.environ", {"RADAR_PRESERVAR_EXISTENTES": "1"})
        p.start()
        self.addCleanup(p.stop)

    def antigo(self, **k):
        return Banco([{"id_evento": "copam-m7-antigo", "processo": "01317/2023", "municipio": "Ouro Preto",
                       "titulo_fato": "título do editor", "status_editorial": "publicado", "data_evento": "2026-11-20",
                       "created_at": "2026-12-01T10:00:00Z", **k}])

    def rodar_com(self, banco, reunioes):
        def coletar(**k):
            for r in reunioes:
                for p in r["pautas"]:
                    k["acessador"].get(p["url"])
            return reunioes

        with mock.patch.object(gravar.coletor, "coletar", side_effect=coletar):
            return gravar.executar(banco, Acesso(), hoje=date(2026, 12, 26))

    def test_volta_a_pauta_em_reuniao_posterior(self):
        b = self.antigo()
        r = self.rodar_com(b, [reuniao()])
        self.assertEqual([n["tipo"] for n in r["novidades"]], ["nova_passagem_em_pauta"])
        self.assertEqual((r["atualizado"], b.n("events")), (1, 1))
        self.assertEqual(b.tabelas["events"][0]["titulo_fato"], "título do editor")
        self.assertEqual([t for t, _ in b.updates if t != "execucoes"], [])
        self.assertEqual(self.rodar_com(b, [reuniao()])["novidades"], [])

    def test_decisao_publicada_depois_da_pauta(self):
        b = self.antigo()
        self.rodar_com(b, [reuniao()])
        r = self.rodar_com(b, [reuniao(decisoes=[{"url": "d.pdf", "nome": "Decisão"}])])
        self.assertEqual([n["tipo"] for n in r["novidades"]], ["decisao_publicada"])

    def test_pauta_antiga_fica_fora_mas_a_decisao_dela_entra(self):
        b = self.antigo()
        velha = reuniao(id_="1900", data="2026-10-01", decisoes=[{"url": "d.pdf", "nome": "Decisão"}])
        r = self.rodar_com(b, [velha])
        self.assertEqual([n["tipo"] for n in r["novidades"]], ["decisao_publicada"])
        self.assertEqual([a["id_reuniao"] for a in r["anteriores"]], ["1900"])
        self.assertEqual(b.n("timeline_processual"), 0)

    def test_reuniao_extraordinaria_antes_de_um_marco_futuro(self):
        b = self.antigo()
        self.rodar_com(b, [reuniao(id_="2100", data="2027-01-30")])
        r = self.rodar_com(b, [reuniao(id_="2099", data="2026-12-29")])
        self.assertEqual([n["tipo"] for n in r["novidades"]], ["nova_passagem_em_pauta"])


class TestLinhaDeComando(unittest.TestCase):
    def test_padrao_e_simular_sem_tocar_no_banco(self):
        with tempfile.TemporaryDirectory() as pasta:
            arq = Path(pasta) / "e.json"
            arq.write_text(json.dumps([{"id_evento": "antigo", "processo": "1317/2023", "municipio": "Ouro Preto"}]), encoding="utf-8")
            saida = io.StringIO()
            with mock.patch.object(gravar, "ler_fonte", lambda *_: [reuniao()]), \
                    mock.patch.object(db_writer, "get_client", side_effect=AssertionError("não pode abrir o banco")), \
                    contextlib.redirect_stdout(saida):
                self.assertEqual(gravar.main(["--eventos-existentes", str(arq)]), 0)
        self.assertIn("SIMULAÇÃO: nada foi gravado", saida.getvalue())
        self.assertIn("0 eventos a criar, 1 já existentes", saida.getvalue())

    def test_simulacao_lendo_o_banco_so_le(self):
        b = Banco()
        antes = json.dumps(b.tabelas)
        with mock.patch.object(gravar, "ler_fonte", lambda *_: [reuniao()]), \
                mock.patch.object(db_writer, "get_client", return_value=b), \
                mock.patch.dict("os.environ", {}, clear=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(gravar.main([]), 0)
        self.assertEqual((json.dumps(b.tabelas), b.updates), (antes, []))


class TestLeituraDoItem(unittest.TestCase):
    def test_empresa_e_projeto(self):
        casos = {
            "11.2 Vale S.A. - Mina de Timbopeba (Obras) - Atividades e empreendimentos - Ouro Preto/MG": ("Vale S.A.", "Mina de Timbopeba (Obras)"),
            "6.1 AMG Brasil S.A./Ampliação Mina Volta Grande - Atividades ou - Nazareno/MG": ("AMG Brasil S.A.", "Ampliação Mina Volta Grande"),
            "14.1 Água Quente Ltda./SPE Belmont Girau Mineração Ltda. - Extração de areia - Itabira/MG": ("Água Quente Ltda./SPE Belmont Girau Mineração Ltda.", None),
            "13.1 Vale S.A. - Complexo de Itabira - Usina II - Unidade de Tratamento de Minerais - Itabira/MG": ("Vale S.A.", "Complexo de Itabira - Usina II"),
            "7.1 ITAMINAS COMÉRCIO DE MINÉRIOS S/A - Lavra a céu aberto - Sarzedo/MG": ("ITAMINAS COMÉRCIO DE MINÉRIOS S/A", None),
            "7.1 Fulana Ltda. - Algo desconhecido - Sarzedo/MG": ("Fulana Ltda.", None),
        }
        for texto, esperado in casos.items():
            self.assertEqual(extractor._empresa_e_projeto(texto), esperado, texto)

    def test_processo_sem_barra_antes_do_numero(self):
        (i,) = extractor.extrair_itens_pauta("10.1 Mineração X Ltda. - Varginha/MG - PA/SLA Nº 267/2024 - Classe 4.")
        self.assertEqual(i.processo, "267/2024")

    def test_item_acaba_antes_da_secao_e_sem_o_rodape_do_sei(self):
        texto = ("10.1 Vale S.A. - Mina de Brucutu - Lavra a céu\n"
                 "https://www.sei.mg.gov.br/sei/controlador.php?acao=x 1/2\n"
                 "03/12/2026, 15:34 SEI/GOVMG - 155207935 - Pauta\n"
                 "aberto - São Gonçalo do Rio Abaixo/MG - PA/Nº 00022/1995/066/2014 - Classe 6. Apresentação: DGR/PLS.\n"
                 "11. Processos Administrativos para exame:\n11.1 CSN - Pedro Leopoldo/MG - PA/Nº 1/2007. Apresentação: URA.\n"
                 "12. Assuntos gerais.\nDocumento assinado eletronicamente")
        a, b = extractor.extrair_itens_pauta(texto)
        self.assertEqual(a.texto, "10.1 Vale S.A. - Mina de Brucutu - Lavra a céu aberto - São Gonçalo do Rio Abaixo/MG - "
                                  "PA/Nº 00022/1995/066/2014 - Classe 6. Apresentação: DGR/PLS.")
        self.assertTrue(b.texto.endswith("Apresentação: URA."))


if __name__ == "__main__":
    unittest.main()
