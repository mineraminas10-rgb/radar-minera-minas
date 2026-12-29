"""Recálculo automático (CRIT-V1.4): evidência/tipo oficial entram -> mesma régua -> nova versão, histórico preservado."""
import json
import os
import re
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import criticidade as c
import criticidade_db as db
import recalcular_criticidade as rc

HOJE = date(2026, 10, 14)
PAR = c.carregar_parametros()
ANGLO = {"id": "E1", "id_evento": "anm-m9a-anglogold-decaimento-000334-1973", "empresa": "ANGLOGOLD ASHANTI CORREGO DO SITIO MINERACAO S.A.",
         "empresa_id": None, "municipio": "Sabará", "data_evento": "2026-05-05", "tipo_evento": "Procedimento de decaimento de concessão",
         "decisao": "Instauração de processo administrativo de decaimento", "atividade": "Mineração de ouro",
         "palavras_chave": "ouro; decaimento", "titulo_fato": "ANM instaura decaimento", "impacto_dimensionado": "1.852,42 ha"}


def ev(campo, trecho, sup=False):
    return {"campo_sustentado": campo, "trecho_literal": trecho, "superseded": sup}


class TestReclassificacao(unittest.TestCase):
    def test_sem_evidencia_fica_potencial_critico_provisorio(self):
        r = rc.reclassificar_m9a(ANGLO, [], PAR, HOJE)
        self.assertEqual(r.nivel, c.ESTADO_POTENCIAL_CRITICO)
        self.assertTrue(r.provisoria)
        self.assertFalse(r.selecionavel)

    def test_com_evidencia_mas_sem_tipo_oficial_continua_provisorio_e_nao_selecionavel(self):
        r = rc.reclassificar_m9a(ANGLO, [ev("titular", "ANGLOGOLD ASHANTI")], PAR, HOJE)
        self.assertEqual(r.nivel, "CRITICO")
        self.assertTrue(r.provisoria)
        self.assertFalse(r.selecionavel)

    def test_com_tipo_oficial_vira_definitiva_pela_mesma_regua(self):
        evid = [ev("descricao_tipo_evento", "CONC LAV/DECAIMENTO CONCESSÃO LAVRA INSTAURADO PUBL"), ev("titular", "ANGLOGOLD ASHANTI"),
                ev("substancia", "MINÉRIO DE OURO"), ev("area_ha", "1852.42")]
        r = rc.reclassificar_m9a(ANGLO, evid, PAR, HOJE)
        self.assertEqual((r.nivel, r.prioridade, r.provisoria, r.origem_classificacao), ("CRITICO", "A", False, "tipo_oficial"))
        self.assertTrue(r.selecionavel)
        self.assertEqual(r.versao_regra, "CRIT-V1.4")

    def test_evidencia_superseded_nao_conta(self):
        r = rc.reclassificar_m9a(ANGLO, [ev("titular", "X", sup=True)], PAR, HOJE)
        self.assertEqual(r.nivel, c.ESTADO_POTENCIAL_CRITICO)


class _SB:  # banco falso mínimo para criticidade_db.gravar_criticidade
    def __init__(self, rows):
        self.rows = rows

    class _Q:
        def __init__(self, sb, op=None, payload=None):
            self.sb, self.op, self.payload, self.f = sb, op, payload, {}

        def select(self, *_):
            return self

        def eq(self, k, v):
            self.f[k] = v
            return self

        def like(self, k, v):   # só prefixo ('CRIT-%'), como usado por gravar_criticidade
            self.lk = (k, v.rstrip("%"))
            return self

        def update(self, p):
            self.op, self.payload = "u", p
            return self

        def insert(self, p):
            self.op, self.payload = "i", p
            return self

        def execute(self):
            lk = getattr(self, 'lk', None)
            m = [r for r in self.sb.rows if all(r.get(k) == v for k, v in self.f.items())
                 and (lk is None or str(r.get(lk[0], '')).startswith(lk[1]))]
            if self.op == "i":
                self.sb.rows.append(dict(self.payload, id=len(self.sb.rows) + 1))
            elif self.op == "u":
                for r in m:
                    r.update(self.payload)
            return type("R", (), {"data": m if self.op is None else None})()

    def table(self, _):
        return _SB._Q(self)


class _Fonte:
    def __init__(self, evidencias):
        self._ev = evidencias

    def pendentes(self):
        return [{"event_id": "E1", "versao_score": PAR["versao_regra"]}]

    def evento(self, _):
        return ANGLO

    def evidencias(self, _):
        return self._ev


class TestRecalculoGrava(unittest.TestCase):
    def test_historico_preservado_e_idempotente(self):
        pend = rc.reclassificar_m9a(ANGLO, [], PAR, HOJE)
        sb = _SB([])
        db.gravar_criticidade(sb, "E1", pend)
        self.assertEqual(len(sb.rows), 1)
        evid = [ev("descricao_tipo_evento", "CONC LAV/DECAIMENTO CONCESSÃO LAVRA INSTAURADO PUBL"), ev("titular", "ANGLOGOLD ASHANTI"),
                ev("substancia", "MINÉRIO DE OURO"), ev("area_ha", "1852.42")]
        r1 = rc.recalcular_pendentes(sb, PAR, HOJE, fonte=_Fonte(evid))
        self.assertEqual(r1["gravados"], 1)
        self.assertEqual(len(sb.rows), 2)
        self.assertFalse(sb.rows[0]["vigente"])
        self.assertEqual(sb.rows[0]["componentes"]["criticidade"], c.ESTADO_POTENCIAL_CRITICO)  # linha antiga preservada
        self.assertTrue(sb.rows[1]["vigente"])
        self.assertEqual(sb.rows[1]["componentes"]["criticidade"], "CRITICO")
        r2 = rc.recalcular_pendentes(sb, PAR, HOJE, fonte=_Fonte(evid))
        self.assertEqual((r2["gravados"], r2["inalterados"]), (0, 1))
        self.assertEqual(len(sb.rows), 2)


class TestSqlEspelhaParametros(unittest.TestCase):
    def test_seed_da_migracao_e_igual_ao_json(self):
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "supabase", "migrations_pendentes",
                            "20261014_criticidade_crit_v1.sql")
        if not os.path.exists(base):
            self.skipTest("migração pendente não está na árvore")
        sql = open(base, encoding="utf-8").read()
        m = re.search(r"\$json\$(.*?)\$json\$", sql, flags=re.S)
        self.assertIsNotNone(m)
        self.assertEqual(json.loads(m.group(1)), PAR)

    def test_portao_do_servidor_bloqueia_provisoria_pendente_e_nao_avaliavel(self):
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "supabase", "migrations_pendentes",
                            "20261014_criticidade_crit_v1.sql")
        if not os.path.exists(base):
            self.skipTest("migração pendente não está na árvore")
        sql = open(base, encoding="utf-8").read()
        for flag in ("classificacao_provisoria", "pendente_de_evidencia", "nao_avaliavel", "evidencia_insuficiente", "bloqueado_por_falta_de_documento"):
            self.assertIn(flag, sql)
        self.assertIn("status_editorial_novos", sql)


if __name__ == "__main__":
    unittest.main()


class _QFonte:
    def __init__(self, dados): self.dados, self.f = dados, []
    def select(self, *_): return self
    def eq(self, c, v): self.f.append(lambda x: x.get(c) == v); return self
    def like(self, c, v): self.f.append(lambda x: str(x.get(c, "")).startswith(v.rstrip("%"))); return self
    def range(self, a, b): self.a, self.b = a, b; return self
    def execute(self):
        rows = [x for x in self.dados if all(f(x) for f in self.f)][self.a:self.b + 1]
        return type("R", (), {"data": rows})()


class _SBFonte:
    def __init__(self, tabelas): self.tabelas = tabelas
    def table(self, t): return _QFonte(self.tabelas.get(t, []))


class TestPendentesIncluiM9ASemCriticidade(unittest.TestCase):
    def test_evento_m9a_sem_crit_vigente_entra_e_o_com_crit_atual_nao(self):
        import recalcular_criticidade as rc
        sb = _SBFonte({
            "event_scores": [{"event_id": "COM", "vigente": True, "versao_score": rc.c.VERSAO_REGRA,
                              "componentes": {"modulo": "M9A", "provisoria": False, "evidencia_suficiente": True}}],
            "events": [{"id": "COM", "modulo": "M9A_anm_movimentacoes"}, {"id": "SEM", "modulo": "M9A_anm_movimentacoes"},
                       {"id": "M8", "modulo": "M8_acidentes_ambientais"}],
        })
        ids = [p["event_id"] for p in rc.FonteSupabase(sb).pendentes()]
        self.assertEqual(ids, ["SEM"])

    def test_acervo_na_v1_3_nao_vira_pendente_e_versao_anterior_continua_pendente(self):
        def nota(evento, versao, **comp):
            return {"event_id": evento, "vigente": True, "versao_score": versao,
                    "componentes": {"modulo": "M9A", "provisoria": False, "evidencia_suficiente": True, **comp}}
        sb = _SBFonte({"event_scores": [nota("V13", "CRIT-V1.3"), nota("V12", "CRIT-V1.2"), nota("PROV", "CRIT-V1.3", provisoria=True)]})
        self.assertEqual(rc.FonteSupabase(sb).pendentes(), [{"event_id": "V12", "versao_score": "CRIT-V1.2"},
                                                            {"event_id": "PROV", "versao_score": "CRIT-V1.3"}])

    def test_cada_evento_e_recalculado_na_versao_em_que_nasceu(self):
        nexa = dict(ANGLO, empresa="NEXA RECURSOS MINERAIS", data_evento="2026-09-01")
        evid = [ev("descricao_tipo_evento", "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL"), ev("titular", "NEXA RECURSOS MINERAIS"),
                ev("substancia", "MINÉRIO DE ZINCO"), ev("area_ha", "100")]
        nexa["municipio"] = "Paracatu; Vazante"

        class Fonte(_Fonte):
            def pendentes(self): return [{"event_id": "A", "versao_score": "CRIT-V1.3"}, {"event_id": "B", "versao_score": None},
                                         {"event_id": "C", "versao_score": "CRIT-V1.4"}]
            def evento(self, _): return nexa
        saida = []
        rc.recalcular_pendentes(None, PAR, HOJE, fonte=Fonte(evid),
                                gravar=lambda sb, e, res, empresa_id=None: saida.append((e, res.versao_regra, res.nivel)) or "gravado")
        self.assertEqual(saida, [("A", "CRIT-V1.3", "BAIXA"), ("B", "CRIT-V1.3", "BAIXA"), ("C", "CRIT-V1.4", "MEDIA")])

