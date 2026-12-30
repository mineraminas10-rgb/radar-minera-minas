"""Suspensão judicial de lavra pela causa, contexto e consequência (CRIT-V3.0). Os nove cenários de homologação de 29/12/2026."""
import copy
import json
import os
import unittest
from datetime import date
from unittest import mock

import contexto as ctx
import criticidade as c
import criticidade_db
import regua

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "cartas", "reguas")


def ler(nome):
    with open(os.path.join(RAIZ, nome), encoding="utf-8") as f:
        return json.load(f)


V2, V3 = ler("crit-v2-0.json"), ler("crit-v3-0.json")
HOJE = date(2026, 12, 29)
TIPO = "CONC LAV/SUSPENSÃO JUDICIAL DA PORTARIA DE LAVRA PUBL"
PADRAO = "Suspende os efeitos da Portaria de Lavra, com paralisação das atividades, por decisão judicial. "
NO_MAPA = {"situacao": "sobreposicao", "falhas": {}, "area": None, "camadas_lidas": [], "limitacoes": [],
           "achados": [{"camada": "uc", "nome": "Parque", "tipo": "ambiental", "relacao": "sobreposicao", "sobreposicao_ha": 3}]}


def ato(texto="", doc=None, par=V3, titular="Mineradora Pequena Ltda", **campos):
    docs = [{"texto": PADRAO + texto, "origem": "texto do ato (SCM/ANM)"}, {"texto": TIPO, "origem": "tipo do ato (SCM/ANM)"}]
    if doc:
        docs.append({"texto": doc, "origem": "Sentença, Justiça Federal (evento x)", "url": "https://exemplo.gov.br/doc"})
    return c.classificar_m9a({"tipo_scm": TIPO, "data_ato": "2026-12-23", "titular": titular, "substancia": "MINÉRIO DE FERRO", "area_ha": 100,
                              "n_municipios": 1, "tem_evidencia": True, "documentos": docs, **campos}, par, HOJE)


GRANDE = {"titular": "VALE S.A.", "area_ha": 5000, "n_municipios": 3}


class TestCenariosDeHomologacao(unittest.TestCase):
    def confere(self, r, resultado, pontos, fila):
        self.assertEqual((r.contexto["resultado"], r.pontuacao, r.contexto["entra_na_fila"]), (resultado, pontos, fila), r.motivos)

    def test_1_grande_com_suspensao_administrativa(self):
        r = ato("Motivo: vício formal na documentação.", **GRANDE)
        self.confere(r, ctx.SEM_CONSEQUENCIA, 0.0, False)
        self.assertEqual((r.nivel, r.selecionavel, r.bonus_empresa, r.contexto["causa"]), ("ROTINA", False, 0.0, ["irregularidade_administrativa"]))

    def test_2_pequena_com_impacto_ambiental(self):
        leve, medio, grave = (ato(doc=t) for t in ("Laudo confirma carreamento de sedimentos no córrego", "Laudo confirma contaminação do solo",
                                                   "Laudo confirma contaminação do rio e mortandade de peixes"))
        self.confere(leve, ctx.COMPROVADO, 50.0, True)
        self.confere(medio, ctx.COMPROVADO, 65.0, True)
        self.confere(grave, ctx.COMPROVADO, 80.0, True)
        self.assertTrue(grave.selecionavel)

    def test_3_pequena_com_consequencia_social(self):
        self.confere(ato(doc="Foram evacuadas 20 pessoas da comunidade"), ctx.COMPROVADO, 65.0, True)
        r = ato(doc="Foram evacuadas 1.200 pessoas da comunidade")
        self.confere(r, ctx.COMPROVADO, 80.0, True)
        self.assertEqual(r.contexto["impactos_comprovados"][0]["medida"], "1200 pessoas")

    def test_4_consequencia_economica_conforme_a_gravidade(self):
        notas = [ato(doc=f"A empresa informou a demissão de {n} trabalhadores").pontuacao for n in ("12", "80", "1.500")]
        self.assertEqual(notas, [50.0, 65.0, 80.0])

    def test_5_parcial_sem_impacto(self):
        r = ato("Suspensão parcial, limitada a parte da área.")
        self.confere(r, ctx.INDETERMINADO, 0.0, False)
        self.assertIn("parcial", r.contexto["abrangencia"])

    def test_6_causa_desconhecida_com_indicio(self):
        r = ato(cruzamento=NO_MAPA)
        self.confere(r, ctx.A_APURAR, 0.0, True)
        self.assertEqual((r.contexto["causa"], r.prioridade, r.selecionavel, r.pendencia),
                         (["desconhecida"], None, False, "comprovar_causa_e_consequencia"))
        self.confere(ato(doc="Instaura o decaimento da portaria, Lei do SNUC"), ctx.A_APURAR, 0.0, True)

    def test_7_potencial_nao_vira_comprovado(self):
        for t in ("Há risco de contaminação do rio", "O MPF alega dano ambiental na área", "A paralisação poderá causar demissão de 900 trabalhadores"):
            r = ato(doc=t, **GRANDE)
            self.confere(r, ctx.A_APURAR, 0.0, True)
            self.assertEqual((r.contexto["impactos_comprovados"], r.bonus_empresa), ([], 0.0))

    def test_8_sem_consequencia_comprovada(self):
        for campos in ({}, GRANDE):
            r = ato(**campos)
            self.confere(r, ctx.INDETERMINADO, 0.0, False)
            self.assertEqual(c.grupo_selecao(r, V3, "em_apuracao")[0], c.FORA_DA_SELECAO)
        self.confere(ato(doc="Laudo: sem contaminação do solo e não houve demissão de trabalhadores"), ctx.INDETERMINADO, 0.0, False)

    def test_9_evento_historico_fica_intacto(self):
        class Banco:
            def table(self, _): return self
            def __getattr__(self, nome):
                if nome in ("update", "insert", "delete"):
                    raise AssertionError("gravou em evento histórico")
                return lambda *a, **k: self
            def execute(self): return type("R", (), {"data": [{"id": 1, "versao_score": self.versao, "componentes": {}, "estagio": "final"}]})()
        for versao in ("CRIT-V1.3", "CRIT-V1.4", "CRIT-V2.0"):
            b = Banco()
            b.versao = versao
            self.assertEqual(criticidade_db.gravar_criticidade(b, "ev", ato(doc="Laudo confirma contaminação do solo")), "preservado")


class TestRegra(unittest.TestCase):
    def test_ordem_de_parar_nao_prova_parada(self):
        r = ato(**GRANDE)
        self.assertEqual(r.contexto["operacao"], {"paralisacao_determinada_no_ato": True, "atividades_afetadas": []})
        r = ato(doc="A fiscalização encontrou a mina paralisada")
        self.assertEqual((len(r.contexto["operacao"]["atividades_afetadas"]), r.pontuacao), (1, 0.0))

    def test_porte_e_abrangencia_so_ajustam_impacto_comprovado(self):
        self.assertEqual(ato(doc="Laudo confirma contaminação do solo", **GRANDE).pontuacao, 85.0)
        self.assertEqual(ato("Suspensão parcial.", doc="Laudo confirma contaminação do solo").pontuacao, 60.0)
        # pequena com impacto grave passa grande com impacto moderado
        self.assertGreater(ato(doc="Laudo confirma contaminação do rio").pontuacao, ato(doc="Laudo confirma assoreamento do córrego", **GRANDE).pontuacao)

    def test_prova_guarda_trecho_e_fonte(self):
        i = ato(doc="Laudo confirma contaminação do solo").contexto["impactos_comprovados"][0]
        self.assertEqual((i["url"], i["ligacao"], i["origem"]), ("https://exemplo.gov.br/doc", "outro_documento_do_processo", "Sentença, Justiça Federal (evento x)"))
        self.assertIn("contaminacao solo", i["trecho"])

    def test_carteira_decide_se_outro_documento_pontua(self):
        par = copy.deepcopy(V3)
        par["m9a"]["contexto"]["pontua_com_outros_documentos"] = False
        self.assertEqual((ato(doc="Laudo confirma contaminação do solo", par=par).contexto["resultado"]), ctx.A_APURAR)

    def test_antes_era_lida_como_autorizacao(self):
        r = ato(par=V2, **GRANDE)
        self.assertEqual((r.objeto, r.nivel, r.pontuacao), ("autorizacao_extracao", "ALTA", 85.0))

    def test_ato_antigo_perde_nivel(self):
        self.assertEqual(ato(doc="Laudo confirma contaminação do rio", data_ato="2024-06-01").pontuacao, 50.0)

    def test_os_demais_atos_nao_mudam(self):
        tipos = ["AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "CONC LAV/PORTARIA CONCESSÃO DE LAVRA PUBL", "CONC LAV/DECAIMENTO CONCESSÃO INSTAURADO PUBL",
                 "AUT PESQ/SUSPENSÃO JUDICIAL DO ALVARÁ DE PESQUISA PUBL", "DIREITOS/CESSÃO TOTAL EFETIVADA PUBL", "MULTA/TAH PAGA"]
        for t in tipos:
            for campos in ({}, GRANDE):
                a, b = (ato(par=p, tipo_scm=t, **campos) for p in (V2, V3))
                self.assertEqual((a.nivel, a.pontuacao, a.motivos, b.contexto), (b.nivel, b.pontuacao, b.motivos, None))

    def test_configuracao_errada_e_recusada(self):
        self.assertEqual(regua.erros(V3), [])
        for caminho, valor in ((("objetos",), ["inexistente"]), (("porte", "teto"), 90), (("impactos", "graus", "grave", "pontos"), 100),
                               (("causas", "ambiental", "pede_apuracao"), "sim"), (("objetos",), ["alvara_outorga"]), (("abrangencia",), {})):
            par = copy.deepcopy(V3)
            alvo = par["m9a"]["contexto"]
            for k in caminho[:-1]:
                alvo = alvo[k]
            alvo[caminho[-1]] = valor
            self.assertTrue(regua.erros(par), caminho)

    def test_causa_de_outro_documento_fica_a_confirmar(self):
        """O decaimento pela Lei do SNUC está no mesmo processo, mas o ato judicial não diz que essa é a causa dele."""
        r = ato(doc="Instaura processo administrativo para o DECAIMENTO da Portaria de Lavra - LEI do SNUC").contexto
        self.assertEqual((r["resultado"], r["causa"], r["causa_a_confirmar"]), (ctx.A_APURAR, ["desconhecida"], ["ambiental"]))


class TestNotaDaRegua(unittest.TestCase):
    def test_zero_por_nao_saber_e_preliminar(self):
        self.assertEqual(ato().contexto["resultado"], "indeterminado")
        self.assertEqual(criticidade_db.estagio_da_classificacao(ato()), "preliminar")
        self.assertEqual(criticidade_db.estagio_da_classificacao(ato("Constatada contaminação do solo.")), "final")

    def test_nota_diz_a_regra_que_a_deu(self):
        self.assertNotIn("regra_evento_id", criticidade_db.linha_score("ev", ato()))       # rodada diária pela carta: como sempre
        with mock.patch.dict(os.environ, {"RADAR_REGRA_ID": "r", "RADAR_REGRA_VERSAO": "5"}):
            linha = criticidade_db.linha_score("ev", ato())
        self.assertEqual((linha["regra_evento_id"], linha["regra_evento_versao"]), ("r", 5))


if __name__ == "__main__":
    unittest.main()
