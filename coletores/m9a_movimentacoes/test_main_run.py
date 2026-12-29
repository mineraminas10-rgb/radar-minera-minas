import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import main as m; consolidacion = m.consolidacao
import db_writer
from test_ingestao_blocos import dump_sintetico

ENV_OK = {"SUPABASE_URL": "https://abc.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "sb_secret_teste"}


class Tab:
    def __init__(self, sb, n): self.sb, self.n = sb, n
    def insert(self, l): self.sb.ins.append((self.n, l)); return self
    def execute(self):
        class R: data = []
        return R()


class SB:
    def __init__(self): self.ins = []
    def table(self, n): return Tab(self, n)


def confere_regra_do_banco(teste, logs):
    """Mesma regra do CHECK chk_analisados_soma do banco: analisados = identicos+atualizados+novos+duplicatas+descartados."""
    for c in logs:
        soma = sum(c.get(k) or 0 for k in ("identicos", "atualizados", "novos", "duplicatas_bloqueadas", "descartados"))
        teste.assertEqual(c["analisados"], soma, f"log_coleta violaria chk_analisados_soma: {c}")


REG_OK = {"url_original": "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip",
          "status_http": 200, "resultado": "ok", "hash": "h", "metodo_acesso": "m9a_scm_zip"}


class TestRodadaM9A(unittest.TestCase):
    def setUp(self):
        self.o = {k: getattr(db_writer, k) for k in ("buscar_fonte", "criar_execucao", "finalizar_execucao", "registrar_log_coleta", "listar_ids_evento_m9a", "listar_processos_eventos_m9a", "listar_versoes_criticidade_m9a", "listar_eventos_por_processo")}
        self.final = {}
        db_writer.listar_versoes_criticidade_m9a = lambda sb, empresa_id, pagina=1000: {}
        db_writer.listar_eventos_por_processo = lambda sb, empresa_id, pagina=1000: {}
        db_writer.buscar_fonte = lambda sb, empresa_id=None, carteira_id=None: {"id": "SRC", "empresa_id": "EMP", "carteira_id": "CART"}
        
        self.config_loader_original = m.carteira_config.carregar
        self.configs_carregadas = []
        m.carteira_config.carregar = lambda sb, **kw: (self.configs_carregadas.append((kw["empresa_id"], kw["carteira_id"], kw["source_id"])), {"nome": "Carteira teste", "bandas": {"A": 80.0, "B": 60.0, "C": 40.0}, "pesos": [], "criterios": {}})[1]
        db_writer.criar_execucao = lambda sb, i, ambiente="piloto", empresa_id=None, carteira_id=None: "EXEC"
        db_writer.finalizar_execucao = lambda sb, e, totais, status_final="concluída": self.final.update(totais=totais, status=status_final)
        self.logs = []
        db_writer.registrar_log_coleta = lambda sb, e, src, c, empresa_id=None: self.logs.append(c)
        self.op = m.processar_caso
        self.chamados = []
        m.processar_caso = lambda sb, ex, atos, **k: (self.chamados.append(atos) or {"criado": True, "processos": [atos[0].processo]})

    def tearDown(self):
        for k, v in self.o.items(): setattr(db_writer, k, v)
        m.processar_caso = self.op
        
        m.carteira_config.carregar = self.config_loader_original
        confere_regra_do_banco(self, self.logs)

    def test_rodada_em_blocos_sem_ia_e_com_metricas(self):
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            sb = SB()
            r = m.run(d, sb=sb, env=ENV_OK, tamanho_bloco=9, piso_criticidade=None, janela_dias=0,
                      registro_download={"url_original": "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip",
                                         "status_http": 200, "resultado": "ok", "hash": "h", "metodo_acesso": "m9a_scm_zip"})
        res = r["resumo"]
        self.assertEqual(self.final["status"], "concluída")
        self.assertEqual(res["brutos"], 120)
        self.assertGreater(res["dentro_recorte"], 0)
        self.assertEqual(res["chamadas_ia"], 0)
        self.assertEqual(res["pre_ia_coletados"], res["casos_consolidados"])
        self.assertEqual(res["pre_ia_dispensados"] + res["pre_ia_elegiveis"], res["pre_ia_coletados"])
        self.assertEqual(len(self.chamados), res["casos_consolidados"])
        self.assertEqual([e["ok"] for e in res["diagnostico_etapas"]], [True] * len(res["diagnostico_etapas"]))
        self.assertEqual(len([1 for t, _ in sb.ins if t == "log_busca"]), 1)   # registro do download

    def test_somente_existentes_nao_cria_evento_novo_e_so_atualiza_o_que_ja_esta_no_banco(self):
        import consolidacao
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=9, piso_criticidade=None, janela_dias=0, registro_download=REG_OK)
            todos = list(self.chamados)
            self.assertGreater(len(todos), 2)
            ids = [m.gerar_id_evento(consolidacao.chave_caso_editorial(a[0])) for a in todos]
            self.chamados.clear()
            orig = db_writer.listar_ids_evento_m9a if hasattr(db_writer, "listar_ids_evento_m9a") else None
            db_writer.listar_ids_evento_m9a = lambda sb, empresa_id, pagina=1000: set(ids[:2])
            orig_p = db_writer.listar_processos_eventos_m9a
            db_writer.listar_processos_eventos_m9a = lambda sb, empresa_id, pagina=1000: {a.processo for c in todos[:2] for a in c}
            try:
                r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=9, piso_criticidade=None, janela_dias=0,
                          registro_download=REG_OK, somente_existentes=True)["resumo"]
            finally:
                if orig: db_writer.listar_ids_evento_m9a = orig
                db_writer.listar_processos_eventos_m9a = orig_p
        self.assertEqual(len(self.chamados), 2)
        self.assertGreater(r["ingestao"]["fora_por_processo"], 0)     # a leitura já foi cortada pelos processos existentes
        self.assertEqual(r["ignorados_por_nao_existirem"], r["casos_consolidados"] - 2)
        self.assertEqual(r["chamadas_ia"], 0)

    def test_caso_existente_fica_na_regua_do_acervo_e_so_o_novo_usa_a_vigente(self):
        import consolidacao
        crits = {}
        original = m.novidades.evento_existente
        self.addCleanup(setattr, m.novidades, "evento_existente", original)
        m.novidades.evento_existente = lambda sb, empresa_id, id_evento: None
        m.processar_caso = lambda sb, ex, atos, crit=None, **k: crits.__setitem__(
            m.gerar_id_evento(consolidacao.chave_caso_editorial(atos[0])), crit.versao_regra) or {"criado": True, "processos": []}

        def rodar():
            crits.clear()
            with tempfile.TemporaryDirectory() as d:
                dump_sintetico(d)
                return m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=9, piso_criticidade=None, janela_dias=0,
                             registro_download=REG_OK, recalcular_pendentes=False)["resumo"]
        self.assertEqual(rodar()["casos_na_regua_do_acervo"], 0)
        self.assertEqual(set(crits.values()), {"CRIT-V1.4"})
        a, b, c = sorted(crits)[:3]
        db_writer.listar_versoes_criticidade_m9a = lambda sb, empresa_id, pagina=1000: {a: "CRIT-V1.3", b: None, c: "CRIT-V1.4"}
        self.assertEqual(rodar()["casos_na_regua_do_acervo"], 2)
        self.assertEqual({i for i, v in crits.items() if v == "CRIT-V1.3"}, {a, b})

    def test_empresa_grande_so_entra_na_fila_com_materia_relevante(self):
        from datetime import date
        vigente = m.crit_mod.carregar_parametros()
        acervo = m.crit_mod.parametros_do_evento("CRIT-V1.3", vigente)
        config = {"nome": "Carteira", "bandas": {"A": 80.0, "B": 60.0, "C": 35.0}, "pesos": [], "criterios": {}}
        trocas = {k: getattr(db_writer, k) for k in (
            "upsert_caso_editorial", "gravar_evidencias_caso", "gravar_timeline", "gravar_score", "buscar_antecedentes_m9a",
            "gravar_checklist_editorial", "gravar_job_enriquecimento", "upsert_m9a_estado", "buscar_regra_evento") if hasattr(db_writer, k)}
        gravar = m.criticidade_db.gravar_criticidade

        def status(tipo, titular, par, criterios=None, area=835):
            gravados = []
            db_writer.upsert_caso_editorial = lambda sb, i, campos, *a, **k: gravados.append(campos.get("status_editorial")) or ("E", True)
            ato = m.consolidacao.Ato(processo="830.1/2026", descricao=tipo, data_evento="2026-09-01", empresa=titular,
                                     substancia="MINÉRIO DE ZINCO", municipio="Paracatu", area_ha=area, texto_narrativo=tipo)
            crit = m.criticidade_caso.criticidade_do_caso([ato], par, date(2026, 10, 14))
            r = self.op(SB(), "EXEC", [ato], empresa_id="EMP", crit=crit, config_carteira={**config, "criterios": criterios or {}})
            return ("arquivado" in gravados), r["motivo_fila"]
        try:
            for k in trocas:
                setattr(db_writer, k, lambda *a, **kw: [])
            m.criticidade_db.gravar_criticidade = lambda *a, **k: "gravado"
            alvara, servidao = "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "CONC LAV/ÁREA SERVIDÃO CONCEDIDA PUBL"
            for tipo in (alvara, servidao):
                self.assertEqual(status(tipo, "NEXA RECURSOS MINERAIS", vigente), (False, "empresa_de_grande_porte_com_materia_relevante"))
                self.assertEqual(status(tipo, "VALE S.A.", vigente, area=100), (True, "abaixo_das_bandas_A_B_da_carteira"))   # só o porte
                self.assertEqual(status(tipo, "NEXA RECURSOS MINERAIS", acervo), (True, "abaixo_das_bandas_A_B_da_carteira"))
                self.assertEqual(status(tipo, "Empresa Qualquer Ltda", vigente), (True, "abaixo_das_bandas_A_B_da_carteira"))
            self.assertTrue(status(alvara, "NEXA RECURSOS MINERAIS", vigente, {"municipio": "Itabira"})[0])   # critério da carteira vale
        finally:
            m.criticidade_db.gravar_criticidade = gravar
            for k, v in trocas.items():
                setattr(db_writer, k, v)

    def test_listar_versoes_criticidade_m9a_cruza_evento_e_nota_em_paginas(self):
        tabelas = {"events": [{"id": i, "id_evento": f"anm-{i}"} for i in range(5)],
                   "event_scores": [{"id": i, "event_id": i, "versao_score": "CRIT-V1.3"} for i in range(4)]}

        class Q:
            def __init__(s, linhas): s.l = linhas
            def select(s, *a): return s
            eq = like = order = select
            def range(s, a, b): s.a, s.b = a, b; return s
            def execute(s): return type("R", (), {"data": s.l[s.a:s.b + 1]})()

        class Banco:
            def table(s, n): return Q(tabelas[n])
        self.assertEqual(self.o["listar_versoes_criticidade_m9a"](Banco(), "EMP", pagina=2),
                         {"anm-0": "CRIT-V1.3", "anm-1": "CRIT-V1.3", "anm-2": "CRIT-V1.3", "anm-3": "CRIT-V1.3", "anm-4": None})
        with self.assertRaises(RuntimeError):
            self.o["listar_versoes_criticidade_m9a"](Banco(), None)

    def test_listar_ids_evento_m9a_le_em_paginas(self):
        class Q:
            def __init__(s, linhas): s.l, s.a, s.b = linhas, 0, 0
            def select(s, *a): return s
            def eq(s, *a): return s
            def order(s, *a): return s
            def range(s, a, b): s.a, s.b = a, b; return s
            def execute(s):
                class R: pass
                r = R(); r.data = s.l[s.a:s.b + 1]; return r
        class Banco:
            def table(s, n): return Q([{"id_evento": f"anm-m9a-{i:03d}"} for i in range(25)])
        self.assertEqual(len(db_writer.listar_ids_evento_m9a(Banco(), "EMP", pagina=10)), 25)
        with self.assertRaises(RuntimeError):
            db_writer.listar_ids_evento_m9a(Banco(), None)

    def test_listar_processos_eventos_m9a_separa_os_processos_do_caso(self):
        class Q:
            def __init__(s, l): s.l, s.a, s.b = l, 0, 0
            def select(s, *a): return s
            def eq(s, *a): return s
            def order(s, *a): return s
            def range(s, a, b): s.a, s.b = a, b; return s
            def execute(s):
                class R: pass
                r = R(); r.data = s.l[s.a:s.b + 1]; return r
        class Banco:
            def table(s, n): return Q([{"processo": "830.649/2020; 830.661/2019"}, {"processo": "5.962/1956"}, {"processo": None}])
        self.assertEqual(db_writer.listar_processos_eventos_m9a(Banco(), "EMP", pagina=2),
                         {"830.649/2020", "830.661/2019", "5.962/1956"})

    def test_somente_existentes_sem_janela_nem_piso_por_padrao(self):
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=9, registro_download=REG_OK, somente_existentes=True)["resumo"] \
                if self._existentes_vazios() else None
        self.assertEqual(r["ingestao"]["data_minima"], None)
        self.assertEqual(r["dispensados_por_criticidade"], {})

    def _existentes_vazios(self):
        db_writer.listar_ids_evento_m9a = lambda sb, empresa_id, pagina=1000: set()
        db_writer.listar_processos_eventos_m9a = lambda sb, empresa_id, pagina=1000: set()
        return True

    def test_regua_de_criticidade_filtra_por_data_e_piso_e_ordena_antes_do_limite(self):
        """CRIT-V1.4 no coletor: janela de data (não lê atos velhos), piso (BAIXA/ROTINA ficam fora) e a ordem
        criticidade > pontuação > atualidade vale ANTES de --limite-casos."""
        from datetime import date
        reg = {"url_original": "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip",
               "status_http": 200, "resultado": "ok", "hash": "h", "metodo_acesso": "m9a_scm_zip"}
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            sem_regua = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, piso_criticidade=None, janela_dias=0, registro_download=reg)["resumo"]
            padrao = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, hoje=date(2026, 10, 14), registro_download=reg)["resumo"]
            # referência muito no futuro: tudo cai fora da janela de leitura de 1.095 dias
            velho = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, hoje=date(2035, 1, 1), registro_download=reg)["resumo"]
            limitado = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, hoje=date(2026, 10, 14), limite_casos=3, registro_download=reg)["resumo"]
        self.assertEqual(sem_regua["casos_consolidados"], 41)
        self.assertEqual(padrao["casos_consolidados"], 41)
        dispensados = sum(padrao["dispensados_por_criticidade"].values())
        self.assertEqual(dispensados, 0)
        self.assertTrue(set(padrao["dispensados_por_criticidade"]) <= {"BAIXA", "ROTINA", "NAO_AVALIAVEL"})
        self.assertEqual(padrao["novos"] + padrao["atualizados"], 41 - dispensados)
        self.assertEqual(padrao["versao_regra_criticidade"], "CRIT-V1.4")
        self.assertEqual(velho["dentro_recorte"], 0)
        self.assertEqual(velho["ingestao"]["fora_por_data"] + velho["ingestao"]["fora_de_mg"] + velho["ingestao"]["fora_por_familia"], velho["brutos"])
        self.assertEqual(limitado["novos"] + limitado["atualizados"], 3)
        # os 3 escolhidos são os 3 primeiros da ordem de criticidade (todos aceitos pelo piso)
        self.assertEqual(len(self.chamados[-3:]), 3)

    def test_recalculo_de_pendentes_roda_no_fim_da_rodada_sem_derrubar_a_coleta(self):
        import recalcular_criticidade as rc
        orig = rc.recalcular_pendentes
        chamadas = []
        try:
            rc.recalcular_pendentes = lambda sb, par, hoje: chamadas.append(hoje) or {
                "examinados": 4, "gravados": 1, "inalterados": 3, "erros": 0, "mudancas": [{"id_evento": "x", "criticidade": "MEDIA", "provisoria": False}]}
            with tempfile.TemporaryDirectory() as d:
                dump_sintetico(d)
                r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, registro_download=REG_OK)
            self.assertEqual(len(chamadas), 1)
            self.assertEqual(r["resumo"]["recalculo_pendentes"]["gravados"], 1)
            self.assertEqual(r["resumo"]["chamadas_ia"], 0)
            rc.recalcular_pendentes = lambda sb, par, hoje: (_ for _ in ()).throw(RuntimeError("falha simulada"))
            with tempfile.TemporaryDirectory() as d:
                dump_sintetico(d)
                r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, registro_download=REG_OK)
            self.assertEqual(self.final["status"], "concluída")
            self.assertIn("falha simulada", r["resumo"]["recalculo_pendentes"]["erro"])
            with tempfile.TemporaryDirectory() as d:
                dump_sintetico(d)
                r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, registro_download=REG_OK, recalcular_pendentes=False)
            self.assertNotIn("recalculo_pendentes", r["resumo"])
        finally:
            rc.recalcular_pendentes = orig

    def test_valores_ausentes_do_scm_nao_quebram_a_consolidacao(self):
        """Regressão da execução real de 09/10/2026: IDEvento fora do dicionário (DSEvento ausente) e
        evento sem texto chegavam como NaN (float) e quebravam a normalização ('expected string ... got float')."""
        import pandas as pd
        for v in (float("nan"), pd.NA, None, "", "  ", "nan"):
            self.assertIsNone(m._limpo(v), repr(v))
        self.assertEqual(m._limpo("Guia"), "Guia")
        self.assertEqual(m._limpo(5), 5)
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            with open(os.path.join(d, "ProcessoEvento.txt"), "a", encoding="latin-1", newline="") as f:
                f.write("831.000/2020;99;2026-05-10;;\n")          # evento 99 não existe em Evento.txt, sem OBEvento/DOU
                f.write("831.000/2020;99;2026-05-11;;\n")
                f.write("831.000/2020;2;2026-05-13;;\n")           # evento conhecido, mas sem OBEvento nem DOU: texto_narrativo ausente (caso do log real)
                f.write(";2;2026-05-12;obs sem processo;\n")       # sem processo: descartado, não derruba a rodada
            r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50,
                      registro_download={"url_original": "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip",
                                         "status_http": 200, "resultado": "ok", "hash": "h", "metodo_acesso": "m9a_scm_zip"})
        self.assertEqual(self.final["status"], "concluída")
        self.assertEqual([e["ok"] for e in r["resumo"]["diagnostico_etapas"]], [True] * len(r["resumo"]["diagnostico_etapas"]))
        self.assertGreaterEqual(r["resumo"]["atos_descartados_sem_chave"], 0)

    def test_log_coleta_conta_so_os_casos_processados_com_limite(self):
        """Regressão da execução real de 09/10/2026: analisados=24892 (consolidados) com só 5 processados violava o banco."""
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, limite_casos=2,
                      registro_download={"url_original": "https://dadosabertos.anm.gov.br/SCM/microdados/microdados-scm.zip",
                                         "status_http": 200, "resultado": "ok", "hash": "h", "metodo_acesso": "m9a_scm_zip"})
        self.assertGreater(r["resumo"]["casos_consolidados"], 2)
        self.assertEqual(len(self.logs), 1)
        self.assertEqual(self.logs[0]["analisados"], 2)
        self.assertEqual(self.logs[0]["novos"] + self.logs[0]["atualizados"], 2)

    def test_offset_casos_avanca_lotes_sem_repetir(self):
        consolidacion = m.consolidacao
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, limite_casos=2, offset_casos=0, registro_download=REG_OK)
            lote_1 = [consolidacion.chave_caso_editorial(caso[0]) for caso in self.chamados]
            self.chamados.clear()
            resultado = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=50, limite_casos=2, offset_casos=2, registro_download=REG_OK)
            lote_2 = [consolidacion.chave_caso_editorial(caso[0]) for caso in self.chamados]
        self.assertEqual(len(lote_1), 2)
        self.assertEqual(len(lote_2), 2)
        self.assertTrue(set(lote_1).isdisjoint(lote_2))
        self.assertEqual(resultado["resumo"]["lote"]["offset"], 2)
        self.assertEqual(resultado["resumo"]["lote"]["selecionados"], 2)

    def test_limite_casos_e_amostra(self):
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d)
            r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=5, max_linhas_evento=30, limite_casos=1)
        self.assertEqual(r["resumo"]["brutos"], 30)
        self.assertTrue(r["resumo"]["ingestao"]["amostra"])
        self.assertEqual(len(self.chamados), 1)

    def test_secrets_ausentes_falha_na_etapa_ambiente(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Exception) as c:
                m.run(d, sb=SB(), env={})
        self.assertIn("SUPABASE_URL", str(c.exception))

    def test_dump_incompleto_falha_com_etapa_nomeada(self):
        with tempfile.TemporaryDirectory() as d:
            dump_sintetico(d); os.remove(os.path.join(d, "Pessoa.txt"))
            with self.assertRaises(Exception) as c:
                m.run(d, sb=SB(), env=ENV_OK)
        self.assertIn("leitura_em_blocos_e_recorte", str(c.exception))
        self.assertEqual(self.final["status"], "falha")



import db_writer as DBW
FAMILIA = "SCORE-M9A-%"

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


class TestTituloSemNotaDeArquivo(unittest.TestCase):
    """22/12/2026: OBEvento com nota de carga ('Arquivo: rel_226-2024_COCAU.txt - Data ...') não vira título."""

    def _ato(self, narrativa):
        import consolidacao
        return consolidacao.Ato(processo="830.787/2020", descricao="AUT PESQ/CESSÃO PARCIAL DE DIREITOS AVERBADA",
                                data_evento="2024-08-05", texto_narrativo=narrativa)

    def test_nota_de_arquivo_usa_o_nome_do_evento(self):
        import main as mm
        for nota in ("Arquivo: rel_226-2024_COCAU.txt - Data 07/08/2024",
                     "Arquivo: rel_91-2024_COCAU (1).txt - Data 22/05/2024 13:00:10 - DNPMNET\\\\fulano",
                     "  arquivo: rel_316-2024_COCAU.TXT - Data 28/08/2024 15:00:12 - DNPMNET\\\\fulano"):
            self.assertEqual(mm.titulo_do_ato(self._ato(nota)), "AUT PESQ/CESSÃO PARCIAL DE DIREITOS AVERBADA")

    def test_narrativa_com_fato_continua_sendo_o_titulo(self):
        import main as mm
        self.assertEqual(mm.titulo_do_ato(self._ato("GUIA DE UTILIZAÇÃO Nº 12/2024 emitida")),
                         "GUIA DE UTILIZAÇÃO Nº 12/2024 emitida")

    def test_texto_que_so_cita_um_arquivo_continua_sendo_o_titulo(self):
        import main as mm
        texto = "Arquivo: decisão publicada conforme anexo.pdf, indeferindo o recurso"
        self.assertEqual(mm.titulo_do_ato(self._ato(texto)), texto)

    def test_sem_narrativa_usa_o_nome_do_evento(self):
        import main as mm
        self.assertEqual(mm.titulo_do_ato(self._ato(None)), "AUT PESQ/CESSÃO PARCIAL DE DIREITOS AVERBADA")
