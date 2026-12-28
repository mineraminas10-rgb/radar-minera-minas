"""As cinco etapas da recuperação: onde cada falha para, o que a retomada repete e o que ela não repete. Sem rede."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest import mock

import acesso
import agenda
import execucao_generica as eg
import recuperacao as rec
from banco_falso import Banco, Consulta
from regras_config import Grupo, Regra, erros_config

HOJE = date(2026, 12, 28)
EMP, CART = {"id": "emp", "slug": "e"}, {"id": "cart", "empresa_id": "emp", "nome": "C", "banda_a_min": 80, "banda_b_min": 60, "banda_c_min": 35}
FONTE = {"id": "fonte", "nome": "Fonte", "url_base": "https://dados.exemplo.gov.br/lista", "empresa_id": "emp"}
CONFIG = {
    "schema": "radar-regra/1", "chave": "contratos", "adaptador": "json-listagem",
    "execucao": {"dias_semana": ["seg"], "timeout_minutos": 10, "horarios": ["09:00", "19:00"]},
    "captura": {"lista": "itens", "campos": {"id": "id", "orgao": "orgao"}, "pagina": {"campo": "p", "total_paginas": "paginas"},
                "expandir": {"url": "https://dados.exemplo.gov.br/item/{id}", "lista": "votos", "campos": {"voto": "voto"}}},
    "identidade": {"prefixo": "contrato-", "campos": ["id"]}, "filtros": {"incluir": [], "excluir": []}, "novidade": {"vigiar": ["voto"]},
    "evento": {"tipo_evento": "contrato_teste", "titulo": "Contrato {id}", "mapa": {}}, "pontuacao": {"base": 70},
    "encaminhamento": {"status_inicial": "em_apuracao", "revisao_inicial": "Pendente", "prioridades_fila": ["A", "B"], "ia": "nunca"}}
LISTA, ITEM = "https://dados.exemplo.gov.br/lista", "https://dados.exemplo.gov.br/item/"


def em(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=agenda.BRASILIA)


class Site:
    """Duas páginas com um item cada e um detalhe por item. `trocas`: {(endereço, página): (status, corpo)}."""

    def __init__(self):
        self.trocas, self.pedidos = {}, []

    def get(self, url, params=None, **_):
        p = (params or {}).get("p")
        self.pedidos.append(f"{url.rsplit('/', 1)[1]}{f'?{p}' if p else ''}")
        bom = {"itens": [{"id": p, "orgao": "PBH"}], "paginas": 2} if p else {"votos": [{"voto": "sim"}]}
        status, corpo = self.trocas.get((url, p), (200, json.dumps(bom).encode()))
        if status is None:
            raise acesso.requests.ConnectionError("fora do ar")
        completa = f"{url}?p={p}" if p else url
        return SimpleNamespace(status_code=status, url=completa, headers={"Content-Type": "application/json"}, content=corpo,
                               request=SimpleNamespace(url=completa))


class Base(unittest.TestCase):
    def setUp(self):
        self.sb, self.site = Banco(), Site()
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = pasta.name
        for p in (mock.patch.dict(os.environ, {rec.VAR_ORIGINAIS: self.pasta}), mock.patch.object(acesso.time, "sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("RADAR_CACHE_CAPTURA", None)
        espera = mock.patch.object(eg, "criar_acessador", self._sem_espera(eg.criar_acessador))
        espera.start()
        self.addCleanup(espera.stop)

    @staticmethod
    def _sem_espera(criar):
        def f(*a, **k):
            x = criar(*a, **k)
            x.espera = lambda s: None
            return x
        return f

    def rodar(self, agora="2026-12-28T09:05", hoje=HOJE, leitura="cap", **mudar):
        self.site.pedidos = []
        r = Regra(id="regra", versao=1, nome="R", tipo_evento="contrato_teste", config={**CONFIG, **mudar}, empresa=EMP, carteira=CART, fonte=FONTE)
        saida = eg.executar(self.sb, Grupo(captura=leitura, regras=[r]), "teste", "m", hoje, self.site, em(agora))[0]
        self.assertEqual(self.sb.linhas("execucoes")[-1]["totais"]["recuperacao"], saida["recuperacao"])     # é isto que fica no banco
        json.dumps(saida["recuperacao"])
        return saida

    def etapas(self, saida):
        return [e["situacao"] for e in saida["recuperacao"]["etapas"]]


class TestEtapas(Base):
    def test_tudo_certo_conclui_e_apaga_os_originais(self):
        r = self.rodar()
        self.assertEqual((r["status"], r["novos"], r["recuperacao"]["situacao"], r["recuperacao"]["etapa_pendente"]), ("concluída", 2, "concluida", None))
        self.assertEqual(self.etapas(r), ["concluida"] * 5)
        self.assertEqual(os.listdir(self.pasta), [])

    def test_etapa_1_endereco_que_nao_existe_espera_uma_pessoa(self):
        self.site.trocas[(LISTA, 1)] = (404, b"")
        r = self.rodar()
        self.assertEqual((r["recuperacao"]["situacao"], r["recuperacao"]["etapa_pendente"]), ("precisa_de_pessoa", "origem_localizada"))
        self.assertEqual(self.etapas(r), ["falhou"] + ["nao_iniciada"] * 4)

    def test_etapa_1_endereco_de_outro_site(self):
        r = self.rodar(captura={**CONFIG["captura"], "url": "https://outro.exemplo.com/lista"})
        self.assertEqual((r["recuperacao"]["etapa_pendente"], r["recuperacao"]["situacao"], self.site.pedidos), ("origem_localizada", "precisa_de_pessoa", []))

    def test_etapa_2_retoma_so_a_pagina_que_faltou(self):
        self.site.trocas[(LISTA, 2)] = (None, b"")
        r1 = self.rodar()
        self.assertEqual((r1["status"], r1["recuperacao"]["situacao"], r1["recuperacao"]["etapa_pendente"]), ("falha", "retomar", "original_obtido"))
        self.assertEqual(self.etapas(r1), ["concluida", "falhou"] + ["nao_iniciada"] * 3)
        self.site.trocas.clear()
        r2 = self.rodar("2026-12-28T10:05")
        self.assertEqual(self.site.pedidos, ["lista?2", "1", "2"])                         # a página 1 não foi pedida de novo
        x = r2["recuperacao"]
        self.assertEqual((x["id"], x["tentativa"], x["situacao"], x["originais_reaproveitados"], r2["novos"]),
                         (r1["recuperacao"]["id"], 2, "concluida", 1, 2))
        self.assertEqual(x["etapas"][0], r1["recuperacao"]["etapas"][0])                    # guarda quando a etapa 1 terminou
        self.assertEqual(os.listdir(self.pasta), [])

    def test_etapa_2_barreira_nunca_e_repetida_sozinha(self):
        self.site.trocas[(LISTA, 1)] = (403, b"")
        r = self.rodar()
        self.assertEqual((r["recuperacao"]["situacao"], r["recuperacao"]["etapa_pendente"]), ("precisa_de_pessoa", "original_obtido"))

    def test_etapa_2_detalhe_que_nao_abriu_volta_sozinho(self):
        self.site.trocas[(ITEM + "2", None)] = (None, b"")
        r1 = self.rodar()
        self.assertEqual((r1["status"], self.etapas(r1)), ("parcial", ["concluida", "parcial", "concluida", "concluida", "concluida"]))
        self.site.trocas.clear()
        r2 = self.rodar("2026-12-28T10:05")
        self.assertEqual((self.site.pedidos, r2["recuperacao"]["situacao"], r2["identicos"], r2["atualizados"]), (["2"], "concluida", 1, 1))

    def test_etapa_3_pede_de_novo_so_o_arquivo_que_nao_abriu(self):
        self.site.trocas[(LISTA, 2)] = (200, b"<h1>manutencao</h1>")
        r1 = self.rodar()
        self.assertEqual((r1["recuperacao"]["situacao"], r1["recuperacao"]["etapa_pendente"]), ("retomar", "conteudo_lido"))
        r2 = self.rodar("2026-12-28T10:05")
        self.assertEqual((self.site.pedidos, r2["recuperacao"]["situacao"]), (["lista?2"], "precisa_de_pessoa"))     # mesmo conteúdo, mesma falha
        self.assertIn("mesmo conteúdo", r2["recuperacao"]["pendencias"][0]["motivo"])

    def test_etapa_3_busca_vazia_nao_e_zero(self):
        self.site.trocas[(LISTA, 1)] = (200, b'{"itens": [], "paginas": 1}')
        self.assertEqual(self.rodar()["status"], "concluída")                              # sem a conferência na regra, nada muda
        r = self.rodar("2026-12-28T10:05", recuperacao={"minimo_registros": 1})
        self.assertEqual((r["status"], r["recuperacao"]["etapa_pendente"], r["recuperacao"]["situacao"]), ("parcial", "conteudo_lido", "retomar"))
        self.site.trocas.clear()
        self.assertEqual(self.rodar("2026-12-28T11:05", recuperacao={"minimo_registros": 1})["novos"], 2)

    def test_etapa_4_ato_que_nao_e_o_procurado_nao_vira_evento(self):
        cond = {"nome": "é da Câmara", "campo": "orgao", "igual": ["CMBH"]}
        self.site.trocas[(LISTA, 1)] = (200, b'{"itens": [{"id": 1, "orgao": "CMBH"}, {"id": 9, "orgao": "PBH"}], "paginas": 1}')
        r = self.rodar(recuperacao={"conferir": [cond]})
        self.assertEqual((r["novos"], self.etapas(r)[3], r["recuperacao"]["situacao"]), (1, "parcial", "precisa_de_pessoa"))
        self.assertEqual(r["pendencias"], [{"id_evento": "contrato-9", "motivo": "conferencia:é da Câmara"}])

    def falhar_em(self, tabela, vezes=1):
        original, restam = Consulta.execute, [vezes]

        def executar(q):
            if q.tabela == tabela and q.acao == "insert" and restam[0]:
                restam[0] -= 1
                raise RuntimeError("banco fora do ar")
            return original(q)
        return mock.patch.object(Consulta, "execute", executar)

    def test_etapa_5_completa_o_evento_gravado_pela_metade(self):
        for tabela in ("documentos", "evidencias", "event_scores"):
            with self.subTest(tabela):
                self.sb = Banco()
                with self.falhar_em(tabela):
                    r1 = self.rodar()
                self.assertEqual((r1["novos"], r1["recuperacao"]["etapa_pendente"], r1["recuperacao"]["gravacao_pendente"]),
                                 (1, "evidencia_preservada", ["contrato-1"]))
                r2 = self.rodar("2026-12-28T10:05")
                self.assertEqual((self.site.pedidos, r2["novos"], r2["identicos"], r2["novidades"]), ([], 1, 1, []))
                self.assertEqual((r2["recuperacao"]["situacao"], r2["recuperacao"]["gravacao_pendente"]), ("concluida", []))
                self.assertEqual([len(self.sb.linhas(t)) for t in ("events", "event_scores", "evidencias")], [2, 2, 4])

    def test_etapa_5_nao_se_perde_se_a_fonte_cair_ou_mudar_a_ronda(self):
        with self.falhar_em("event_scores"):
            self.rodar()
        self.site.trocas[(LISTA, 1)] = (None, b"")
        r2 = self.rodar("2026-12-28T19:05")
        self.assertEqual(r2["recuperacao"]["gravacao_pendente"], ["contrato-1"])
        self.assertEqual(r2["recuperacao"]["anterior_sem_conclusao"]["etapa_pendente"], "evidencia_preservada")
        self.site.trocas.clear()
        self.rodar("2026-12-28T20:05")
        self.assertEqual(len(self.sb.linhas("event_scores")), 2)

    def test_etapa_5_atualizacao_interrompida_e_gravada_depois(self):
        self.rodar()
        self.site.trocas[(ITEM + "1", None)] = (200, b'{"votos": [{"voto": "nao"}]}')
        with self.falhar_em("evidencias"):
            r = self.rodar("2026-12-28T19:05")
        self.assertEqual(r["recuperacao"]["gravacao_pendente"], ["contrato-1"])
        r = self.rodar("2026-12-28T20:05")
        self.assertEqual((r["atualizados"], len(r["novidades"]), r["recuperacao"]["situacao"]), (1, 1, "concluida"))


class TestLimitesDaRetomada(Base):
    def parar(self):
        self.site.trocas[(LISTA, 2)] = (None, b"")
        r = self.rodar()
        self.site.trocas.clear()
        return r

    def test_ronda_dia_ou_leitura_diferente_comeca_de_novo(self):
        for k in ({"agora": "2026-12-28T19:05"}, {"agora": "2026-12-29T09:05", "hoje": HOJE + timedelta(days=1)}, {"leitura": "outra"}):
            with self.subTest(k):
                self.sb = Banco()
                r1, r2 = self.parar(), self.rodar(**k)
                self.assertIn("lista?1", self.site.pedidos)
                self.assertEqual((r2["recuperacao"]["tentativa"], r2["recuperacao"]["anterior_sem_conclusao"]["id"]), (1, r1["recuperacao"]["id"]))

    def test_sem_pasta_o_controle_funciona_e_a_fonte_e_lida_de_novo(self):
        with mock.patch.dict(os.environ, {rec.VAR_ORIGINAIS: ""}):
            self.parar()
            r = self.rodar("2026-12-28T10:05")
        self.assertEqual((r["recuperacao"]["situacao"], r["recuperacao"]["tentativa"], r["recuperacao"]["originais_reaproveitados"]), ("concluida", 2, 0))

    def test_execucao_de_antes_do_controle_e_ignorada(self):
        self.sb = Banco(execucoes=[{"id": "v", "id_execucao": "REGRA-contratos-v1-x", "empresa_id": "emp", "carteira_id": "cart", "inicio": "2026-12-28", "totais": None}])
        self.assertEqual(self.rodar()["recuperacao"]["tentativa"], 1)

    def test_limpeza_so_apaga_pasta_antiga_deste_modulo(self):
        velha, alheia = (os.path.join(self.pasta, n) for n in ("cap-20261201T090000000000", "documentos"))
        for p in (velha, alheia):
            os.makedirs(p)
            os.utime(p, (0, 0))
        rec.limpar_antigos()
        self.assertEqual((os.path.exists(velha), os.path.exists(alheia)), (False, True))
        with self.assertRaises(ValueError):
            rec.pasta_dos_originais("../fora")

    def test_simulacao_mostra_a_etapa_e_nao_grava(self):
        r = Regra(id="regra", versao=1, nome="R", tipo_evento="contrato_teste", config=CONFIG, empresa=EMP, carteira=CART, fonte=FONTE)
        s = eg.simular(Grupo(captura="cap", regras=[r]), HOJE, self.site)[0]
        self.assertEqual([e["situacao"] for e in s["recuperacao"]["etapas"]], ["concluida"] * 4 + ["nao_iniciada"])
        self.site.trocas[(LISTA, 1)] = (403, b"")
        s = eg.simular(Grupo(captura="cap", regras=[r]), HOJE, self.site)[0]
        self.assertEqual((s["status"], s["recuperacao"]["etapa_pendente"]), ("falha", "original_obtido"))


class TestAgenda(unittest.TestCase):
    EX = {"dias_semana": ["seg"], "horarios": ["09:00", "19:00"]}

    def decidir(self, agora, *feitas, **ex):
        linhas = [{"inicio": em("2026-12-28T" + h).isoformat(), "status_final": s, "totais": {"recuperacao": {"situacao": r, "etapa_pendente": e}}}
                  for h, s, r, e in feitas]
        d = agenda.decidir({**self.EX, **ex}, em("2026-12-28T" + agora), linhas)
        return d.rodar, d.motivo

    def test_parcial_retomavel_reabre_na_mesma_ronda_ate_o_limite(self):
        p = ("parcial", "retomar", "original_obtido")
        self.assertEqual(self.decidir("10:00", ("09:01", *p)), (True, "retomada_de_etapa"))
        self.assertEqual(self.decidir("12:00", ("09:01", *p), ("10:00", *p), ("11:00", *p)), (False, "tentativas_esgotadas_nesta_ronda"))
        self.assertEqual(self.decidir("10:00", ("09:01", "concluída", "concluida", None)), (False, "ronda_ja_feita"))

    def test_o_que_espera_pessoa_so_volta_na_ronda_seguinte(self):
        f = ("09:01", "falha", "precisa_de_pessoa", "original_obtido")
        self.assertEqual(self.decidir("10:00", f), (False, "aguarda_pessoa"))
        self.assertEqual(self.decidir("19:00", f), (True, "ronda_aberta"))

    def test_intervalo_minimo_vale_para_a_fonte_e_nao_para_a_gravacao(self):
        for etapa, esperado in (("original_obtido", (False, "intervalo_minimo")), ("evidencia_preservada", (True, "retomada_de_etapa"))):
            self.assertEqual(self.decidir("10:00", ("09:01", "parcial", "retomar", etapa), intervalo_minimo_horas=6), esperado)


class TestConfiguracao(unittest.TestCase):
    def test_secao_opcional_e_conferida(self):
        self.assertEqual(erros_config(CONFIG), [])
        for ruim in (None, [], {"x": 1}, {"conferir": {}}, {"conferir": [{"campo": "inexistente", "preenchido": True}]}, {"minimo_registros": 0},
                     {"minimo_registros": True}):
            self.assertTrue(erros_config({**CONFIG, "recuperacao": ruim}), ruim)
        self.assertEqual(erros_config({**CONFIG, "recuperacao": {"conferir": [{"campo": "orgao", "igual": ["PBH"]}], "minimo_registros": 2}}), [])


if __name__ == "__main__":
    unittest.main()
