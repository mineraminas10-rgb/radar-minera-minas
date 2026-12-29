"""RAD-002: a leitura diária não pode reescrever nota sem fato novo (achado de 29/12/2026: 119 notas numa rodada)."""
import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import criticidade as c  # noqa: E402
import criticidade_db as db  # noqa: E402
import nota_estavel  # noqa: E402
import recalcular_criticidade as rc  # noqa: E402
from banco_falso import Banco  # noqa: E402

PAR = c.parametros_do_evento("CRIT-V1.3", c.carregar_parametros())
HOJE = date(2026, 12, 29)
NOTA = {"event_id": "E", "score_bruto": 10.0, "score_normalizado": 100.0, "prioridade": "A", "versao_score": "SCORE-M9A-V0.2",
        "regra_evento_id": None, "regra_evento_versao": None, "gatilhos_aplicados": {"mudanca_material": 4}, "redutores_aplicados": {},
        "piso_aplicado": None, "teto_aplicado": None, "estagio": "preliminar"}


def ato(dias, referencia=HOJE, **k):
    entrada = {"tipo_scm": "CONC LAV/DECAIMENTO CONCESSÃO LAVRA INSTAURADO PUBL", "data_ato": (HOJE - timedelta(days=dias)).isoformat(),
               "titular": "ANGLOGOLD ASHANTI", "substancia": "MINÉRIO DE OURO", "area_ha": "1852.42", "n_municipios": 1, "tem_evidencia": True}
    return c.classificar_m9a({**entrada, **k}, PAR, referencia)


class TestNotaDoModulo(unittest.TestCase):
    def banco(self, **k):
        return Banco(event_scores=[{"id": "S", "vigente": True, **NOTA, **k}])

    def test_mesma_nota_nao_vira_linha_nova(self):
        self.assertTrue(nota_estavel.ja_vigente(self.banco(), "E", "SCORE-M9A-%", dict(NOTA, score_bruto=10)))

    def test_o_banco_devolve_numero_como_texto(self):
        self.assertTrue(nota_estavel.ja_vigente(self.banco(score_bruto="10.00", score_normalizado="100.00"), "E", "SCORE-M9A-%", NOTA))

    def test_qualquer_mudanca_real_grava(self):
        for campo, valor in (("score_bruto", 8), ("prioridade", "B"), ("versao_score", "SCORE-M9A-V0.3"), ("teto_aplicado", 5),
                             ("gatilhos_aplicados", {"rotina": 1}), ("regra_evento_versao", 2)):
            self.assertFalse(nota_estavel.ja_vigente(self.banco(), "E", "SCORE-M9A-%", dict(NOTA, **{campo: valor})), campo)

    def test_sem_nota_vigente_ou_de_outro_evento_grava(self):
        self.assertFalse(nota_estavel.ja_vigente(Banco(), "E", "SCORE-M9A-%", NOTA))
        self.assertFalse(nota_estavel.ja_vigente(self.banco(vigente=False), "E", "SCORE-M9A-%", NOTA))
        self.assertFalse(nota_estavel.ja_vigente(self.banco(), "OUTRO", "SCORE-M9A-%", NOTA))


class TestCriticidade(unittest.TestCase):
    def test_um_dia_a_mais_nao_reescreve_a_nota(self):
        b = Banco()
        self.assertEqual(db.gravar_criticidade(b, "E", ato(738)), "gravado")
        self.assertEqual(db.gravar_criticidade(b, "E", ato(738, HOJE + timedelta(days=1))), "inalterado")
        self.assertEqual(len(b.linhas("event_scores")), 1)

    def test_o_limite_ultrapassado_continua_na_comparacao(self):
        self.assertEqual(db._sem_dias(["fase=efetiva", "idade_739d_acima_de_365d_desce_de_ALTA"]),
                         ["fase=efetiva", "idade_acima_de_365d_desce_de_ALTA"])
        b = Banco()
        db.gravar_criticidade(b, "E", ato(100))
        self.assertEqual(db.gravar_criticidade(b, "E", ato(400)), "gravado")


class TestRecalculoDePendentes(unittest.TestCase):
    def rodar(self, evidencia_em, **k):
        b = Banco(events=[{"id": "E", "id_evento": "anm-x", "empresa_id": "EMP", "data_evento": "2026-05-05",
                           "titulo_fato": "Instauração de decaimento de concessão de lavra", "tipo_evento": "movimentacao_scm_anm",
                           "empresa": "ANGLOGOLD ASHANTI", "modulo": "M9A_anm_movimentacoes"}],
                  evidencias=[{"id": "V", "event_id": "E", "campo_sustentado": "descricao_tipo_evento", "created_at": evidencia_em,
                               "trecho_literal": "CONC LAV/DECAIMENTO CONCESSÃO LAVRA INSTAURADO PUBL"}],
                  event_scores=[{"id": "S", "event_id": "E", "vigente": True, "versao_score": "CRIT-V1.3", "estagio": "preliminar",
                                 "created_at": "2026-12-20T10:00:00+00:00",
                                 "componentes": {"modulo": "M9A", "provisoria": True, "criticidade": "POTENCIAL_ALTA_PENDENTE_EVIDENCIA"}}])
        r = rc.recalcular_pendentes(b, c.carregar_parametros(), HOJE, **k)
        return (r["examinados"], r["gravados"], r["inalterados"], r["erros"]), len(b.linhas("event_scores"))

    def test_sem_evidencia_nova_a_nota_fica(self):
        self.assertEqual(self.rodar("2026-12-01T10:00:00+00:00"), ((1, 0, 1, 0), 1))

    def test_evidencia_que_chegou_depois_recalcula_e_guarda_a_anterior(self):
        self.assertEqual(self.rodar("2026-12-28T10:00:00+00:00"), ((1, 1, 0, 0), 2))

    def test_recalculo_manual_continua_disponivel(self):
        self.assertEqual(self.rodar("2026-12-01T10:00:00+00:00", so_com_evidencia_nova=False), ((1, 1, 0, 0), 2))


if __name__ == "__main__":
    unittest.main()
