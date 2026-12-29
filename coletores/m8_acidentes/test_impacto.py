"""RAD-076: impacto afirmado soma nota; impacto só possível fica com zero e vai para conferência humana (M8-IMPACTO)."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import impacto_comunicado
import regras_config
import scoring
import signals

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "cartas", "regras")
with open(os.path.join(RAIZ, "minera-minas-20261229-impacto-comprovado.json"), encoding="utf-8") as f:
    CFG = next(r for r in json.load(f)["regras"] if r["chave"] == "acidentes-semad")["ajustes_do_modulo"]["gravidade.impacto"]
RIO, RISCO, GENTE = ("atingiu_ou_pode_atingir_curso_dagua", "risco_estrutural_ou_interrupcao_abastecimento",
                     "vitimas_evacuacao_bloqueio_ou_risco_comunidade")


def ler(texto):
    with mock.patch.object(signals, "_IMPACTO", CFG):
        s = signals.extrair_signais_gravidade(texto, atraso_comunicacao_minutos=0)
    return s, *scoring.score_gravidade(s)


class TestImpacto(unittest.TestCase):
    def test_possivel_nao_vira_comprovado(self):
        for t in ("O produto pode atingir o rio Manso.", "Vazaram 5.000 litros que podem chegar ao sistema rio Manso.", "Há informações de curso d'água nas proximidades.",
                  "Risco de contaminação do córrego.", "Barreiras instaladas para evitar que atingisse o ribeirão."):
            s, nota, _ = ler(t)
            self.assertEqual((getattr(s, RIO), s.possiveis, nota), (False, (RIO,), 0.0), t)

    def test_afirmado_continua_somando(self):
        for t in ("O vazamento atingiu o Córrego São Luiz.", "Houve represamento pontual do curso d'água.", "Produto derramado, atingindo o Córrego São Domingos."):
            s, nota, _ = ler(t)
            self.assertEqual((getattr(s, RIO), s.possiveis, nota), (True, (), 3.0), t)

    def test_negado_ou_nome_de_lugar_nao_e_nada(self):
        for t in ("Não observamos presença de curso d'água nas proximidades que possa ser atingido.", "MUNICÍPIO: Córrego Danta/MG", "Local: Rua Rio Doce s/n",
                  "Foi necessário acionar o plantão rodoviário local."):
            s, nota, _ = ler(t)
            self.assertEqual((getattr(s, RIO), s.possiveis, nota), (False, (), 0.0), t)

    def test_comunicado_que_nega_o_dano_pede_conferencia(self):
        s, nota, _ = ler("Vazamento de parte da carga perto do Rio Turvo. O produto se dispersou, mas não atingiu o curso d'água.")
        self.assertEqual((s.possiveis, nota), ((RIO,), 0.0))

    def test_rompimento_confirmado_segue_em_alerta(self):
        s, nota, nivel = ler("Ocorreu o rompimento do dique. O rejeito atingiu o córrego do Vale.")
        self.assertEqual((getattr(s, RISCO), s.possiveis, nota, nivel), (True, (), 7.0, "alerta_imediato"))

    def test_suspeita_de_rompimento_vai_para_conferencia_sem_nota(self):
        for t in ("Vistoria apura eventual rompimento de dique.", "Comunicado de risco de rompimento da barragem."):
            s, nota, _ = ler(t)
            self.assertEqual((getattr(s, RISCO), nota), (False, 0.0), t)
            self.assertTrue({"suspeita_rompimento", RISCO} & set(s.possiveis), t)
        s = ler("Vistoria apura eventual rompimento de dique.")[0]
        self.assertEqual(scoring.montar_memoria_calculo_gravidade(s)["gatilhos_aplicados"], {})

    def test_pessoas(self):
        self.assertEqual(ler("Houve evacuação de moradores.")[1], 1.0)
        s, nota, _ = ler("O material representa risco à comunidade.")
        self.assertEqual((s.possiveis, nota), ((GENTE,), 0.0))

    def test_sem_o_bloco_a_leitura_e_a_de_antes(self):
        s = signals.extrair_signais_gravidade("O produto pode atingir o rio Manso.", atraso_comunicacao_minutos=0)
        self.assertEqual((signals._IMPACTO, getattr(s, RIO), s.possiveis, scoring.score_gravidade(s)[0]), (None, True, (), 3.0))
        s = signals.extrair_signais_gravidade("Vistoria apura eventual rompimento de dique.", atraso_comunicacao_minutos=0)
        self.assertEqual(scoring.score_gravidade(s)[0], 2.0)

    def test_configuracao(self):
        self.assertEqual(impacto_comunicado.erros(CFG), [])
        for ruim in ({}, {**CFG, "ressalvas": []}, {**CFG, "janela_ressalva_caracteres": 0}, {**CFG, "versao": "1"}, {**CFG, "peso": 3}):
            self.assertTrue(impacto_comunicado.erros(ruim))
        self.assertTrue(regras_config._tirar_opcionais("modulos", {"M8": {"gravidade": {"impacto": {}}}}))


if __name__ == "__main__":
    unittest.main()
