"""Triagem do M8 pelo produto (M8-PRODUTO): regra pura e comunicado processado de ponta a ponta em banco de memória."""
import copy
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import banco_falso
import campos_comunicado
import db_writer
import discovery
import extractor
import main as m
import triagem_produto as t

# Mesma forma do que está na carteira "2 · Emergências e geotecnia" (criterio_regra guarda texto).
PARAMETROS = {
    "versao": "M8-PRODUTO-V1.1",
    "produtos_sem_vinculo": ["óleo vegetal", "vinhaça", "leite cru", "maltose", "tinta", "tintas", "herbicida"],
    "produtos_genericos": ["amônia", "gasolina", "etanol", "óleo diesel", "diesel", "GLP"],
    "produtos_cadeia_mineral": ["cal virgem", "cal hidratada", "calcário", "calcário dolomítico", "minério de ferro",
                                "ferro-gusa", "ferro gusa"],
    "modalidades_minerarias": ["mineração", "atividade minerária", "lavra", "beneficiamento mineral"],
    "evidencias_operacao": ["destino à mina", "destinado à mina", "interior da mina", "abastecimento da mina",
                            "destino à siderúrgica"],
}
# As oito dimensões da carteira real: só dano/risco é calculado pelo M8, então nada fica selecionável automaticamente.
PESOS = [{"componente": "score_dano_risco", "peso": 25.0}, {"componente": "score_valor_financeiro", "peso": 15.0}]
RIO = "O produto atingiu o córrego e houve bloqueio da via."


def config(parametros=PARAMETROS, **extra):
    criterios = {"exigir_fato_novo": "True"}
    if parametros is not None:
        criterios[t.CHAVE] = parametros if isinstance(parametros, str) else json.dumps(parametros, ensure_ascii=False)
    return {"nome": "Emergências", "url_base": "https://meioambiente.mg.gov.br/x", "url_secundaria": None,
            "bandas": {"A": 80.0, "B": 60.0, "C": 35.0}, "criterios": criterios, "pesos": PESOS, **extra}


def comunicado(produto, descricao=RIO, modalidade="Transporte rodoviário", protocolo="300/2026"):
    return (f"Nº Protocolo: {protocolo}\nMODALIDADE DO ACIDENTE: {modalidade}\nLOCAL: BR-040, km 500\nMUNICÍPIO: Betim\n"
            f"DATA/HORA DA OCORRÊNCIA: 20/12/2026 - 10:00:00\nDATA/HORA DO COMUNICADO AO NEA: 20/12/2026 - 11:00:00\n"
            f"FONTE(S) DE INFORMAÇÕES: PMMG\nBREVE DESCRIÇÃO DA OCORRÊNCIA: {descricao}\nPRODUTO: {produto}\n"
            "NÚMERO ONU: 1202\nCLASSE DE RISCO: 3\n")


def decidir(produto, descricao=RIO, modalidade="Transporte rodoviário"):
    texto = comunicado(produto, descricao, modalidade)
    return t.decidir(t.carregar(config()), campos_comunicado.extrair_campos(texto), texto)


class TestRegra(unittest.TestCase):
    def test_sem_vinculo_nao_segue_mesmo_com_gravidade(self):
        for produto, motivo in (("Óleo diesel", "produto_generico_sem_evidencia"), ("Leite cru refrigerado", "produto_sem_vinculo"),
                                ("Óleo Vegetal", "produto_sem_vinculo"), ("Querosene de aviação", "sem_evidencia_de_vinculo"),
                                ("Carvão vegetal", "sem_evidencia_de_vinculo")):
            d = decidir(produto)
            self.assertEqual((d.encaminhar, d.motivo), (False, motivo), produto)

    def test_cadeia_mineral_ou_siderurgica_vai_para_revisao(self):
        for produto in ("Calcário calcítico 50 a 100 mm", "Cal virgem 10/40", "Óxido de Cálcio (Cal Virgem)", "cal virgem dolomítica",
                        "Minério de Ferro", "MINERIO DE FERRO", "Ferro-gusa", "Ferro gusa", "Ferro\u2011gusa", "Cal Hidratada"):
            d = decidir(produto, "Tombamento sem dano ambiental.")
            self.assertEqual((d.encaminhar, d.motivo), (True, "produto_da_cadeia_mineral"), produto)

    def test_produto_generico_com_operacao_comprovada_vai_para_revisao(self):
        self.assertEqual(decidir("Óleo diesel", "Carga com destino à mina de Brucutu.").motivo, "evidencia_de_operacao")
        self.assertEqual(decidir("Óleo diesel", modalidade="Mineração").motivo, "modalidade_mineraria")
        self.assertEqual(decidir("Carvão vegetal", "Carga com destino à\nsiderúrgica em Sete Lagoas.").motivo, "evidencia_de_operacao")

    def test_minas_gerais_nao_e_mina_e_negacao_nao_e_evidencia(self):
        self.assertFalse(decidir("Etanol", "Caminhão com destino à Minas Gerais.").encaminhar)
        self.assertFalse(decidir("Etanol", "A carga não tinha destino à mina.").encaminhar)
        self.assertFalse(decidir("Etanol", modalidade="Transporte, sem relação com mineração").encaminhar)

    def test_calcario_usado_na_neutralizacao_nao_e_a_carga(self):
        self.assertFalse(decidir("Ácido sulfúrico", "Foi aplicado calcário para neutralizar o ácido no solo.").encaminhar)

    def test_material_de_contencao_nao_e_a_carga(self):
        contencao = {**PARAMETROS, "termos_carga": ["carga de", "carregada de", "transportando"],
                     "termos_contencao_antes": ["neutralizado com", "contido com", "aplicado", "barreira de"],
                     "termos_contencao_depois": ["para neutralizar", "para conter", "como neutralizante"]}

        def com(produto, descricao):
            texto = comunicado(produto, descricao)
            return t.decidir(t.carregar(config(contencao)), campos_comunicado.extrair_campos(texto), texto).encaminhar
        for descricao in ("Vazamento de ácido, neutralizado com calcário.", "Foi aplicado calcário no solo.",
                          "A equipe usou calcário para neutralizar o ácido.", "Feita barreira de contenção e calcário.",
                          "Usada cal virgem como neutralizante."):
            self.assertFalse(com("--", descricao), descricao)
        for descricao in ("Tombamento de carreta com calcário.", "Carreta carregada de calcário para neutralizar solo ácido.",
                          "Carreta com calcário tombou. Aplicado calcário na pista.", "O calcário caiu. Para conter, usou-se areia.",
                          "Tombou o caminhão, equipe acionada para conter o derramamento de calcário."):
            self.assertTrue(com("--", descricao), descricao)
        self.assertFalse(com("Ácido sulfúrico (neutralizado com calcário)", RIO))
        self.assertFalse(com("Ácido sulfúrico", "Foi aplicado calcário para neutralizar."))
        self.assertTrue(com("Calcário para neutralizar solo", RIO))   # no campo PRODUTO, é a própria carga

    def test_termos_de_contencao_sao_opcionais_e_conferidos(self):
        self.assertEqual(t.carregar(config())["termos_contencao_antes"], [])
        with self.assertRaises(t.ErroTriagem):
            t.carregar(config({**PARAMETROS, "termos_carga": "carga de"}))

    def test_produto_so_com_numero_usa_a_descricao(self):
        self.assertTrue(decidir("3475", "Tombamento de carreta com ferro-gusa.").encaminhar)
        self.assertFalse(decidir("3475", "Tombamento de carreta com gasolina.").encaminhar)

    def test_descricao_so_decide_quando_falta_o_produto(self):
        self.assertTrue(decidir("--", "Tombamento de carreta com ferro-gusa.").encaminhar)
        self.assertFalse(decidir("--", "Tombamento de carreta. Sem ferro-gusa na pista.").encaminhar)

    def test_carteira_sem_parametro_nao_aplica_e_parametro_invalido_para(self):
        self.assertIsNone(t.carregar(config(None)))
        ruins = ["{", "[]", {**PARAMETROS, "versao": ""}, {**PARAMETROS, "produtos_genericos": "diesel"},
                 {**PARAMETROS, "produtos_cadeia_mineral": []}, {k: v for k, v in PARAMETROS.items() if k != "evidencias_operacao"},
                 {**PARAMETROS, "produtos_sem_vinculo": [" "]}]
        for ruim in ruins:
            with self.assertRaises(t.ErroTriagem, msg=str(ruim)[:60]):
                t.carregar(config(ruim))

    def test_os_termos_sao_os_da_carteira(self):
        outro = {**PARAMETROS, "produtos_cadeia_mineral": ["coque"]}
        texto = comunicado("Coque verde de petróleo")
        self.assertTrue(t.decidir(t.carregar(config(outro)), campos_comunicado.extrair_campos(texto), texto).encaminhar)
        self.assertFalse(decidir("Coque verde de petróleo").encaminhar)


class TestComunicadoCompleto(unittest.TestCase):
    """processar_item de verdade; só a leitura do documento é simulada."""

    def processar(self, texto, cfg=None, banco=None, protocolo="300", municipio="Betim"):
        banco = banco or banco_falso.Banco(execucoes=[{"id": "EXE", "carteira_id": "CART", "empresa_id": "EMP"}])
        res = extractor.ResultadoExtracao(texto=texto, metodo_extracao="nativo", qualidade_ocr=None, paginas_processadas=1,
                                          hash_documento="h", status_processamento="processado")
        it = discovery.ItemInventario(protocolo=protocolo, ano=2026, titulo_fonte="Comunicado de Acidente - Betim/MG - 20/12/2026",
                                      municipio=municipio, data_publicada=None, url_detalhe="https://x", hash_linha="h")
        with mock.patch.object(extractor, "extrair", lambda url, acessador=None: res), \
             mock.patch.object(db_writer, "buscar_regra_evento", lambda *a, **k: None):   # só leitura de proveniência
            r = m.processar_item(banco, "EXE", "SRC", it, empresa_id="EMP", acessador=object(), config_carteira=cfg or config())
        return r, banco

    def test_mesmo_texto_com_outro_hash_nao_regrava_e_texto_novo_regrava(self):
        """A Semad devolve o mesmo comunicado com outro hash a cada leitura (RAD-002)."""
        texto = comunicado("Minério de ferro", "Tombamento de carreta.")
        _, b = self.processar(texto)
        contar = lambda: [len(b.linhas(t)) for t in ("event_scores", "evidencias", "events")]
        antes, alteradas = contar(), len(b.alteradas)
        for x in b.linhas("evidencias"):      # leitura antiga, sem o hash do texto
            x.pop("hash_evidencia", None)
        self.assertEqual(self.processar(texto, banco=b)[0]["acao"], "preservado")
        self.assertEqual((contar(), len(b.alteradas)), (antes, alteradas))
        r, _ = self.processar(texto + " Retificação: o minério atingiu o córrego.", banco=b)
        self.assertNotEqual(r["acao"], "preservado")

    def test_titulo_sem_municipio_usa_o_campo_do_comunicado_e_nao_muda_a_nota(self):
        texto = comunicado("Minério de ferro", "Tombamento de carreta.").replace("MUNICÍPIO: Betim", "MUNICÍPIO: Betim/MG")
        _, com = self.processar(texto)
        _, sem = self.processar(texto, municipio=None)
        self.assertEqual([e["municipio"] for e in sem.linhas("events")], ["Betim"])
        notas = lambda b: [(x["versao_score"], x.get("score_normalizado")) for x in b.linhas("event_scores")]
        self.assertEqual(notas(sem), notas(com))

    def scores_m8(self, banco):
        return [x for x in banco.linhas("event_scores") if str(x["versao_score"]).startswith("SCORE-M8")]

    def test_diesel_no_corrego_sai_da_fila_e_guarda_a_gravidade(self):
        r, b = self.processar(comunicado("Óleo diesel"))
        ev, = b.linhas("events")
        self.assertEqual((r["acao"], ev["status_editorial"], r["impacto_sinalizado"]), ("descartado", "descartado", True))
        det, = b.linhas("m8_acidentes_detalhe")
        self.assertIn("M8-PRODUTO-V1.1", det["motivo_descarte"])
        self.assertIn("Gravidade ambiental lida no texto: 4", det["motivo_descarte"])
        self.assertTrue(b.linhas("evidencias"))
        self.assertEqual(self.scores_m8(b), [])

    def test_sem_a_triagem_o_comportamento_antigo_continua(self):
        r, b = self.processar(comunicado("Óleo diesel"), config(None))
        self.assertEqual((r["acao"], b.linhas("events")[0]["status_editorial"]), ("revisao_humana", "em_apuracao"))

    def test_cadeia_mineral_entra_em_revisao_com_score_e_fora_da_selecao_automatica(self):
        for produto in ("Calcário", "Cal virgem", "Minério de ferro", "Ferro-gusa"):
            r, b = self.processar(comunicado(produto, "Tombamento de carreta."))
            ev, = b.linhas("events")
            self.assertEqual((r["acao"], ev["status_editorial"], ev["revisao_humana"]), ("revisao_humana", "em_apuracao", "Pendente"), produto)
            self.assertIn("cadeia mineral", ev["status_enriquecimento"])
            s, = self.scores_m8(b)
            self.assertFalse(s["componentes"]["elegibilidade_fila_editorial"]["selecionavel"])

    def test_vinculo_comprovado_nao_e_arquivado_em_nenhuma_faixa(self):
        casos = {"contextual": comunicado("Óleo diesel", "Vazamento no solo.", "Mineração"),
                 "confirmado": comunicado("Sedimentos", "Carreamento de sedimento de minério até o córrego.", "Mineração")}
        for faixa, texto in casos.items():
            r, b = self.processar(texto)
            self.assertEqual((r["faixa"], r["acao"], b.linhas("events")[0]["status_editorial"]), (faixa, "revisao_humana", "em_apuracao"))
            self.assertEqual(len(self.scores_m8(b)), 1)

        # vínculo pela régua do M8, sem modalidade minerária nem produto listado (caso real: comunicado 179/2026)
        r, b = self.processar(comunicado("Rejeito mineral aurífero", "Vazamento de rejeito.", "Instalação industrial"))
        self.assertEqual((r["faixa"], r["acao"], b.linhas("events")[0]["status_editorial"]), ("provavel", "revisao_humana", "em_apuracao"))

    def test_contextual_sem_vinculo_fica_arquivado(self):
        r, b = self.processar(comunicado("Gás natural", "Vazamento próximo à usina, atingiu o córrego.", "Transporte dutoviário"))
        self.assertEqual((r["faixa"], r["acao"], b.linhas("events")[0]["status_editorial"]), ("contextual", "contextual", "arquivado"))

    def test_filtro_de_municipio_da_carteira_segue_o_caminho_de_antes(self):
        finais = []
        for parametros in (None, PARAMETROS):
            cfg = config(parametros)
            cfg["criterios"]["municipio"] = "Itabira"
            r, b = self.processar(comunicado("Minério de ferro"), cfg)
            finais.append((r["acao"], r["motivo_fila"], b.linhas("events")[0]["status_editorial"]))
        self.assertEqual(finais[0], finais[1])

    def test_evento_que_ja_existe_nao_muda_por_causa_da_triagem(self):
        """Descartes, status e scores antigos: com ou sem a triagem, o banco termina igual."""
        for produto in ("Óleo diesel", "Cal virgem", "Minério de ferro"):
            for status in ("descartado", "em_apuracao", "pronto_para_publicar"):
                finais = []
                for cfg in (config(None), config()):
                    _, b = self.processar(comunicado(produto, "Tombamento."), config(None))
                    b.linhas("events")[0].update(status_editorial=status, revisao_humana="Aprovado")
                    self.processar(comunicado(produto, "Tombamento."), cfg, banco=b)
                    ev, = b.linhas("events")
                    self.assertEqual((ev["status_editorial"], ev["revisao_humana"]), (status, "Aprovado"))
                    finais.append((ev["status_enriquecimento"], [(s["versao_score"], s["score_bruto"], s["prioridade"]) for s in b.linhas("event_scores")]))
                self.assertEqual(finais[0], finais[1], (produto, status))

    def test_parametros_nao_sao_alterados(self):
        antes = copy.deepcopy(PARAMETROS)
        self.processar(comunicado("Cal virgem"))
        self.assertEqual(antes, PARAMETROS)


if __name__ == "__main__":
    unittest.main()
