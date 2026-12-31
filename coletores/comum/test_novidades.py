"""Preservar o histórico não pode esconder fato novo: regras de novidade e os quatro coletores de módulo."""
import importlib
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import novidades as nv  # noqa: E402
import regra_execucao  # noqa: E402
from banco_falso import Banco  # noqa: E402

EMP = "emp-1"
PRESERVAR = {regra_execucao.VAR_PRESERVAR: "1", "RADAR_CARTAS_ORIGEM": "codigo"}
MODULOS_LOCAIS = ("main", "db_writer", "signals", "scoring", "checklist_editorial", "classificacao_scm", "discovery",
                  "extractor", "consolidacao", "campos_comunicado", "ingestao_scm", "criticidade_caso")


def modulo(pasta):
    for n in MODULOS_LOCAIS:
        sys.modules.pop(n, None)
    caminho = os.path.join(os.path.dirname(AQUI), pasta)
    sys.path.insert(0, caminho)
    try:
        return importlib.import_module("main")
    finally:
        sys.path.remove(caminho)


def evento(id_evento, **k):
    return {"id": "ev-1", "id_evento": id_evento, "empresa_id": EMP, "data_evento": "2026-11-10", "status_editorial": "publicado",
            "titulo_fato": "título do editor", "created_at": "2026-12-01T00:00:00Z", **k}


class TestRegras(unittest.TestCase):
    def separar(self, *fatos, **banco):
        b = Banco(**banco)
        return nv.separar(list(fatos), nv.conhecido(b, evento("e")), "ev-1")

    def test_mesmo_texto_em_outra_data_e_outro_ato(self):
        tl = [{"id": "t", "event_id": "ev-1", "trecho_literal": "Relatório anual entregue", "data_marco": "2026-11-10"}]
        s = self.separar(nv.Fato("ato", "Relatório anual  entregue", "2026-11-10"),
                         nv.Fato("ato", "Relatório anual entregue", "2026-12-20"), timeline_processual=tl)
        self.assertEqual([len(s[k]) for k in ("novos", "repetidos")], [1, 1])

    def test_ato_antigo_que_faltava_nao_e_novidade(self):
        s = self.separar(nv.Fato("ato", "Ato de 2020", "2020-01-01"))
        self.assertEqual((len(s["novos"]), len(s["anteriores"])), (0, 1))

    def test_ato_depois_da_criacao_do_evento_entra_mesmo_com_marco_futuro(self):
        tl = [{"id": "t", "event_id": "ev-1", "trecho_literal": "Reunião marcada", "data_marco": "2027-01-30"}]
        s = self.separar(nv.Fato("ato", "Ato intermediário", "2026-12-28"), timeline_processual=tl)
        self.assertEqual(len(s["novos"]), 1)

    def test_recorte_cortado_e_reconhecido_e_sem_trecho_nao_grava(self):
        longo = "Indefere o pedido de outorga por insuficiência de informações técnicas apresentadas. " * 3
        ev = [{"id": "x", "event_id": "ev-1", "trecho_literal": longo[:100]}]
        s = self.separar(nv.Fato("ato", longo, "2026-12-20"), nv.Fato("ato", " ", "2026-12-20"), evidencias=ev)
        self.assertEqual([len(s[k]) for k in ("novos", "repetidos", "sem_prova")], [0, 1, 1])

    def test_registrar_duas_vezes_nao_duplica_nem_altera_o_evento(self):
        b = Banco(events=[evento("e")])
        f = nv.Fato("ato", "Cancela a portaria", "2026-12-20", "https://x/a.doc", "h1")
        self.assertEqual(len(nv.registrar(b, EMP, evento("e"), [f])), 1)
        self.assertEqual(nv.registrar(b, EMP, evento("e"), [f]), [])
        self.assertEqual([len(b.linhas(t)) for t in ("evidencias", "timeline_processual", "documentos")], [1, 1, 1])
        self.assertEqual(b.alteradas, [])

    def test_guarda_de_qual_processo_e_o_ato_sem_mudar_a_impressao(self):
        b = Banco(events=[evento("e")])
        com, sem = (nv.Fato("ato", "Exigência publicada", "2026-12-20", processo=p) for p in ("830.125/2020", None))
        nv.registrar(b, EMP, evento("e"), [com])
        self.assertEqual(b.linhas("evidencias")[0]["resumo_extraido"], "Processo 830.125/2020")
        self.assertEqual(nv.registrar(b, EMP, evento("e"), [sem]), [])                       # o mesmo ato, lido sem o número, continua repetido

    def test_mesmo_processo_so_relaciona_dentro_da_empresa(self):
        b = Banco(events=[evento("a", processo="1/2020"), {**evento("b", processo="1/2020"), "id": "ev-2"},
                          {**evento("c", processo="1/2020"), "id": "ev-3", "empresa_id": "outra"}])
        self.assertEqual(nv.vincular_mesmo_processo(b, EMP, "ev-2", "1/2020"), 1)
        self.assertEqual(b.linhas("eventos_relacionados")[0]["event_relacionado_id"], "ev-1")


@mock.patch.dict(os.environ, PRESERVAR)
class TestModulos(unittest.TestCase):
    def conferir_intacto(self, b):
        self.assertEqual([a for a in b.alteradas if a[0] == "events"], [])
        self.assertEqual(b.linhas("events")[0]["titulo_fato"], "título do editor")
        self.assertEqual(b.linhas("event_scores"), [])

    def test_m6_ato_posterior_entra_e_repetido_nao(self):
        m = modulo("m6_outorgas")
        b = Banco(events=[evento(m.construir_id_evento("Portaria 10/2026"))])
        def ato(trecho, data):
            return m.AtoParaProcessar(processo_ou_portaria="Portaria 10/2026", titular="Mineração X", trecho_decisorio=trecho,
                                      municipio="Itabira", data_decisao=data, url_documento="https://x/arquivos/ptp1.doc", hash_documento="h")
        novo = m.processar_ato(b, "x", ato("Fica cancelada a Portaria 10/2026.", "2026-12-20"), empresa_id=EMP)
        self.assertEqual((novo["acao"], len(novo["novidades"])), ("novidade", 1))
        self.assertEqual(m.processar_ato(b, "x", ato("Fica cancelada a Portaria 10/2026.", "2026-12-20"), empresa_id=EMP)["acao"], "preservado")
        self.assertEqual(m.processar_ato(b, "x", ato("Outorga concedida em 2019.", "2019-01-01"), empresa_id=EMP)["acao"], "preservado")
        self.assertEqual(m.contagens_log_coleta([novo], 1)["atualizados"], 1)
        self.assertIn("https://x/arquivos/ptp1.doc", m.documentos_ja_processados(b, EMP))
        self.conferir_intacto(b)

    def test_m8_so_reabre_comunicado_que_mudou_de_arquivo(self):
        m = modulo("m8_acidentes")
        url = "https://meioambiente.mg.gov.br/x/view_file/{}"
        b = Banco(events=[evento(m.construir_id_evento("179"), hash_versao="h-velho")],
                  m8_acidentes_detalhe=[{"id": "d", "empresa_id": EMP, "protocolo_semad": "179", "ano": 2026, "url_detalhe": url.format(11)}])
        def item(arq):
            return SimpleNamespace(protocolo="179", ano=2026, id_arquivo=arq, url_detalhe=url.format(arq), data_publicada="01/12/2026", titulo_fonte="t", municipio="Itabira")
        def lido(h):
            return SimpleNamespace(status_processamento="processado", texto="Comunicado 179 retificado: volume maior", hash_documento=h, motivo_falha=None, paginas_processadas=0)
        with mock.patch.object(m.extractor, "extrair", return_value=lido("h-novo")) as extrair:
            self.assertEqual(m.processar_item(b, "x", "f", item("11"), empresa_id=EMP, acessador=object())["acao"], "preservado")
            extrair.assert_not_called()
            self.assertEqual(m.processar_item(b, "x", "f", item("12"), empresa_id=EMP, acessador=object())["acao"], "novidade")
            self.assertEqual(m.comunicados_republicados(b, EMP, [item("12")]), [])
        with mock.patch.object(m.extractor, "extrair", return_value=lido("h-velho")):
            self.assertEqual(m.processar_item(b, "x", "f", item("13"), empresa_id=EMP, acessador=object())["acao"], "preservado")
        self.conferir_intacto(b)

    def test_m9a_ato_novo_do_mesmo_caso(self):
        m = modulo("m9a_movimentacoes")
        b = Banco(events=[evento("m9a-1")], timeline_processual=[
            {"id": "t", "event_id": "ev-1", "trecho_literal": "Guia nº 61/2023 emitida", "data_marco": "2023-05-01"}])
        A = m.consolidacao.Ato
        atos = [A("830.649/2020", "Guia de utilização", "2023-05-01", texto_narrativo="Guia nº 61/2023 emitida"),
                A("830.649/2020", "Guia de utilização", "2026-12-20", texto_narrativo="Guia nº 61/2023 cassada")]
        self.assertEqual([n["trecho"] for n in m._acrescentar_novidades(b, evento("m9a-1"), atos, EMP)], ["Guia nº 61/2023 cassada"])
        self.assertEqual(m._acrescentar_novidades(b, evento("m9a-1"), atos, EMP), [])
        self.conferir_intacto(b)


if __name__ == "__main__":
    unittest.main()
