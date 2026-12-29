"""Régua da carteira (CRIT-V2.0): impacto comprovado, impacto potencial e relevância estratégica, cada um por si."""
import copy
import json
import os
import unittest
from datetime import date
from unittest import mock

import cruzamento_geografico as geo
import criticidade as c
import documentos_processo
import gerar_sementes_regras
import regras_config
import regua
import relevancia as rel
from exemplos_mapa import Mapa

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
with open(os.path.join(RAIZ, "cartas", "reguas", "crit-v2-0.json"), encoding="utf-8") as f:
    PAR = json.load(f)
HOJE = date(2026, 12, 28)
CONFIG_MAPA = PAR["m9a"]["relevancia"]["situacoes"]["impacto_potencial"]["cruzamento"]
NO_PARQUE, FORA = "830.685/1979", "008.337/1960"


def ato(par=PAR, texto="", processo=None, mapa=None, **campos):
    """Alvará concedido à Vale, areia, 100 ha, um município: sozinho não tem nenhuma das três situações."""
    cruz = geo.Cruzador(CONFIG_MAPA, mapa or Mapa()).cruzar([processo]) if processo else None
    return c.classificar_m9a({"tipo_scm": "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "data_ato": "2026-12-01", "titular": "VALE S.A.",
                              "substancia": "AREIA", "area_ha": 100, "n_municipios": 1, "tem_evidencia": True,
                              "documentos": [{"texto": texto, "origem": "teste"}], "cruzamento": cruz, **campos}, par, HOJE)


def resumo(r):
    return r.relevancia["principal"], r.nivel, r.pontuacao, r.relevancia["entra_na_fila"]


class TestSituacoes(unittest.TestCase):
    def test_empresa_grande_sozinha_nao_basta(self):
        r = ato(processo=FORA)
        self.assertEqual((r.relevancia["situacoes"], r.relevancia["entra_na_fila"], r.nivel), ({}, False, "BAIXA"))
        self.assertEqual(r.relevancia["cruzamento"]["situacao"], geo.SEM_ACHADO)

    def test_cada_situacao_vale_sozinha_com_pontos_proprios(self):
        self.assertEqual(resumo(ato(texto="Constatada a supressão de vegetação nativa")), (rel.COMPROVADO, "ALTA", 85.0, True))
        self.assertEqual(resumo(ato(processo=NO_PARQUE)), (rel.POTENCIAL, "MEDIA", 75.0, True))     # nada escrito no ato
        self.assertEqual(resumo(ato(substancia="MINÉRIO DE FERRO")), (rel.ESTRATEGICA, "MEDIA", 70.0, True))

    def test_mais_de_uma_registra_todas_e_nao_soma(self):
        r = ato(texto="desapropriação de moradores", processo=NO_PARQUE, substancia="OURO")
        self.assertEqual(set(r.relevancia["situacoes"]), set(rel.SITUACOES))
        self.assertEqual(resumo(r), (rel.COMPROVADO, "ALTA", 85.0, True))

    def test_potencial_nunca_vira_comprovado(self):
        r = ato(processo=NO_PARQUE)
        self.assertNotIn(rel.COMPROVADO, r.relevancia["situacoes"])
        self.assertTrue(any(m.startswith("impacto_potencial:sobreposicao:") for m in r.motivos), r.motivos)

    def test_quatro_resultados(self):
        fora_do_ar = Mapa(cavidades=ConnectionError("fora do ar"))
        self.assertEqual([ato(texto="contaminação do solo", processo=FORA).relevancia["resultado"], ato(processo=NO_PARQUE).relevancia["resultado"],
                          ato(processo=FORA).relevancia["resultado"], ato(processo=FORA, mapa=fora_do_ar).relevancia["resultado"], ato().relevancia["resultado"]],
                         ["impacto_comprovado", "impacto_potencial", "sem_sobreposicao", "indeterminado", "indeterminado"])

    def test_impacto_economico_e_documento_de_outra_origem(self):
        r = ato(documentos=[{"texto": "Determina a suspensão das atividades da mina", "origem": "parecer Feam (evento x)", "url": "https://exemplo.test/p"}])
        achado = r.relevancia["situacoes"][rel.COMPROVADO][0]
        self.assertEqual((achado["tipo"], achado["origem"], achado["url"]), ("economico", "parecer Feam (evento x)", "https://exemplo.test/p"))

    def test_negacao_e_simples_mencao_nao_comprovam(self):
        for texto in ("Pesquisa sem supressão de vegetação", "não houve contaminação do solo", "Pesquisa na comunidade de São João",
                      "Imóvel vizinho à unidade de conservação"):
            self.assertNotIn(rel.COMPROVADO, ato(texto=texto).relevancia["situacoes"], texto)

    def test_hipotese_previsao_alegacao_e_licenca_ficam_como_indicio(self):
        for texto in ("há risco de contaminação do solo", "a contaminação poderá ocorrer", "moradores alegam contaminação da água",
                      "autoriza a supressão de vegetação nativa", "plano para evitar vazamento", "condicionante: reassentamento das famílias"):
            r = ato(texto=texto).relevancia
            self.assertNotIn(rel.COMPROVADO, r["situacoes"], texto)
            self.assertTrue(r["indicios_a_verificar"], texto)
        r = ato(texto="risco de contaminação na área. Laudo da perícia de 2026 registra que houve contaminação do solo").relevancia
        self.assertEqual((r["principal"], r["indicios_a_verificar"]), (rel.COMPROVADO, []))

    def test_so_vale_para_ato_concedido_a_empresa_grande(self):
        self.assertIsNone(ato(titular="Areal do Zé Ltda", texto="contaminação").relevancia)
        self.assertIsNone(ato(tipo_scm="REQ PESQ/REQUERIMENTO PESQUISA PROTOCOLIZADO", texto="contaminação").relevancia)

    def test_ato_antigo_perde_o_nivel(self):
        self.assertLess(ato(texto="contaminação", data_ato="2013-01-01").pontuacao, 60)

    def test_pontos_niveis_e_fila_vem_da_regua(self):
        par = copy.deepcopy(PAR)
        s = par["m9a"]["relevancia"]["situacoes"]
        s["impacto_potencial"].update(nivel="ALTA", pontos=70)
        s["relevancia_estrategica"]["entra_na_fila"] = False
        self.assertEqual(resumo(ato(par, processo=NO_PARQUE)), (rel.POTENCIAL, "ALTA", 90.0, True))
        self.assertFalse(ato(par, substancia="OURO").relevancia["entra_na_fila"])
        del s["impacto_potencial"]
        self.assertIsNone(ato(par).relevancia["cruzamento"])

    def test_fora_das_tres_situacoes_igual_a_versao_vigente(self):
        vigente = c.carregar_parametros()
        for tipo in ("CONC LAV/PORTARIA CONCESSÃO DE LAVRA PUBL", "AUT PESQ/CESSÃO TOTAL APROVADA", "CONC LAV/DECAIMENTO CONCESSÃO LAVRA INSTAURADO PUBL"):
            for titular in ("VALE S.A.", "Outra Ltda"):
                a, b = (ato(p, tipo_scm=tipo, titular=titular, substancia="OURO", area_ha=900) for p in (PAR, vigente))
                self.assertEqual((a.nivel, a.pontuacao), (b.nivel, b.pontuacao), (tipo, titular))


class TestMapa(unittest.TestCase):
    def cruzar(self, processo, config=CONFIG_MAPA, **trocas):
        return geo.Cruzador(config, Mapa(**trocas)).cruzar([processo])

    def test_caso_real_sobrepoe_o_parque(self):
        r = self.cruzar(NO_PARQUE)
        self.assertEqual((r["situacao"], len(r["achados"]), len(r["camadas_lidas"])), (geo.COM_ACHADO, 1, 8))
        a = r["achados"][0]
        self.assertEqual((a["nome"], a["relacao"], a["tipo"]), ("PARQUE NACIONAL DA SERRA DO GANDARELA", "sobreposicao", "ambiental"))
        self.assertGreater(a["sobreposicao_ha"], 1)

    def test_registra_procedencia_versao_e_limites(self):
        a, b = self.cruzar(NO_PARQUE), self.cruzar(NO_PARQUE)
        for c1, c2 in zip(a["camadas_lidas"], b["camadas_lidas"]):
            self.assertTrue(all(c1[k] for k in ("fonte", "url", "camada", "consultado_em", "versao_sha256", "precisao")), c1)
            self.assertEqual(c1["versao_sha256"], c2["versao_sha256"])
        self.assertTrue(a["area"]["area_ha"] > 1 and a["area"]["fonte"] and a["limitacoes"])

    def test_camada_de_pontos(self):
        ponto = {"type": "FeatureCollection", "totalFeatures": 1, "features": [
            {"type": "Feature", "properties": {"nome": "Capela"}, "geometry": {"type": "Point", "coordinates": [-43.671, -20.087]}}]}
        achados = [a for a in self.cruzar(NO_PARQUE, tombamento=ponto)["achados"] if a["camada"] == "patrimonio-tombado"]
        self.assertEqual([(a["relacao"], a["sobreposicao_ha"]) for a in achados], [("dentro_da_area", None)])

    def test_distancia_e_da_regua(self):
        config = copy.deepcopy(CONFIG_MAPA)
        for camada in config["camadas"]:
            camada["distancia_km"] = 60
        r = self.cruzar(FORA, config)
        self.assertEqual([a["relacao"] for a in r["achados"]], ["proximidade"])
        self.assertGreater(r["achados"][0]["distancia_km"], 3)

    def test_proximidade_sobreposicao_e_contexto_saem_separados(self):
        self.assertEqual(ato(processo=NO_PARQUE, mapa=Mapa()).como_componentes()["relevancia"]["localizacao"], "sobreposicao")
        longe = copy.deepcopy(CONFIG_MAPA)
        for camada in longe["camadas"]:
            camada["distancia_km"] = 60
        self.assertEqual(ato(cruzamento=self.cruzar(FORA, longe)).como_componentes()["relevancia"]["localizacao"], "proximidade")
        self.assertIsNone(ato(processo=FORA, mapa=Mapa()).como_componentes()["relevancia"]["localizacao"])

    def test_terra_indigena_leva_a_situacao_juridica_e_a_distancia_e_editorial(self):
        camada = next(c for c in CONFIG_MAPA["camadas"] if "fase_ti" in (c.get("campos_contexto") or {}))
        self.assertIn("não definição legal", camada["precisao"])
        feicao = {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-43.671, -20.087]},
                  "properties": {camada["campo_nome"]: "TI Y", "fase_ti": "Regularizada", "modalidade": None}}
        area = geo._geometria({**feicao, "geometry": {"type": "Polygon", "coordinates": [[[-43.7, -20.1], [-43.6, -20.1], [-43.6, -20.0], [-43.7, -20.1]]]}})
        achado = geo.medir(area, camada, [feicao])[0]
        self.assertEqual(achado["contexto"], {"situação jurídica": "Regularizada"})
        ruim = copy.deepcopy(CONFIG_MAPA)
        ruim["camadas"][0]["campos_contexto"] = ["fase_ti"]
        self.assertTrue(any("campos_contexto" in e for e in geo.erros(ruim)))

    def test_falha_nunca_vira_sem_impacto(self):
        vazia = {"type": "FeatureCollection", "features": [], "totalFeatures": 0}
        cortada = {**json.loads(Mapa()("u", {"typeNames": "x"})), "totalFeatures": 95}
        for resposta in (vazia, cortada, {"erro": 1}, ConnectionError("fora do ar")):
            r = self.cruzar(FORA, federais=resposta)
            self.assertEqual((r["situacao"], list(r["falhas"])), (geo.NAO_REALIZADO, ["uc-protecao-integral-federal"]), resposta)
        self.assertEqual(self.cruzar("111.111/2020")["situacao"], geo.NAO_REALIZADO)      # processo sem área no mapa
        r = ato(processo=FORA, mapa=Mapa(federais=vazia))
        self.assertIn("cruzamento_geografico_indeterminado", r.motivos)

    def test_camadas_baixadas_uma_vez_por_rodada(self):
        mapa = Mapa()
        cruz = geo.Cruzador(CONFIG_MAPA, mapa)
        cruz.cruzar([NO_PARQUE]), cruz.cruzar([FORA])
        self.assertEqual(len(mapa.pedidos), 2 + 8)


class TestDocumentosDoProcesso(unittest.TestCase):
    def test_so_o_mesmo_processo_da_mesma_empresa_e_so_afirmacao_que_comprova(self):
        eventos = [{"id": 1, "id_evento": "a", "processo": "830.1/2020; 830.2/2020", "modulo": "M7", "empresa_id": "E"},
                   {"id": 2, "id_evento": "b", "processo": "1830.1/2020", "modulo": "M7", "empresa_id": "E"},
                   {"id": 3, "id_evento": "c", "processo": "830.1/2020", "modulo": "M7", "empresa_id": "OUTRA"}]
        base = {"empresa_id": "E", "superseded": False, "tipo_afirmacao": "fato", "documentos": {"url": "u", "orgao": "Copam", "tipo": "pauta"}}
        evid = [{**base, "event_id": 1, "trecho_literal": "vale"}, {**base, "event_id": 1, "trecho_literal": "alegado", "tipo_afirmacao": "alegacao_empresa"},
                {**base, "event_id": 1, "trecho_literal": "antigo", "superseded": True}, {**base, "event_id": 2, "trecho_literal": "outro processo"},
                {**base, "event_id": 3, "trecho_literal": "outra empresa", "empresa_id": "OUTRA"}]

        class Q:
            def __init__(self, linhas): self.l = linhas
            def select(self, *_): return self
            def limit(self, *_): return self
            def eq(self, k, v): return Q([x for x in self.l if x[k] == v])
            def ilike(self, k, v): return Q([x for x in self.l if v.strip("%") in x[k]])
            def execute(self): return type("R", (), {"data": self.l})()
        sb = type("SB", (), {"table": lambda self, n: Q(eventos if n == "events" else evid)})()
        self.assertEqual(documentos_processo.trechos(sb, "E", "830.1/2020", ["fato"]), [{"texto": "vale", "origem": "pauta Copam (evento a)", "url": "u"}])


class TestReguaNaRegra(unittest.TestCase):
    def test_rodada_diaria_segue_no_arquivo_vigente(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("RADAR_REGRA_ID", None)
            par = regua.carregar("direitos-minerarios", "M9A")
        self.assertEqual(par["versao_regra"], "CRIT-V1.4")
        self.assertNotIn("relevancia", par["m9a"])

    def test_regra_sem_regua_nao_roda(self):
        with mock.patch.dict(os.environ, RADAR_REGRA_ID="r", RADAR_REGRA_VERSAO="1"), self.assertRaises(regua.ErroRegua):
            regua.carregar("direitos-minerarios", "M9A")        # a carta-base só aponta o arquivo

    def test_regua_do_arquivo_e_valida_e_cada_falta_e_apontada(self):
        self.assertEqual(regua.erros(PAR), [])

        def com(caminho, valor):
            par = copy.deepcopy(PAR)
            alvo = par
            for k in caminho[:-1]:
                alvo = alvo[k]
            if valor is None:
                del alvo[caminho[-1]]
            else:
                alvo[caminho[-1]] = valor
            return regua.erros(par)
        s = ("m9a", "relevancia", "situacoes")
        for caminho, valor in (
                (("m9a", "relevancia"), None), (("m9a", "recorte_territorial"), None), (("m9a", "recorte_territorial", "ufs"), []), (("m8",), None),
                (("versao_regra",), "CRIT-V1.4"), ((*s, "impacto_potencial", "pontos"), 81), ((*s, "impacto_comprovado", "nivel"), "ALTISSIMA"),
                ((*s, "impacto_comprovado", "termos"), {"ambiental": []}), ((*s, "relevancia_estrategica", "criterios"), ["porte"]),
                ((*s, "impacto_potencial", "cruzamento", "camadas"), []), ((*s, "impacto_potencial", "cruzamento", "camadas", 0, "distancia_km"), -1)):
            self.assertTrue(com(caminho, valor), caminho)

    def test_sementes_sao_rascunho_v2_com_a_regua_inteira(self):
        with open(os.path.join(RAIZ, "cartas", "regras", "minera-minas-20261228-regua.json"), encoding="utf-8") as f:
            regras = json.load(f)["regras"]
        for r in regras:
            cfg = gerar_sementes_regras.configuracao(r)
            self.assertEqual(regras_config.erros_config(cfg), [])
            self.assertEqual(cfg["temas"], r["temas"])
            crit = cfg["modulos"][r["adaptador"]]["criticidade"]
            self.assertEqual((r["versao"], crit["parametros"]), (2, PAR))
            crit["versao_regra"] = "CRIT-V9"
            self.assertTrue(regras_config.erros_config(cfg))
        pasta = os.path.join(RAIZ, "supabase", "migrations_pendentes")
        for nome, texto in gerar_sementes_regras.arquivos(os.path.join(RAIZ, "cartas", "regras", "minera-minas-20261228-regua.json")).items():
            with open(os.path.join(pasta, nome), encoding="utf-8") as f:
                self.assertEqual(f.read(), texto, nome)


if __name__ == "__main__":
    unittest.main()
