import os, sys, unittest
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import main as m
import discovery
from scoring import SignaisGravidade


class _Q:
    def __init__(self, sb): self.sb, self.f, self.op, self.p = sb, {}, "select", None
    def select(self, *_): return self
    def eq(self, k, v): self.f[k] = v; return self
    def like(self, k, padrao): self.l = getattr(self, "l", {}); self.l[k] = padrao.rstrip("%"); return self
    def _casa(self, x):
        return all(x.get(k) == v for k, v in self.f.items()) and \
            all(str(x.get(k) or "").startswith(p) for k, p in getattr(self, "l", {}).items())
    def update(self, p): self.op, self.p = "update", p; return self
    def insert(self, p): self.op, self.p = "insert", p; return self
    def execute(self):
        class R: data = []
        r = R()
        if self.op == "select": r.data = [x for x in self.sb.rows if self._casa(x)]
        elif self.op == "update":
            for x in self.sb.rows:
                if self._casa(x): x.update(self.p)
        else: self.sb.rows.append(dict(self.p))
        return r


class SB:
    def __init__(self): self.rows = []
    def table(self, n): return _Q(self)


def item(titulo):
    return discovery.ItemInventario(protocolo="1/2026", ano=2026, titulo_fonte=titulo, municipio="Ouro Preto",
                                    data_publicada=None, url_detalhe="https://x", hash_linha="h") \
        if hasattr(discovery, "ItemInventario") else None


class TestCriticidadeM8(unittest.TestCase):
    def test_falha_de_extracao_vira_nao_avaliavel_nunca_rotina(self):
        sb = SB()
        m._gravar_criticidade_m8(sb, "E1", item("Comunicado 05/10/2026"), "EMP", "falha_extracao", "contextual", tem_evidencia=False,
                                 motivo_falha="OCR não produziu texto legível")
        self.assertEqual(len(sb.rows), 1)
        self.assertEqual(sb.rows[0]["versao_score"], "CRIT-V1.4")
        self.assertEqual(sb.rows[0]["componentes"]["criticidade"], "NAO_AVALIAVEL")
        self.assertIsNone(sb.rows[0]["prioridade"])
        self.assertEqual(sb.rows[0]["componentes"]["motivos"], ["nao_avaliavel_falha_de_extracao"])

    def test_teto_de_requisicoes_e_detectado_como_limite_nao_como_falha(self):
        self.assertTrue(m._parou_por_limite("limite:limite de 200 requisições por rodada"))
        self.assertTrue(m._parou_por_limite("página individual sem texto suficiente (limite:limite de 200 requisições por rodada@u)"))
        self.assertFalse(m._parou_por_limite("OCR não produziu texto legível"))
        self.assertFalse(m._parou_por_limite("barreira_de_acesso:captcha"))
        self.assertFalse(m._parou_por_limite(None))

    def test_palavra_chave_recente_e_media_nunca_alta(self):
        sb = SB()
        sig = SignaisGravidade(atingiu_ou_pode_atingir_curso_dagua=True)
        m._gravar_criticidade_m8(sb, "E2", item("Comunicado 05/10/2026"), "EMP", "processado", "confirmado",
                                 sig_gravidade=sig, score_g=3, hoje=date(2026, 10, 14))
        self.assertEqual(sb.rows[0]["componentes"]["criticidade"], "MEDIA")
        self.assertEqual(sb.rows[0]["prioridade"], "C")

    def test_data_do_cabecalho_do_comunicado_vale_mais_que_titulo_e_evita_teto_sem_data(self):
        sb = SB()
        sig = SignaisGravidade(atingiu_ou_pode_atingir_curso_dagua=True)
        # título sem data (como "Serra do Salitre/MG"): sem a data do cabeçalho o teto seria BAIXA
        m._gravar_criticidade_m8(sb, "E4", item("Comunicado de Acidente - Serra do Salitre/MG"), "EMP", "processado", "confirmado",
                                 sig_gravidade=sig, score_g=3, hoje=date(2026, 10, 14),
                                 data_ocorrencia="2026-09-30T20:00:00-03:00")
        self.assertEqual(sb.rows[0]["componentes"]["criticidade"], "MEDIA")
        sb2 = SB()
        m._gravar_criticidade_m8(sb2, "E5", item("Comunicado de Acidente - Serra do Salitre/MG"), "EMP", "processado", "confirmado",
                                 sig_gravidade=sig, score_g=3, hoje=date(2026, 10, 14))
        self.assertEqual(sb2.rows[0]["componentes"]["criticidade"], "BAIXA")

    def test_processar_item_grava_campos_estruturados_e_nao_marca_fatos_como_confirmados(self):
        from unittest import mock
        import extractor
        import db_writer
        from test_campos_comunicado import C179
        res = extractor.ResultadoExtracao(texto=C179, metodo_extracao="ocr", qualidade_ocr="boa", paginas_processadas=1,
                                          hash_documento="h", status_processamento="processado")
        it = discovery.ItemInventario(protocolo="179", ano=2026, titulo_fonte="Comunicado de Acidente - Conceição do Pará/MG",
                                      municipio="Conceição do Pará", data_publicada=None, url_detalhe="https://x", hash_linha="h")
        sb = SB()
        with mock.patch.object(extractor, "extrair", lambda url, acessador=None: res), \
             mock.patch.object(m.novidades, "evento_existente", return_value=None), \
             mock.patch.multiple(db_writer, buscar_regra_evento=mock.DEFAULT, upsert_evento=mock.DEFAULT, upsert_m8_detalhe=mock.DEFAULT,
                                 gravar_score=mock.DEFAULT, gravar_documento=mock.DEFAULT, gravar_evidencias_campo=mock.DEFAULT,
                                 gravar_marco_timeline=mock.DEFAULT, buscar_antecedentes_m8=mock.DEFAULT,
                                 gravar_eventos_relacionados=mock.DEFAULT, gravar_checklist_editorial=mock.DEFAULT,
                                 gravar_job_enriquecimento=mock.DEFAULT) as dbm:
            dbm["buscar_regra_evento"].return_value = None
            dbm["upsert_evento"].return_value = ("EV", True)
            dbm["gravar_evidencias_campo"].return_value = []
            dbm["buscar_antecedentes_m8"].return_value = []
            m.processar_item(sb, "EXE", "SRC", it, empresa_id="EMP", config_carteira={"nome": "Carteira de teste", "url_base": "https://meioambiente.mg.gov.br/comunicados-de-acidentes-ambientais-2026", "url_secundaria": None, "bandas": {"A": 80, "B": 60, "C": 40}, "criterios": {}, "pesos": []})
            detalhe = dbm["upsert_m8_detalhe"].call_args.args[4]
            self.assertEqual(dbm["upsert_evento"].call_args_list[0].kwargs["fonte_id"], "SRC")
        self.assertEqual(detalhe["modalidade"], "Instalaçao industrial")
        self.assertEqual(detalhe["data_hora_ocorrencia"], "2026-08-29T16:30:00-03:00")
        self.assertEqual(detalhe["produto"], "Rejeito mineral aurífero")
        self.assertIn("vazamento de rejeito", detalhe["descricao_literal"])
        for proibido in ("atingiu_curso_agua", "vitimas", "evacuacao", "bloqueio_via", "saiu_limite_operacao"):
            self.assertNotIn(proibido, detalhe)
        # a data do cabeçalho (29/08) alimentou a régua: ocorrência de 46 dias antes de 14/10 => fora dos 30 dias de ALTA, dentro dos 90 de MEDIA
        self.assertEqual(sb.rows[-1]["versao_score"], "CRIT-V1.4")

    def test_processar_item_no_teto_nao_grava_nada_e_devolve_adiado(self):
        import extractor
        orig = extractor.extrair
        extractor.extrair = lambda url, acessador=None: extractor.ResultadoExtracao(
            texto="", metodo_extracao="nativo", qualidade_ocr=None, paginas_processadas=0, hash_documento="",
            status_processamento="falha_extracao", motivo_falha="limite:limite de 200 requisições por rodada")
        class SBQuebra:
            def table(self, n): raise AssertionError("nada pode ser gravado quando o teto de requisições acaba")
        try:
            r = m.processar_item(SBQuebra(), "EXEC", "SRC", item("Comunicado 05/10/2026"), empresa_id="EMP", acessador=object())
        finally:
            extractor.extrair = orig
        self.assertEqual(r["acao"], "adiado_por_limite")

    def test_fato_confirmado_por_revisao_humana_deixa_de_ser_provisorio_e_sem_revisao_continua_provisorio(self):
        import db_writer
        sig = SignaisGravidade(atingiu_ou_pode_atingir_curso_dagua=True)
        orig = db_writer.revisoes_confirmadas
        try:
            db_writer.revisoes_confirmadas = lambda sb, event_id: {}
            sb0 = SB()
            m._gravar_criticidade_m8(sb0, "E9", item("Comunicado 05/10/2026"), "EMP", "processado", "confirmado",
                                     sig_gravidade=sig, score_g=3, hoje=date(2026, 10, 14))
            self.assertTrue(sb0.rows[0]["componentes"]["provisoria"])
            db_writer.revisoes_confirmadas = lambda sb, event_id: {"atingiu_curso_agua": True}
            sb1 = SB()
            m._gravar_criticidade_m8(sb1, "E9", item("Comunicado 05/10/2026"), "EMP", "processado", "confirmado",
                                     sig_gravidade=sig, score_g=3, hoje=date(2026, 10, 14))
            comp = sb1.rows[0]["componentes"]
            self.assertFalse(comp["provisoria"])
            self.assertIn("impacto_ambiental_confirmado", comp["motivos"])
        finally:
            db_writer.revisoes_confirmadas = orig

    def test_revisoes_confirmadas_usa_a_decisao_mais_recente_por_campo_e_ignora_campo_desconhecido(self):
        import db_writer
        class Q:
            def __init__(s, l): s.l = l
            def select(s, *a): return s
            def eq(s, *a): return s
            def order(s, *a): return s
            def execute(s):
                class R: pass
                r = R(); r.data = s.l; return r
        class Banco:
            def table(s, n): return Q([
                {"campo": "atingiu_curso_agua", "decisao": "confirmado", "created_at": "1"},
                {"campo": "vitimas", "decisao": "confirmado", "created_at": "1"},
                {"campo": "vitimas", "decisao": "manter_pendente", "created_at": "2"},
                {"campo": "qualquer_coisa", "decisao": "confirmado", "created_at": "1"}])
        self.assertEqual(db_writer.revisoes_confirmadas(Banco(), "E"), {"atingiu_curso_agua": True})

    def test_reprocessar_nao_reabre_evento_descartado_nem_apaga_revisao_humana(self):
        import db_writer
        class Q:
            def __init__(s, b, n): s.b, s.n, s.f, s.op, s.p = b, n, {}, "select", None
            def select(s, *a): return s
            def eq(s, k, v): s.f[k] = v; return s
            def limit(s, *a): return s
            def update(s, p): s.op, s.p = "update", p; return s
            def insert(s, p): s.op, s.p = "insert", p; return s
            def execute(s):
                class R: data = []
                r = R()
                if s.n == "events" and s.op == "select": r.data = [dict(s.b.ev)]
                if s.n == "events" and s.op == "update": s.b.ev.update(s.p)
                if s.n == "auditoria_correcoes": s.b.audit.append(s.p)
                return r
        class B:
            ev = {"id": "E1", "id_evento": "semad-m8-160", "status_editorial": "descartado", "revisao_humana": "Revisado", "titulo_fato": "antigo"}
            audit = []
            def table(s, n): return Q(s, n)
        b = B()
        eid, criado = db_writer.upsert_evento(b, "semad-m8-160", {"titulo_fato": "novo", "status_editorial": "em_apuracao",
                                                                   "revisao_humana": "Pendente"}, "X", empresa_id="EMP")
        self.assertFalse(criado)
        self.assertEqual(b.ev["status_editorial"], "descartado")
        self.assertEqual(b.ev["revisao_humana"], "Revisado")
        self.assertEqual(b.ev["titulo_fato"], "novo")
        self.assertEqual({a["campo_alterado"] for a in b.audit}, {"titulo_fato"})

    def test_erro_de_gravacao_nao_derruba_a_coleta(self):
        class Quebrado:
            def table(self, n): raise RuntimeError("banco fora")
        self.assertIsNone(m._gravar_criticidade_m8(Quebrado(), "E3", item("x"), "EMP", "processado", "provavel"))



import db_writer as DBW
FAMILIA = "SCORE-M8-%"

class _QFam:
    def __init__(self, log, tabela): self.log, self.t, self.op = log, tabela, None
    def select(self, v): self.op = ["select", self.t, v, []]; return self
    def update(self, v): self.op = ["update", self.t, v, []]; return self
    def insert(self, v): self.op = ["insert", self.t, v, []]; return self
    def eq(self, c, v): self.op[3].append(("eq", c, v)); return self
    def like(self, c, v): self.op[3].append(("like", c, v)); return self
    def execute(self): self.log.append(self.op); return type("R", (), {"data": [{"id": "S1"}]})()


class _SBFam:
    def __init__(self): self.log = []
    def table(self, t): return _QFam(self.log, t)


class TestScoreSoDesligaASuaFamilia(unittest.TestCase):
    """gravar_score não pode desligar a criticidade (CRIT-*) nem scores editoriais do mesmo evento."""
    def test_desliga_so_a_familia_do_modulo(self):
        sb = _SBFam()
        DBW.gravar_score(sb, "EV", score_bruto=5, prioridade="C", componentes={}, empresa_id="EMP")
        upd = [o for o in sb.log if o[0] == "update" and o[1] == "event_scores"]
        self.assertEqual(len(upd), 1)
        self.assertIn(("like", "versao_score", FAMILIA), upd[0][3])
        self.assertTrue(any(o[0] == "insert" and o[1] == "event_scores" for o in sb.log))


if __name__ == "__main__":
    unittest.main()


class TestRevisaoHumanaGravaScore(unittest.TestCase):
    """22/12/2026: caso com vínculo fraco mas sinal de impacto vai para em_apuracao e precisa de SCORE-M8 vigente
    (antes só gravava a criticidade e a fila mostrava o score vazio). Sem sinal de impacto continua sem score."""

    def _rodar(self, texto):
        from unittest import mock
        import extractor
        res = extractor.ResultadoExtracao(texto=texto, metodo_extracao="nativo", qualidade_ocr=None,
                                          paginas_processadas=1, hash_documento="h", status_processamento="processado")
        dbw = mock.MagicMock()
        dbw.upsert_evento.return_value = ("E1", True)
        dbw.buscar_regra_evento.return_value = None
        dbw.gravar_evidencias_campo.return_value = []
        cfg = {"bandas": {"A": 80, "B": 60, "C": 40}}
        with mock.patch.object(m, "db_writer", dbw), \
             mock.patch.object(m.extractor, "extrair", return_value=res), \
             mock.patch.object(m.novidades, "evento_existente", return_value=None), \
             mock.patch.object(m, "_gravar_criticidade_m8"), mock.patch.object(m, "_retirar_novo_da_fila"):
            r = m.processar_item(None, "X", "S", item("Comunicado 05/10/2026"), empresa_id="EMP", config_carteira=cfg)
        return r, dbw

    def test_impacto_sem_vinculo_grava_score_nao_selecionavel(self):
        r, dbw = self._rodar("Vazamento de óleo atingiu o córrego próximo. Produto perigoso fora da contenção.")
        self.assertEqual(r["acao"], "revisao_humana")
        dbw.gravar_score.assert_called_once()
        kw = dbw.gravar_score.call_args.kwargs
        self.assertGreater(kw["score_bruto"], 0)
        self.assertIsNotNone(kw["score_normalizado"])
        self.assertFalse(kw["componentes"]["elegibilidade_fila_editorial"]["selecionavel"])

    def test_sem_impacto_continua_sem_score(self):
        r, dbw = self._rodar("Comunicado administrativo sem qualquer ocorrência relevante.")
        self.assertEqual(r["acao"], "descartado")
        dbw.gravar_score.assert_not_called()
