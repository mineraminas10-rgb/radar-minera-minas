"""Rodada completa do M8 com banco e HTTP falsos: etapas, barreiras, deduplicação, sem IA."""
import os, sys, unittest
from datetime import date
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))
import main as m
import extractor
import db_writer

LISTA = "https://meioambiente.mg.gov.br/comunicados-de-acidentes-ambientais-2026"
PAGINA = ("<html><body><h1>Comunicado 179/2026</h1><p>" + "Vazamento de rejeito em barragem de mineração no município de Itabira, "
          "atingindo curso d'água. Empresa informou medidas de contenção. " * 5 + "</p></body></html>")
def cartao(protocolo, href, municipio="Itabira", data="01/10/2026", id_arq="1", ano="2026"):
    """Cartão no formato REAL da página da SEMAD (Liferay): protocolo no nome da imagem, município/data no título."""
    titulo = f"Comunicado de Acidente - {municipio}/MG - {data}"
    return (f'<dd class=" card-page-item card-page-item-asset " data-qa-id="row" data-title="{titulo}">'
            f'<input type="checkbox" value="{id_arq}"><img alt="" src="./pagina_files/Emergência ambiental {protocolo}_{ano}.png">'
            f'<a class="card-title" href="{href}" title="{titulo}">{titulo}</a></dd>')


HTML_LISTA = ("<dl>" + cartao("179", "/comunicados/179-2026", "Itabira", "01/10/2026", "11")
              + cartao("180", "/comunicados/180-2026", "Mariana", "02/10/2026", "12")
              + '<dd class="x"><a href="/x">cabecalho sem protocolo</a></dd></dl>')
ENV_OK = {"SUPABASE_URL": "https://abc.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "sb_secret_teste"}


class Resp:
    def __init__(self, status=200, body="", ctype="text/html; charset=utf-8", url=None):
        self.status_code, self.content, self.text = status, body.encode(), body
        self.headers = {"Content-Type": ctype}; self.url = url; self.request = None


class Sessao:
    def __init__(self, mapa):
        self.mapa, self.chamadas = mapa, []
    def get(self, url, **kw):
        self.chamadas.append(url)
        r = self.mapa[url]
        r.url = r.url or url
        return r


class Tab:
    def __init__(self, sb, nome): self.sb, self.nome, self.dados, self.filtros = sb, nome, None, []
    def select(self, *a, **k): return self
    def eq(self, c, v): self.filtros.append((c, v)); return self
    def insert(self, linha): self.sb.inseridos.append((self.nome, linha)); self.dados = [linha]; return self
    def execute(self):
        class R: pass
        r = R(); r.data = [x for x in self.sb.tabelas.get(self.nome, []) if all(x.get(c) == v for c, v in self.filtros)]; return r


class SB:
    def __init__(self, tabelas=None): self.tabelas, self.inseridos = tabelas or {}, []
    def table(self, nome): return Tab(self, nome)


class TestIsolamentoM8(unittest.TestCase):
    def test_processados_de_outra_empresa_nao_dispensam_a_coleta(self):
        sb = SB({"m8_acidentes_detalhe": [
            {"protocolo_semad": "179", "ano": 2026, "status_processamento": "processado", "hash_documento": "h", "empresa_id": "A"}]})
        self.assertEqual(m.carregar_processados(sb, "A"), {("179", 2026)} if "processado" in m.PROCESSADOS_FINAIS else set())
        self.assertEqual(m.carregar_processados(sb, "B"), set())

    def test_escrita_exige_empresa(self):
        with self.assertRaises(RuntimeError):
            db_writer.upsert_m8_detalhe(SB(), "ev", "179", 2026, {}, empresa_id=None)
        with self.assertRaises(RuntimeError):
            db_writer.buscar_evento_por_id_evento(SB(), "M8-179-2026", None)
        with self.assertRaises(RuntimeError):
            db_writer.criar_execucao(SB(), "X", empresa_id="A", carteira_id=None)


def confere_regra_do_banco(teste, logs):
    """Mesma regra do CHECK chk_analisados_soma do banco: analisados = identicos+atualizados+novos+duplicatas+descartados."""
    for c in logs:
        soma = sum(c.get(k) or 0 for k in ("identicos", "atualizados", "novos", "duplicatas_bloqueadas", "descartados"))
        teste.assertEqual(c["analisados"], soma, f"log_coleta violaria chk_analisados_soma: {c}")


class TestRodadaM8(unittest.TestCase):
    def setUp(self):
        self.orig = {k: getattr(db_writer, k) for k in ("buscar_fonte", "criar_execucao", "finalizar_execucao", "registrar_log_coleta")}
        self.final = {}
        # run() carrega as regras da carteira depois de resolver a fonte.
        # Este teste usa um Supabase falso sem tabelas de configuração; injete
        # uma carteira explícita para isolar o fluxo e preservar a validação
        # fail-closed nos testes próprios de escopo/configuração.
        self.orig_carteira = m.carteira_config.carregar
        m.carteira_config.carregar = lambda sb, **kwargs: {
            "nome": "Carteira de teste",
            "url_base": LISTA,
            "url_secundaria": None,
            "bandas": {"A": 80, "B": 60, "C": 40},
            "criterios": {},
            "pesos": [],
        }
        db_writer.buscar_fonte = lambda sb, empresa_id=None, carteira_id=None: {"id": "SRC", "empresa_id": "EMP", "carteira_id": "CART"}
        db_writer.criar_execucao = lambda sb, idexec, ambiente="piloto", empresa_id=None, carteira_id=None: "EXEC"
        db_writer.finalizar_execucao = lambda sb, eid, totais, status_final="concluída": self.final.update(totais=totais, status=status_final)
        self.logs = []
        db_writer.registrar_log_coleta = lambda sb, e, src, c, empresa_id=None: self.logs.append(c)
        self.orig_proc = m.processar_item
        self.ia = 0
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            r = extractor.extrair(item.url_detalhe, acessador=acessador)
            return {"protocolo": item.protocolo, "acao": r.status_processamento == "falha_extracao" and "falha_extracao" or "processado",
                    "faixa": "provavel", "criado": True}
        m.processar_item = proc

    def tearDown(self):
        for k, v in self.orig.items(): setattr(db_writer, k, v)
        m.processar_item = self.orig_proc
        m.carteira_config.carregar = self.orig_carteira
        confere_regra_do_banco(self, self.logs)

    def test_contagens_do_log_respeitam_a_regra_do_banco_com_erros_e_descartados(self):
        resumo = {"brutos": 50, "identicos": 7, "erros": 3}
        resultados = [{"acao": "processado", "criado": True}, {"acao": "processado", "criado": False},
                      {"acao": "descartado", "criado": True}, {"acao": "falha_extracao", "criado": True},
                      {"acao": "erro", "erro": "x"}, {"acao": "processado", "criado": True}]
        c = m.contagens_log_coleta(resumo, resultados, 6)
        self.assertEqual((c["novos"], c["atualizados"], c["descartados"], c["identicos"], c["erros"]), (2, 1, 1, 7, 3))
        confere_regra_do_banco(self, [c])

    def rodar(self, mapa, sb=None, **kw):
        s = Sessao(mapa); sb = sb or SB()
        # Data fixa: sem ela a página anual lida mudaria com o relógio (2027 em diante) e os testes quebrariam.
        kw.setdefault("hoje", date(2026, 10, 14))
        try:
            out = m.run(sb=sb, sessao_http=s, env=kw.pop("env", ENV_OK), **kw)
            return out, s, sb, None
        except Exception as e:
            return None, s, sb, e

    def test_fluxo_feliz_links_relativos_e_sem_ia(self):
        mapa = {LISTA: Resp(body=HTML_LISTA),
                "https://meioambiente.mg.gov.br/comunicados/179-2026": Resp(body=PAGINA),
                "https://meioambiente.mg.gov.br/comunicados/180-2026": Resp(body=PAGINA)}
        out, s, sb, err = self.rodar(mapa)
        self.assertIsNone(err)
        self.assertEqual(out["resumo"]["brutos"], 2)
        self.assertEqual(out["resumo"]["processados"], 2)
        self.assertEqual(s.chamadas[0], LISTA)
        self.assertEqual(out["resumo"]["chamadas_ia"], 0)
        self.assertEqual(self.final["status"], "concluída")
        logs = [l for t, l in sb.inseridos if t == "log_busca"]
        self.assertEqual(len(logs), 3)
        self.assertTrue(all(l["parametros"]["registro"]["resultado"] == "ok" for l in logs))
        self.assertEqual(out["resumo"]["pre_ia_elegiveis"], 2)

    def test_teto_de_requisicoes_para_a_rodada_sem_marcar_falha(self):
        """Regressão da rodada real: 153 comunicados viraram 'falha_extracao' só porque o teto de 200 requisições acabou."""
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            if item.protocolo == "180":
                return {"protocolo": item.protocolo, "acao": "adiado_por_limite", "motivo": "limite:limite de 200 requisições por rodada", "criado": False}
            return {"protocolo": item.protocolo, "acao": "processado", "faixa": "provavel", "criado": True}
        m.processar_item = proc
        mapa = {LISTA: Resp(body=HTML_LISTA)}
        out, s, sb, err = self.rodar(mapa)
        self.assertIsNone(err)
        self.assertEqual(out["resumo"]["processados"], 1)
        self.assertEqual(out["resumo"]["adiados_por_limite"], 1)
        self.assertEqual(out["resumo"]["erros"], 0)                      # não conta como erro/falha
        self.assertEqual([r["protocolo"] for r in out["resultados"]], ["179"])

    def test_janela_de_dias_nao_abre_comunicado_antigo(self):
        from datetime import date
        abertos = []
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            abertos.append(item.protocolo)
            return {"protocolo": item.protocolo, "acao": "processado", "faixa": "provavel", "criado": True}
        m.processar_item = proc
        # 179 = 01/10/2026 (dentro de 30 dias de 14/10); 180 = 02/10/2026 também; força um antigo
        html = ("<dl>" + cartao("179", "/comunicados/179-2026", "Itabira", "01/10/2026", "11")
                + cartao("180", "/comunicados/180-2026", "Mariana", "02/04/2026", "12") + "</dl>")
        out, s, sb, err = self.rodar({LISTA: Resp(body=html)}, janela_dias=90, hoje=date(2026, 10, 14))
        self.assertIsNone(err)
        self.assertEqual(abertos, ["179"])
        self.assertEqual(out["resumo"]["fora_da_janela"], 1)

    def test_somente_existentes_ignora_comunicado_novo_e_nao_cria_evento(self):
        abertos = []
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            abertos.append(item.protocolo)
            return {"protocolo": item.protocolo, "acao": "processado", "faixa": "provavel", "criado": False}
        m.processar_item = proc
        # só o 179 já existe (com falha de extração); o 180 é novo na lista
        sb = SB({"m8_acidentes_detalhe": [{"protocolo_semad": "179", "ano": 2026, "status_processamento": "falha_extracao",
                                           "url_detalhe": "https://x/view_file/11", "empresa_id": "EMP"}]})
        mapa = {LISTA: Resp(body=HTML_LISTA)}
        out, s, sb, err = self.rodar(mapa, sb=sb, somente_existentes=True)
        self.assertIsNone(err)
        self.assertEqual(abertos, ["179"])
        self.assertEqual(out["resumo"]["ignorados_por_nao_existirem"], 1)
        self.assertEqual(out["resumo"]["novos"], 0)
        self.assertEqual(out["resumo"]["chamadas_ia"], 0)

    def test_somente_protocolos_abre_so_os_pedidos(self):
        """Recálculo pontual (17/12/2026): só os comunicados pedidos são abertos, mesmo com reverificar."""
        abertos = []
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            abertos.append(item.protocolo)
            return {"protocolo": item.protocolo, "acao": "processado", "faixa": "provavel", "criado": False}
        m.processar_item = proc
        out, s, sb, err = self.rodar({LISTA: Resp(body=HTML_LISTA)}, reverificar=True, somente_protocolos=["0180/2026"])
        self.assertIsNone(err)
        self.assertEqual(abertos, ["180"])

    def test_somente_protocolos_acha_cartao_sem_protocolo_pelo_id_do_arquivo(self):
        """Na lista o cartão pode vir como arq<id>; o banco sabe que aquele arquivo é o protocolo pedido."""
        abertos = []
        def proc(sb, execucao_id, source_id, item, empresa_id=None, acessador=None, config_carteira=None, refazer=False):
            abertos.append(item.protocolo)
            return {"protocolo": item.protocolo, "acao": "processado", "faixa": "provavel", "criado": False}
        m.processar_item = proc
        html = ("<dl>" + cartao("179", "/comunicados/179-2026", "Itabira", "01/10/2026", "11")
                + cartao(None, "/comunicados/x", "Sabará", "02/10/2026", "12") + "</dl>")
        sb = SB({"m8_acidentes_detalhe": [{"protocolo_semad": "257", "ano": 2026, "status_processamento": "ok",
                                           "url_detalhe": "https://x/view_file/12", "empresa_id": "EMP"}]})
        out, s, sb, err = self.rodar({LISTA: Resp(body=html)}, sb=sb, reverificar=True, somente_protocolos=["257/2026"])
        self.assertIsNone(err)
        self.assertEqual(abertos, ["arq12"])

    def test_chave_protocolo_normaliza(self):
        self.assertEqual(m._chave_protocolo(" 0257 / 2026 "), "257/2026")
        self.assertEqual(m._chave_protocolo("262/2026"), "262/2026")

    def test_carregar_existentes_vale_qualquer_status_e_reconhece_id_do_arquivo(self):
        sb = SB({"m8_acidentes_detalhe": [
            {"protocolo_semad": "210", "ano": 2026, "status_processamento": "falha_extracao", "url_detalhe": "https://x/view_file/777", "empresa_id": "A"},
            {"protocolo_semad": "211", "ano": 2026, "status_processamento": "processado", "url_detalhe": None, "empresa_id": "A"},
            {"protocolo_semad": "999", "ano": 2026, "status_processamento": "processado", "url_detalhe": None, "empresa_id": "B"}]})
        self.assertEqual(m.carregar_existentes(sb, "A"), {("210", 2026), ("arq777", 2026), ("211", 2026)})
        with self.assertRaises(RuntimeError):
            m.carregar_existentes(sb, None)

    def test_max_requisicoes_e_configuravel(self):
        out, s, sb, err = self.rodar({LISTA: Resp(body=HTML_LISTA)}, max_requisicoes=1)
        self.assertIsNone(err)   # com teto 1 a descoberta (1 requisição) passa; os itens não chegam a ser abertos

    def test_barreira_403_na_pagina_anual_para_e_registra(self):
        out, s, sb, err = self.rodar({LISTA: Resp(status=403, body="Forbidden")})
        self.assertIsNotNone(err)
        self.assertEqual(len(s.chamadas), 1)           # sem retry, sem contornar
        self.assertEqual(self.final["status"], "falha")
        self.assertEqual(self.final["totais"]["barreiras_de_acesso"][0]["status_http"], 403)
        self.assertEqual(self.final["totais"]["chamadas_ia"], 0)

    def test_pagina_sem_itens_falha_alto(self):
        out, s, sb, err = self.rodar({LISTA: Resp(body="<html><body><p>Sem tabela</p></body></html>")})
        self.assertIn("nenhum comunicado", str(err))
        self.assertEqual(self.final["status"], "falha")

    def test_item_ja_processado_nao_e_requisitado(self):
        sb = SB({"m8_acidentes_detalhe": [{"protocolo_semad": "179", "ano": 2026, "status_processamento": "processado", "hash_documento": "h", "empresa_id": "EMP"}]})
        mapa = {LISTA: Resp(body=HTML_LISTA), "https://meioambiente.mg.gov.br/comunicados/180-2026": Resp(body=PAGINA)}
        out, s, sb, err = self.rodar(mapa, sb=sb)
        self.assertIsNone(err)
        self.assertEqual(len(s.chamadas), 2)            # lista + 180; 179 nem foi aberto
        self.assertNotIn("https://meioambiente.mg.gov.br/comunicados/179-2026", s.chamadas)
        r = out["resumo"]
        self.assertEqual(r["identicos"], 1)
        self.assertEqual(r["pre_ia_por_motivo"]["enriquecimento_ja_concluido"], 1)

    def test_falha_com_pendente_volta_para_a_fila(self):
        sb = SB({"m8_acidentes_detalhe": [{"protocolo_semad": "179", "ano": 2026, "status_processamento": "falha_extracao", "hash_documento": None, "empresa_id": "EMP"}]})
        mapa = {LISTA: Resp(body=HTML_LISTA), "https://meioambiente.mg.gov.br/comunicados/179-2026": Resp(body=PAGINA),
                "https://meioambiente.mg.gov.br/comunicados/180-2026": Resp(body=PAGINA)}
        out, s, sb, err = self.rodar(mapa, sb=sb)
        self.assertEqual(out["resumo"]["processados"], 2)

    def test_barreira_em_item_preserva_alerta_basico_e_interrompe(self):
        mapa = {LISTA: Resp(body=HTML_LISTA),
                "https://meioambiente.mg.gov.br/comunicados/179-2026": Resp(status=429, body="Too many"),
                "https://meioambiente.mg.gov.br/comunicados/180-2026": Resp(body=PAGINA)}
        out, s, sb, err = self.rodar(mapa)
        self.assertIsNone(err)
        self.assertEqual(out["resultados"][0]["acao"], "falha_extracao")
        self.assertEqual(len(out["resultados"]), 1)     # parou
        self.assertNotIn("https://meioambiente.mg.gov.br/comunicados/180-2026", s.chamadas)
        self.assertEqual(out["resumo"]["pre_ia_por_motivo"]["bloqueado_por_falta_de_documento"], 1)
        self.assertEqual(len(out["resumo"]["barreiras_de_acesso"]), 1)

    def test_paginacao_so_abre_mais_paginas_quando_falta_item_para_o_limite(self):
        pag2 = "https://meioambiente.mg.gov.br/comunicados-de-acidentes-ambientais-2026/-/document_library/vcfq/view/9?curEntry=2"
        lista1 = HTML_LISTA.replace("</dl>", "</dl>") + (
            f'<ul class="pagination"><li><a class="page-link" href="{pag2}">2</a></li></ul>')
        lista2 = "<dl>" + cartao("178", "/comunicados/178-2026", "Betim", "30/09/2026", "10") + "</dl>"
        base = {LISTA: Resp(body=lista1), pag2: Resp(body=lista2),
                "https://meioambiente.mg.gov.br/comunicados/179-2026": Resp(body=PAGINA),
                "https://meioambiente.mg.gov.br/comunicados/180-2026": Resp(body=PAGINA),
                "https://meioambiente.mg.gov.br/comunicados/178-2026": Resp(body=PAGINA)}
        out, s, sb, err = self.rodar(dict(base), limite=2)
        self.assertIsNone(err)
        self.assertNotIn(pag2, s.chamadas)              # 2 itens da página 1 bastam para o limite
        self.assertEqual(out["resumo"]["brutos"], 2)
        out, s, sb, err = self.rodar(dict(base))         # sem limite: percorre tudo
        self.assertIsNone(err)
        self.assertIn(pag2, s.chamadas)
        self.assertEqual(out["resumo"]["brutos"], 3)

    def test_ambiente_sem_secrets_falha_na_etapa_ambiente(self):
        out, s, sb, err = self.rodar({}, env={})
        self.assertIn("ambiente", str(err))
        self.assertIn("SUPABASE_URL", str(err))
        self.assertEqual(s.chamadas, [])

    def test_link_para_fora_das_fontes_oficiais_nao_e_aberto(self):
        html = "<dl>" + cartao("181", "https://noticias.exemplo.com/acidente", id_arq="13") + "</dl>"
        out, s, sb, err = self.rodar({LISTA: Resp(body=html)})
        self.assertEqual(s.chamadas, [LISTA])
        self.assertEqual(out["resultados"][0]["acao"], "falha_extracao")


if __name__ == "__main__":
    unittest.main()


LISTA_2027 = "https://meioambiente.mg.gov.br/comunicados-de-acidentes-ambientais-2027"
HTML_LISTA_2027 = "<dl>" + cartao("1", "/comunicados/1-2027", "Itabira", "01/01/2027", "21", ano="2027") + "</dl>"


class TestDataDoEvento(unittest.TestCase):
    def test_dia_e_mes_nao_sao_trocados(self):
        """Comunicado 267/2026: ocorrência em 04/12 lida como ISO era gravada como 12/04."""
        self.assertEqual(m._parse_data_segura("2026-12-04T16:30:00-03:00"), "2026-12-04")
        self.assertEqual(m._parse_data_segura("2026-12-04"), "2026-12-04")
        self.assertEqual(m._parse_data_segura("04/12/2026"), "2026-12-04")
        self.assertEqual(m._parse_data_segura("publicado em 04/12/2026"), "2026-12-04")
        self.assertIsNone(m._parse_data_segura("sem data"))


class TestViradaDoAno(unittest.TestCase):
    """O M8 não pode parar em 01/01: a página lida é a do ano corrente, e em janeiro também a do ano anterior."""
    setUp = TestRodadaM8.setUp
    tearDown = TestRodadaM8.tearDown
    rodar = TestRodadaM8.rodar

    def paginas_lidas(self, s):
        return [u for u in s.chamadas if u in (LISTA, LISTA_2027)]

    def test_dezembro_le_so_a_pagina_do_ano(self):
        out, s, sb, err = self.rodar({LISTA: Resp(body=HTML_LISTA)}, hoje=date(2026, 12, 31))
        self.assertIsNone(err)
        self.assertEqual(self.paginas_lidas(s), [LISTA])

    def test_janeiro_le_ano_novo_e_ano_anterior(self):
        out, s, sb, err = self.rodar({LISTA_2027: Resp(body=HTML_LISTA_2027), LISTA: Resp(body=HTML_LISTA)},
                                     hoje=date(2027, 1, 2))
        self.assertIsNone(err)
        self.assertEqual(self.paginas_lidas(s), [LISTA_2027, LISTA])
        self.assertEqual(out["resumo"]["brutos"], 3)
        self.assertEqual(self.final["status"], "concluída")

    def test_janeiro_sem_pagina_nova_ainda_segue_com_a_do_ano_anterior(self):
        out, s, sb, err = self.rodar({LISTA_2027: Resp(status=404, body="nao encontrado"), LISTA: Resp(body=HTML_LISTA)},
                                     hoje=date(2027, 1, 2))
        self.assertIsNone(err)
        self.assertEqual(out["resumo"]["brutos"], 2)

    def test_fevereiro_le_so_o_ano_novo(self):
        out, s, sb, err = self.rodar({LISTA_2027: Resp(body=HTML_LISTA_2027)}, hoje=date(2027, 2, 10))
        self.assertIsNone(err)
        self.assertEqual(self.paginas_lidas(s), [LISTA_2027])
        self.assertEqual(out["resumo"]["brutos"], 1)

    def test_janeiro_com_as_duas_paginas_falhando_para_a_rodada(self):
        out, s, sb, err = self.rodar({LISTA_2027: Resp(status=404, body="x"), LISTA: Resp(status=404, body="x")},
                                     hoje=date(2027, 1, 2))
        self.assertIsNotNone(err)


class TestCodigoSaida(unittest.TestCase):
    """Rodada só fica vermelha por falha geral, não por 1 ou 2 comunicados ilegíveis."""
    def r(self, acao, prot="arq1"):
        return {"protocolo": prot, "acao": acao}

    def test_sem_erros_sai_zero_sem_aviso(self):
        self.assertEqual(m.codigo_saida({"erros": 0}, [self.r("processado")]), (0, []))

    def test_uma_falha_de_leitura_entre_outros_vira_aviso(self):
        cod, avisos = m.codigo_saida({"erros": 1}, [self.r("falha_extracao", "arq10333716"), self.r("processado", "a2"), self.r("descartado", "a3")])
        self.assertEqual(cod, 0)
        self.assertIn("arq10333716", avisos[0])

    def test_tres_falhas_de_leitura_ficam_vermelhas(self):
        rs = [self.r("falha_extracao", f"a{i}") for i in range(3)] + [self.r("processado", "ok")]
        self.assertEqual(m.codigo_saida({"erros": 3}, rs)[0], 1)

    def test_todos_os_abertos_falharam_fica_vermelha(self):
        self.assertEqual(m.codigo_saida({"erros": 1}, [self.r("falha_extracao")])[0], 1)

    def test_erro_inesperado_fica_vermelha(self):
        self.assertEqual(m.codigo_saida({"erros": 1}, [{"protocolo": "x", "acao": "erro", "erro": "boom"}, self.r("processado")])[0], 1)

    def test_rodada_sem_comunicados_sai_zero(self):
        cod, avisos = m.codigo_saida({"erros": 0}, [])
        self.assertEqual((cod, avisos), (0, []))
