"""CRIT-V3.1: todos os atos da ANM pela causa e consequência (RAD-070, 071 e 075, com 072 a 074 na mesma régua)."""
import copy
import unittest

import contexto as ctx
import criticidade as c
import regua
from test_contexto import GRANDE, HOJE, NO_MAPA, ler

V30, V31 = ler("crit-v3-0.json"), ler("crit-v3-1.json")
PERTO = {**NO_MAPA, "situacao": "proximidade", "achados": [{**NO_MAPA["achados"][0], "relacao": "proximidade", "sobreposicao_ha": None}]}
GUIA = "AUT PESQ/GUIA UTILIZAÇÃO 3 ANOS AUTORIZADA PUBL"
CADUCIDADE = "CONC LAV/PORTARIA CADUCIDADE CONCESSÃO LAVRA ANM PUBL"
INTERDICAO = "CONC LAV/INTERDIÇÃO DA LAVRA APLICADA PUBL"


def ato(tipo, texto="", doc=None, par=V31, titular="Mineradora Pequena Ltda", **campos):
    docs = [{"texto": texto, "origem": "texto do ato (SCM/ANM)"}, {"texto": tipo, "origem": "tipo do ato (SCM/ANM)"}]
    if doc:
        docs.append({"texto": doc, "origem": "Sentença, Justiça Federal", "url": "https://exemplo.gov.br/doc"})
    return c.classificar_m9a({"tipo_scm": tipo, "data_ato": "2026-12-23", "titular": titular, "substancia": "MINÉRIO DE FERRO", "area_ha": 100,
                              "n_municipios": 1, "tem_evidencia": True, "documentos": docs, **campos}, par, HOJE)


def resumo(r):
    return r.objeto, r.contexto["resultado"], r.pontuacao, r.contexto["entra_na_fila"]


class TestPerdaDeTitulo(unittest.TestCase):          # RAD-070
    def test_caducidade_sem_consequencia_vale_zero(self):
        for campos in ({}, GRANDE):
            self.assertEqual(resumo(ato(CADUCIDADE, "Declara a caducidade da concessão de lavra", **campos)), ("perda_titulo", ctx.INDETERMINADO, 0.0, False))

    def test_interdicao_segue_o_impacto(self):
        self.assertEqual(resumo(ato(INTERDICAO, "Determina a interdição da lavra. Foram evacuadas 1.200 pessoas", substancia="AREIA")), ("perda_titulo", ctx.COMPROVADO, 80.0, True))
        self.assertEqual(resumo(ato(INTERDICAO, "Interdição total e imediata por apresentar lavra com risco iminente")), ("perda_titulo", ctx.A_APURAR, 0.0, True))
        self.assertEqual(resumo(ato(INTERDICAO, "Determina a interdição da lavra")), ("perda_titulo", ctx.INDETERMINADO, 0.0, False))

    def test_decaimento_por_unidade_de_conservacao_vai_para_apuracao(self):
        r = ato("CONC LAV/LEI SNUC-INST PROC ADM DECAIMENTO CONC LAVRA PUBL", "Instaura processo administrativo para o DECAIMENTO, LEI do SNUC", **GRANDE)
        self.assertEqual(resumo(r), ("perda_titulo", ctx.A_APURAR, 0.0, True))
        self.assertEqual(r.contexto["causa"], ["ambiental"])

    def test_arquivar_ou_anular_nao_e_perda(self):
        for t in ("REG EXT/ARQUIVAMENTO PROC ADM CASSAÇÃO REG EXTRAÇÃO PUBL", "DIR REQ LAV/TORNA S/EFEITO CADUCIDADE DIR REQ LAV PUBL",
                  "CONC LAV/LEI SNUC-ARQUIV PROC ADM DECAIMENTO CONC LAVRA PUBL", "PILHAS ARQUIVAMENTO AUTO DE INTERDIÇÃO PUBL",
                  "CONC LAV/REVOGAÇÃO DE SUSPENSÃO JUDICIAL DA PORTARIA PUB", "ONERAÇÃO DIREITOS - PENHORA - LIBERAÇÃO AVERBADA"):
            r = ato(t, **GRANDE)
            self.assertEqual((r.objeto, r.pontuacao, r.contexto["resultado"] == ctx.A_APURAR), ("ato_desfeito", 0.0, "SNUC" in t), t)


class TestAutorizacao(unittest.TestCase):            # RAD-071
    def test_guia_comum_vale_zero(self):
        for campos in ({}, GRANDE):
            self.assertEqual(resumo(ato(GUIA, "Autoriza a emissão de Guia de Utilização", **campos)), ("autorizacao_extracao", ctx.INDETERMINADO, 0.0, False))

    def test_impacto_no_ato_pontua_e_em_outro_documento_vai_para_apuracao(self):
        self.assertEqual(ato(GUIA, "Laudo confirma contaminação do solo").pontuacao, 70.0)      # 65 e mais 5 do mineral estratégico
        self.assertEqual(resumo(ato(GUIA, doc="Laudo confirma contaminação do solo")), ("autorizacao_extracao", ctx.A_APURAR, 0.0, True))

    def test_guia_suspensa_nao_e_autorizacao(self):
        self.assertEqual(ato("AUT PESQ/GUIA UTILIZAÇÃO SUSPENSA PUBL", par=V30).objeto, "autorizacao_extracao")
        for t in ("AUT PESQ/GUIA UTILIZAÇÃO SUSPENSA PUBL", "CONC LAV/GUIA UTILIZAÇÃO CANCELADA PUBL"):
            self.assertEqual(ato(t).objeto, "guia_suspensa")

    def test_alvara_suspenso_segue_a_logica_da_suspensao(self):
        r = ato("AUT PESQ/SUSPENSÃO JUDICIAL DO ALVARÁ DE PESQUISA PUBL",
                "Suspende os efeitos do Alvará de Pesquisa, com paralisação das atividades, por decisão judicial", **GRANDE)
        self.assertEqual(resumo(r), ("suspensao_judicial", ctx.INDETERMINADO, 0.0, False))


class TestMapa(unittest.TestCase):
    def test_sobreposicao_e_indicio_e_proximidade_e_so_informacao(self):
        r = ato(CADUCIDADE, cruzamento=NO_MAPA)
        self.assertEqual(resumo(r), ("perda_titulo", ctx.A_APURAR, 0.0, True))
        r = ato(CADUCIDADE, cruzamento=PERTO)
        self.assertEqual(resumo(r), ("perda_titulo", ctx.INDETERMINADO, 0.0, False))
        self.assertEqual(r.contexto["cruzamento"], PERTO)       # guardada, sem virar indício

    def test_quem_consulta_o_mapa(self):
        cfg = V31["m9a"]["contexto"]
        casos = {("alvara_outorga", "efetiva", True): 2, ("alvara_outorga", "efetiva", False): 0, ("perda_titulo", "efetiva", False): 2,
                 ("autorizacao_extracao", "pedido", True): 0, ("cessao", "efetiva", True): 0, ("suspensao_judicial", "efetiva", False): 3}
        self.assertEqual({k: len(ctx.relacoes_do_mapa(cfg, *k)) for k in casos}, casos)
        self.assertEqual(ctx.relacoes_do_mapa(V30["m9a"]["contexto"], "suspensao_judicial", "negativa", False), ctx.RELACOES)


class TestTodosOsAtos(unittest.TestCase):            # RAD-075
    TIPOS = ["AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "AUT PESQ/PRORROGAÇÃO PRAZO REQ LAVRA AUTORIZADA PUBL", "DIR REQ LAV/RELATÓRIO PESQUISA APROVADO ART 30 I CM PUBL",
             "AUT PESQ/RENÚNCIA AUTORIZAÇÃO PESQUISA HOMOLOGADA PUBL", "ONERAÇÃO DIREITOS - PENHORA AUTORIZADA PUBL", "CONC LAV/TRANSF DIREITOS-CESSÃO TOTAL EFETIVADA PUBL",
             "CONC LAV/LAUDO PARA CONSTITUIÇÃO SERVIDÃO APROVADO PUBL", "DISPONIB/EDITAL DISPONIBILIDADE PARA PESQUISA PUBL", "CONC LAV/EXIGÊNCIA PUBL",
             "CONC LAV/PORTARIA CONCESSÃO DE LAVRA GER/ANM PUBL", "CONC LAV/DESPACHO DIVERSO PUBL", GUIA, CADUCIDADE, INTERDICAO]

    def test_nenhum_ato_pontua_sem_impacto(self):
        for t in self.TIPOS:
            r = ato(t, **GRANDE)
            self.assertEqual((r.pontuacao, r.contexto["entra_na_fila"], r.selecionavel), (0.0, False, False), t)

    def test_pedido_que_so_cita_licenca_ou_barragem_nao_vai_para_apuracao(self):
        tipo, texto = "REQ LAV/PEDIDO DE SERVIDÃO PROTOCOLIZADO", "Interdição da lavra por acidente"
        r = ato(tipo, texto)
        self.assertEqual((r.fase, r.pontuacao, r.contexto["resultado"]), ("pedido", 0.0, ctx.SEM_CONSEQUENCIA))
        par = copy.deepcopy(V31)
        par["m9a"]["contexto"]["fases_sem_apuracao"] = []
        self.assertEqual(ato(tipo, texto, par=par).contexto["resultado"], ctx.A_APURAR)      # quem decide é a carteira
        par["m9a"]["contexto"]["fases_sem_apuracao"] = ["inexistente"]
        self.assertTrue(regua.erros(par))

    def test_mineral_area_e_porte_ajustam_o_impacto(self):
        texto = "Laudo confirma contaminação do solo"
        self.assertEqual([ato(CADUCIDADE, texto, substancia="AREIA").pontuacao, ato(CADUCIDADE, texto).pontuacao, ato(CADUCIDADE, texto, **GRANDE).pontuacao],
                         [65.0, 70.0, 85.0])

    def test_as_reguas_anteriores_nao_mudam(self):
        for t in self.TIPOS:
            self.assertIsNone(ato(t, par=V30, **GRANDE).contexto)
        self.assertEqual(ato(CADUCIDADE, par=V30, **GRANDE).pontuacao, 100.0)

    def test_conferencia_da_configuracao(self):
        self.assertEqual(regua.erros(V31), [])
        for k, v in (("pontua_com_outros_documentos", ["inexistente"]), ("indicios_do_mapa", [{"objetos": ["perda_titulo"]}]), ("indicios_do_mapa", "sim")):
            par = copy.deepcopy(V31)
            par["m9a"]["contexto"][k] = v
            self.assertTrue(regua.erros(par), k)
        par = copy.deepcopy(V31)
        del par["m9a"]["contexto"]
        self.assertTrue(regua.erros(par))       # sem contexto, a lista de relevância não pode ficar vazia


if __name__ == "__main__":
    unittest.main()
