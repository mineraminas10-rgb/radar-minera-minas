import unittest

from signals import (
    extrair_signais_vinculo,
    extrair_signais_gravidade,
    extrair_evidencias_vinculo,
    extrair_evidencias_gravidade,
    extrair_suspeitas_gravidade,
    horas_ate_comunicacao,
    pontos_suspeita_gravidade,
)


class TestEvidenciasVinculo(unittest.TestCase):

    def test_material_mineral_gera_evidencia_com_trecho(self):
        texto = "Houve derramamento de minério de ferro na pista da rodovia."
        evidencias = extrair_evidencias_vinculo(texto)
        campos = {e["campo"] for e in evidencias}
        self.assertIn("material_mineral", campos)
        # o trecho literal precisa conter a palavra que disparou o sinal
        ev_material = next(e for e in evidencias if e["campo"] == "material_mineral")
        self.assertIn("minério", ev_material["trecho_literal"].lower())

    def test_negacao_nao_gera_evidencia_falsa(self):
        # mesmo texto do teste de sinais que comprova a guarda de negação —
        # aqui a garantia é que a evidência (não só o booleano) respeita a
        # negação: não faz sentido gravar um trecho como "prova" de vínculo
        # minerário quando o próprio texto nega o vínculo.
        texto = "Comunicado sem vínculo minerário comprovado; produto é pigmento industrial."
        evidencias = extrair_evidencias_vinculo(texto)
        campos = {e["campo"] for e in evidencias}
        self.assertNotIn("modalidade_mineracao", campos)

    def test_sem_sinais_lista_vazia(self):
        texto = "Vazamento de óleo lubrificante de caminhão de carga geral."
        evidencias = extrair_evidencias_vinculo(texto)
        campos = {e["campo"] for e in evidencias}
        self.assertNotIn("material_mineral", campos)
        self.assertNotIn("modalidade_mineracao", campos)

    def test_dedup_mesmo_trecho_nao_repete(self):
        # duas palavras da mesma lista na mesma frase não devem gerar duas
        # evidências idênticas pro mesmo campo+trecho
        texto = "atividade minerária de mineração intensa na região"
        evidencias = extrair_evidencias_vinculo(texto)
        pares = [(e["campo"], e["trecho_literal"]) for e in evidencias]
        self.assertEqual(len(pares), len(set(pares)))


class TestEvidenciasGravidade(unittest.TestCase):

    def test_curso_dagua_gera_evidencia(self):
        texto = "O material atingiu o córrego próximo à captação de água do município."
        evidencias = extrair_evidencias_gravidade(texto)
        campos = {e["campo"] for e in evidencias}
        self.assertIn("atingiu_ou_pode_atingir_curso_dagua", campos)

    def test_vitimas_evacuacao_gera_evidencia(self):
        texto = "Houve evacuação preventiva de moradores próximos à estrutura."
        evidencias = extrair_evidencias_gravidade(texto)
        campos = {e["campo"] for e in evidencias}
        self.assertIn("vitimas_evacuacao_bloqueio_ou_risco_comunidade", campos)

    def test_horizontes_barragem_local_nao_e_risco_estrutural(self):
        # semad-m8-262 / event_id bd88f24c-…: barragem como local/contenção;
        # «não alterou a situação da barragem» fica fora da janela de 25 chars.
        texto = (
            "Ocorreu represamento pontual do curso d'água junto à contenção. "
            "O material ficou retido na barragem e não alterou a situação da barragem."
        )
        sinais = extrair_signais_gravidade(texto)
        self.assertTrue(sinais.atingiu_ou_pode_atingir_curso_dagua)
        self.assertFalse(sinais.risco_estrutural_ou_interrupcao_abastecimento)
        campos = {e["campo"] for e in extrair_evidencias_gravidade(texto)}
        self.assertNotIn("risco_estrutural_ou_interrupcao_abastecimento", campos)

    def test_barragem_com_contexto_de_risco_dispara_estrutural(self):
        texto = "Há risco de rompimento da barragem."
        sinais = extrair_signais_gravidade(texto)
        self.assertTrue(sinais.risco_estrutural_ou_interrupcao_abastecimento)
        campos = {e["campo"] for e in extrair_evidencias_gravidade(texto)}
        self.assertIn("risco_estrutural_ou_interrupcao_abastecimento", campos)

    def test_sirene_e_interrupcao_abastecimento_seguem_estruturais(self):
        self.assertTrue(
            extrair_signais_gravidade("Acionamento de sirene na área industrial.")
            .risco_estrutural_ou_interrupcao_abastecimento
        )
        self.assertTrue(
            extrair_signais_gravidade("Houve interrupção de abastecimento no município.")
            .risco_estrutural_ou_interrupcao_abastecimento
        )


class TestAceiteSabara257(unittest.TestCase):
    """FI-15-09 (aceite M8, Sabará, PDF SEMAD 257/2026): plural de curso d'água, atraso de 76 h lido do
    cabeçalho e 'eventual rompimento' como suspeita (não dano)."""

    CABECALHO = (
        "MODALIDADE DO ACIDENTE: Outros\n"
        "LOCAL: MG-05\n"
        "MUNICÍPIO: Sabará\n"
        "DATA/HORA DA OCORRÊNCIA: 16/11/2026 - 12:00\n"
        "DATA/HORA DO COMUNICADO AO NEA: 19/11/2026 - 16:00\n"
        "BREVE DESCRIÇÃO DA OCORRÊNCIA: "
    )

    def test_plural_cursos_dagua_com_apostrofo_reto_e_curvo_com_e_sem_acento(self):
        for forma in ("cursos d'água", "cursos d’água", "cursos d'agua", "cursos d’agua", "Cursos D'Água"):
            with self.subTest(forma=forma):
                texto = f"Há suspeitas de carreamento de material para {forma}."
                self.assertTrue(extrair_signais_gravidade(texto).atingiu_ou_pode_atingir_curso_dagua)
                campos = {e["campo"] for e in extrair_evidencias_gravidade(texto)}
                self.assertIn("atingiu_ou_pode_atingir_curso_dagua", campos)

    def test_singular_com_apostrofo_curvo_tambem_casa(self):
        self.assertTrue(extrair_signais_gravidade("Atingiu o curso d’água.").atingiu_ou_pode_atingir_curso_dagua)

    def test_suspeita_com_quebra_de_linha_do_ocr(self):
        """Texto REAL do OCR de produção (17/12): 'eventual' e 'rompimento' em linhas diferentes."""
        texto = ("provocaram suspeitas de carreamento de sedimentos e resíduos sólidos para cursos d'água e eventual\n"
                 "rompimento de dique de contenção de sedimentos em aterro de resíduos sólidos")
        sig = extrair_signais_gravidade(texto)
        self.assertFalse(sig.risco_estrutural_ou_interrupcao_abastecimento)
        self.assertTrue(sig.suspeita_rompimento)
        self.assertEqual(pontos_suspeita_gravidade(texto), 2.0)
        for quebra in ("\r\n", "\t", "\u00a0"):
            with self.subTest(quebra=repr(quebra)):
                t2 = texto.replace("eventual\n", "eventual" + quebra)
                self.assertFalse(extrair_signais_gravidade(t2).risco_estrutural_ou_interrupcao_abastecimento)
                self.assertTrue(extrair_signais_gravidade(t2).suspeita_rompimento)

    def test_negacao_da_barragem_com_quebra_de_linha(self):
        """Horizontes 262/2026: 'não alterou a situação da barragem' quebrado pelo pdfplumber/OCR."""
        texto = "O material aportado no reservatório não\nalterou a situação da barragem."
        self.assertFalse(extrair_signais_gravidade(texto).risco_estrutural_ou_interrupcao_abastecimento)

    def test_curso_dagua_negado_continua_nao_disparando(self):
        self.assertFalse(extrair_signais_gravidade("Sem cursos d'água atingidos.").atingiu_ou_pode_atingir_curso_dagua)

    def test_atraso_76h_lido_do_cabecalho_dispara_mais_de_6_horas(self):
        texto = self.CABECALHO + "Ocorrência em área de mineração."
        self.assertTrue(extrair_signais_gravidade(texto).comunicacao_mais_de_6_horas)
        ev = [e for e in extrair_evidencias_gravidade(texto) if e["campo"] == "comunicacao_mais_de_6_horas"]
        self.assertEqual(len(ev), 1)
        self.assertIn("16/11/2026", ev[0]["trecho_literal"])
        self.assertIn("19/11/2026", ev[0]["trecho_literal"])
        self.assertEqual(ev[0]["palavra_gatilho"], "atraso 4560 min")

    def test_atraso_informado_por_quem_chama_prevalece(self):
        texto = self.CABECALHO + "Ocorrência."
        self.assertFalse(extrair_signais_gravidade(texto, atraso_comunicacao_minutos=60).comunicacao_mais_de_6_horas)

    def test_sem_cabecalho_nao_inventa_atraso(self):
        self.assertFalse(extrair_signais_gravidade("Comunicado sem datas, 76 h depois.").comunicacao_mais_de_6_horas)

    def test_atraso_de_ate_6_horas_nao_dispara(self):
        texto = ("MODALIDADE DO ACIDENTE: Outros\nDATA/HORA DA OCORRÊNCIA: 16/11/2026 - 12:00\n"
                 "DATA/HORA DO COMUNICADO AO NEA: 16/11/2026 - 18:00\n")
        self.assertFalse(extrair_signais_gravidade(texto).comunicacao_mais_de_6_horas)

    def test_eventual_rompimento_e_suspeita_nao_dano(self):
        texto = "Suspeitas de carreamento para cursos d'água e eventual rompimento de dique."
        sinais = extrair_signais_gravidade(texto)
        self.assertFalse(sinais.risco_estrutural_ou_interrupcao_abastecimento)
        self.assertTrue(sinais.atingiu_ou_pode_atingir_curso_dagua)
        campos = {e["campo"] for e in extrair_evidencias_gravidade(texto)}
        self.assertNotIn("risco_estrutural_ou_interrupcao_abastecimento", campos)
        suspeitas = extrair_suspeitas_gravidade(texto)
        self.assertEqual(len(suspeitas), 1)
        self.assertEqual(suspeitas[0]["status"], "suspeita")
        self.assertIn("eventual rompimento", suspeitas[0]["trecho_literal"])

    def test_eventual_rompimento_de_barragem_nao_vira_contexto_de_risco(self):
        texto = "Há suspeita de eventual rompimento da barragem."
        self.assertFalse(extrair_signais_gravidade(texto).risco_estrutural_ou_interrupcao_abastecimento)

    def test_rompimento_afirmado_continua_disparando(self):
        texto = "Houve rompimento do dique de contenção."
        self.assertTrue(extrair_signais_gravidade(texto).risco_estrutural_ou_interrupcao_abastecimento)
        self.assertEqual(extrair_suspeitas_gravidade(texto), [])

    def test_horas_ate_comunicacao_e_calculada_das_datas(self):
        self.assertEqual(horas_ate_comunicacao(self.CABECALHO), 76.0)
        self.assertIsNone(horas_ate_comunicacao("Comunicado sem datas, 76 h depois."))

    def test_peso_da_suspeita_vale_dois_e_e_configuravel(self):
        texto = "Suspeitas de carreamento e eventual rompimento de dique."
        self.assertEqual(pontos_suspeita_gravidade(texto), 2.0)
        self.assertEqual(pontos_suspeita_gravidade(texto, peso=1.0), 1.0)
        self.assertEqual(pontos_suspeita_gravidade("Houve rompimento do dique."), 0.0)

    def test_suspeita_vira_sinal_e_soma_dois_no_score(self):
        from scoring import score_gravidade
        sig = extrair_signais_gravidade("Há eventual rompimento de dique de contenção.")
        self.assertTrue(sig.suspeita_rompimento)
        self.assertFalse(sig.risco_estrutural_ou_interrupcao_abastecimento)
        self.assertEqual(score_gravidade(sig)[0], 2)

    def test_suspeita_e_confirmado_no_mesmo_texto_conta_so_dois(self):
        from scoring import score_gravidade
        sig = extrair_signais_gravidade("Houve rompimento do dique. Há ainda eventual rompimento de outra estrutura.")
        self.assertTrue(sig.risco_estrutural_ou_interrupcao_abastecimento)
        self.assertTrue(sig.suspeita_rompimento)
        self.assertEqual(score_gravidade(sig)[0], 2)
        self.assertEqual(pontos_suspeita_gravidade("Houve rompimento do dique. Há ainda eventual rompimento de outra estrutura."), 0.0)

    def test_risco_de_rompimento_continua_disparando(self):
        self.assertTrue(
            extrair_signais_gravidade("Há risco de rompimento da barragem.").risco_estrutural_ou_interrupcao_abastecimento
        )


class TestConsistenciaComSignais(unittest.TestCase):
    """As evidências e os sinais booleanos têm que concordar: se o sinal
    booleano é True, tem que existir pelo menos uma evidência pro campo
    correspondente (checklist: 'exigir ao menos uma evidência ativa para
    cada frase factual')."""

    def test_todo_sinal_positivo_tem_evidencia(self):
        texto = "Comunicado de tombamento envolvendo minério de ferro e nitrato de amônia na barragem."
        sinais = extrair_signais_vinculo(texto)
        evidencias = extrair_evidencias_vinculo(texto)
        campos_com_evidencia = {e["campo"] for e in evidencias}

        mapa_sinal_para_campo = {
            "modalidade_mineracao": sinais.modalidade_mineracao,
            "material_mineral": sinais.material_mineral,
            "insumo_estrutura_vinculada": sinais.insumo_estrutura_vinculada,
        }
        for campo, valor in mapa_sinal_para_campo.items():
            if valor:
                self.assertIn(campo, campos_com_evidencia, f"sinal {campo}=True sem evidência correspondente")


if __name__ == "__main__":
    unittest.main()
