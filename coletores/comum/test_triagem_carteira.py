"""Nome "Vale", lista a apurar da ANM e motivo do descarte das outorgas: desligados não mudam nada; ligados pela carta, mudam só o previsto."""
import json, os, subprocess, sys, tempfile, unittest
from datetime import date
from pathlib import Path

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import cartas_config, criticidade, empresas  # noqa: E402

VALE = json.loads(Path(RAIZ, "cartas", "ajustes", "direitos-minerarios.json").read_text(encoding="utf-8"))["modulos"]["M9A"]["identidade_empresas"]["nomes"]
DE_VERDADE = ["VALE S.A.", "Vale S/A", "VALE SA", "Vale", "VALE S.A. - PLANTA INDUSTRIAL FAZENDÃO", "VALE S A PDER MAR 14 E PLANTA DE FILTRAGEM DE REJEITOS TIMBOPEBA", "COMPANHIA VALE DO RIO DOCE"]
SO_O_NOME = ["MINEVAP - MINERACAO VALE DO PIRANGA LTDA", "MINERADORA BELO VALE DE LIMA DUARTE LTDA.", "MINERADORA BELO VALE LTDA", "MINERACAO AREIA DO VALE LTDA.", "Minerais do Vale Comercio e Serviço Eirelei ME",
             "VISTORIACO VISTORIAS VALE DO ACO LTDA", "VALE DO BRASIL COMÉRCIO E INDÚSTRIA LTDA", "VALE DO NORTE TRANSPORTES E SERVICOS LTDA", "Mineração Vale do São Miguel S.A."]


def classificar(titular, identidade=None, **extra):
    par = criticidade.carregar_parametros()
    if identidade:
        par = {**par, "identidade_empresas": identidade}
    return criticidade.classificar_m9a({"tipo_scm": "AUT PESQ/TRANSF DIREITOS-CESSÃO TOTAL APROVADA PUBL", "data_ato": "2026-12-29", "titular": titular,
                                        "substancia": "AREIA; MINÉRIO DE OURO", "area_ha": "109.46", "n_municipios": 1, "tem_evidencia": True, **extra}, par, date(2026, 12, 30))


class TestNomeVale(unittest.TestCase):
    def test_ajuste_do_repositorio_esta_ligado_nos_dois_modulos(self):
        for tema, mod in (("direitos-minerarios", "M9A"), ("acidentes-ambientais", "M8")):
            self.assertEqual(empresas.do_modulo(tema, mod), VALE)

    def test_desligada_a_nota_e_a_de_hoje(self):
        r = classificar(SO_O_NOME[0])
        self.assertEqual((r.pontuacao, r.prioridade, r.empresa_grande_porte), (70.0, "C", True))

    def test_ligada_so_a_empresa_de_verdade_conta(self):
        for n in DE_VERDADE:
            self.assertTrue(classificar(n, VALE).empresa_grande_porte, n)
        for n in SO_O_NOME:
            r = classificar(n, VALE)
            self.assertEqual((r.empresa_grande_porte, r.bonus_empresa, r.pontuacao), (False, 0.0, 50.0), n)

    def test_as_outras_empresas_seguem_iguais(self):
        for n in ("ANGLOGOLD ASHANTI CORREGO DO SITIO MINERACAO S.A.", "MINERACAO USIMINAS S.A.", "SAMARCO MINERACAO S.A. EM RECUPERACAO JUDICIAL", "NEXA RECURSOS MINERAIS S.A."):
            self.assertEqual(classificar(n, VALE).como_componentes(), classificar(n).como_componentes(), n)

    def test_acidente_usa_a_mesma_conferencia(self):
        par = criticidade.carregar_parametros()
        e = {"empresa": "Transportes Vale do Aço Ltda", "faixa_vinculo": "confirmado", "score_gravidade": 5, "data_ocorrencia": "2026-12-29", "tem_evidencia": True}
        self.assertTrue(criticidade.classificar_m8(e, par, date(2026, 12, 30)).empresa_grande_porte)
        self.assertFalse(criticidade.classificar_m8(e, {**par, "identidade_empresas": VALE}, date(2026, 12, 30)).empresa_grande_porte)

    def test_regra_de_carteira_nao_herda_o_ajuste_da_rodada_diaria(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "direitos-minerarios.json").write_text(Path(RAIZ, "cartas", "base", "direitos-minerarios.json").read_text(encoding="utf-8"), encoding="utf-8")
            os.environ["RADAR_CARTAS_DIR"] = d
            try:
                self.assertIsNone(cartas_config.opcional("direitos-minerarios", "modulos.M9A.identidade_empresas"))
            finally:
                del os.environ["RADAR_CARTAS_DIR"]
        self.assertTrue(cartas_config.opcional("direitos-minerarios", "modulos.M9A.identidade_empresas")["ativo"])

    def test_ligada_sem_nomes_nao_roda(self):
        velho = cartas_config.opcional
        cartas_config.opcional = lambda t, c: {"ativo": True, "nomes": {}}
        try:
            with self.assertRaises(cartas_config.ErroCarta):
                empresas.do_modulo("direitos-minerarios", "M9A")
        finally:
            cartas_config.opcional = velho


SEM_BANCO = "import sys, types; sys.modules['supabase'] = types.SimpleNamespace(create_client=None, Client=object)\n"


def rodar(modulo, liga, codigo):
    """Roda `codigo` dentro do coletor com uma cópia dos ajustes em que `liga` alterou o que quis."""
    with tempfile.TemporaryDirectory() as d:
        for f in os.listdir(os.path.join(RAIZ, "cartas", "ajustes")):
            c = json.loads(Path(RAIZ, "cartas", "ajustes", f).read_text(encoding="utf-8"))
            if "modulos" in c: liga(c)
            Path(d, f).write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([sys.executable, "-c", SEM_BANCO + codigo], cwd=os.path.join(RAIZ, "coletores", modulo), capture_output=True, text=True,
                           env={**os.environ, "RADAR_CARTAS_AJUSTES_DIR": d, "PYTHONPATH": os.path.join(RAIZ, "coletores", "comum"), "RADAR_CARTAS_ORIGEM": "carta"})
        if r.returncode:
            raise AssertionError(r.stderr[-1500:])
        return json.loads(r.stdout.strip().splitlines()[-1])


CASO_M9A = '''
import json, sys
from unittest import mock
import main as m, consolidacao, db_writer, criticidade_caso, regua
from datetime import date
def ato(**k):
    b = dict(processo="831.950/2024", empresa="MINEVAP - MINERACAO VALE DO PIRANGA LTDA", municipio="ABRE CAMPO", substancia="AREIA; MINÉRIO DE OURO", area_ha="109.46", data_evento="2026-12-29",
             descricao="AUT PESQ/TRANSF DIREITOS-CESSÃO TOTAL APROVADA PUBL", texto_narrativo="Concede anuência e autoriza averbação da cessão total de direitos", id_tipo_evento="281")
    b.update(k); import dataclasses
    campos = {f.name for f in dataclasses.fields(consolidacao.Ato)}
    return consolidacao.Ato(**{c: v for c, v in b.items() if c in campos})
CESSAO = 'Concede anuência e autoriza averbação da cessão total de direitos 832.302/2007-%s- Cessionário:%s- CPF ou CNPJ 02.359.572/0004-30- Alvará n°6202/2009'
def rodar(a):
    grava, notas = [], []
    par = regua.carregar("direitos-minerarios", "M9A")
    crit = criticidade_caso.criticidade_do_caso([a], par, date(2026, 12, 30))
    w = mock.MagicMock()
    w.buscar_regra_evento.return_value = None
    w.upsert_caso_editorial.side_effect = lambda sb, i, campos, ex, **k: (grava.append(campos), ("EV", True))[1]
    w.gravar_evidencias_caso.side_effect = lambda sb, e, evs, **k: [{"id": str(n), "campo": x.get("campo_sustentado")} for n, x in enumerate(evs)]
    w.gravar_score.side_effect = lambda sb, e, **k: notas.append(k)
    w.buscar_antecedentes_m9a.return_value = []
    with mock.patch.object(m, "db_writer", w), mock.patch.object(m, "criticidade_db"), mock.patch.object(m.regra_execucao, "preservar_existentes", lambda: False):
        r = m.processar_caso(mock.MagicMock(), "EX", [a], empresa_id="E", crit=crit, config_carteira={"nome": "x", "bandas": {"A": 80.0, "B": 60.0, "C": 40.0}, "pesos": [], "criterios": {}})
    st = [g["status_editorial"] for g in grava if "status_editorial" in g][-1]
    return {"status": st, "texto": next((g["status_enriquecimento"] for g in grava if "status_enriquecimento" in g), None), "motivo": r["motivo_fila"], "a_apurar": r["a_apurar"],
            "eleg": notas[0]["componentes"]["elegibilidade_fila_editorial"], "nota": notas[0]["score_bruto"], "crit": crit.pontuacao, "marca": notas[0]["componentes"].get("a_apurar")}
print(json.dumps({"novo": rodar(ato()), "antigo": rodar(ato(data_evento="2026-06-01")), "pedido": rodar(ato(descricao="AUT PESQ/TRANSF DIREITOS-CESSÃO TOTAL PROTOC")),
  "areia": rodar(ato(substancia="AREIA")), "vale_areia": rodar(ato(substancia="AREIA", empresa="VALE S.A.")), "renuncia": rodar(ato(descricao="AUT PESQ/RENUNCIA HOMOLOGADA PUBL")),
  "vale_anglo": rodar(ato(processo="832.302/2007", empresa="ANGLO AMERICAN MINERIO DE FERRO BRASIL S/A", substancia="MINÉRIO DE FERRO", data_evento="2025-01-10", texto_narrativo=CESSAO % ("VALE S.A.", "ANGLO AMERICAN MINÉRIO DE FERRO BRASIL S/A"))),
  "anglo_de_outra": rodar(ato(empresa="ANGLO AMERICAN MINERIO DE FERRO BRASIL S/A", data_evento="2025-01-10", texto_narrativo=CESSAO % ("MINERACAO VALE DO MUCURI LTDA", "ANGLO AMERICAN MINÉRIO DE FERRO BRASIL S/A")))}))
'''


class TestListaAApurar(unittest.TestCase):
    @staticmethod
    def liga(*quais):
        def f(c):
            m = c["modulos"].get("M9A")
            if m: m["encaminhamento"]["lista_a_apurar"]["ativo"] = "lista" in quais
            if m: m["identidade_empresas"]["ativo"] = "nome" in quais
        return f

    def test_desligada_arquiva_como_hoje(self):
        r = rodar("m9a_movimentacoes", self.liga(), CASO_M9A)
        self.assertEqual({v["status"] for v in r.values()}, {"arquivado"})
        self.assertFalse(any(v["a_apurar"] or v["marca"] for v in r.values()))

    def test_ligada_so_a_transferencia_aprovada_recente_e_relevante_fica(self):
        antes, r = rodar("m9a_movimentacoes", self.liga("nome"), CASO_M9A), rodar("m9a_movimentacoes", self.liga("nome", "lista"), CASO_M9A)
        self.assertEqual({k: v["status"] for k, v in r.items()}, {"novo": "em_apuracao", "antigo": "arquivado", "pedido": "arquivado", "areia": "arquivado", "vale_areia": "em_apuracao", "renuncia": "arquivado",
                                                                     "vale_anglo": "em_apuracao", "anglo_de_outra": "arquivado"})
        self.assertTrue(r["novo"]["texto"].startswith("A apurar:"))
        for k in r:      # apurar é prioridade de trabalho: nota, motivo e elegibilidade não mudam
            self.assertEqual([r[k][c] for c in ("nota", "crit", "motivo", "eleg")], [antes[k][c] for c in ("nota", "crit", "motivo", "eleg")], k)

    def test_nome_ligado_tira_o_ponto_da_empresa_nas_duas_notas(self):
        a, b = rodar("m9a_movimentacoes", self.liga(), CASO_M9A)["novo"], rodar("m9a_movimentacoes", self.liga("nome"), CASO_M9A)["novo"]
        self.assertEqual((a["crit"], b["crit"], a["nota"] - b["nota"]), (70.0, 50.0, 1))


CASO_CESSAO = CASO_M9A.split("print(json.dumps(")[0] + '''
casos = {"abre_campo": ato(), "so_ouro": ato(substancia="MINÉRIO DE OURO"), "efetivada": ato(descricao="AUT PESQ/TRANSF DIREITOS-CESSÃO TOTAL EFETIVADA", texto_narrativo="Livro de Averbações Nº 329 - Fl. 107."),
  "no_limite": ato(area_ha="200"), "acima": ato(area_ha="200.01"), "sem_area": ato(area_ha=None), "area_zero": ato(area_ha="0"), "sem_titular": ato(empresa=None),
  "lavra": ato(descricao="REQ LAV/TRANSF DIREITOS-CESSÃO TOTAL REQ LAV APROVADA PUBL"), "concessao": ato(descricao="CONC LAV/TRANSF DIREITOS-CESSÃO TOTAL APROVADA PUBL"),
  "titular_grande": ato(empresa="KINROSS BRASIL MINERACAO S/A"), "comprador_grande": ato(texto_narrativo=CESSAO % ("MINERACAO X LTDA", "VALE S.A.")), "vendedor_grande": ato(texto_narrativo=CESSAO % ("VALE S.A.", "MINERACAO X LTDA")),
  "com_impacto": ato(texto_narrativo="Autoriza a cessão total; área em unidade de conservação")}
S = m.signals
extra = {"serie": S.cessao_pequena([ato(), ato(processo="831.951/2024")]), "mesmo_processo": S.cessao_pequena([ato(), ato(data_evento="2026-12-30")]), "com_impacto": S.cessao_pequena([casos["com_impacto"]]),
  "renuncia": S.cessao_pequena([ato(descricao="AUT PESQ/RENUNCIA HOMOLOGADA PUBL")]), "vazio": S.cessao_pequena([])}
print(json.dumps({"casos": {k: rodar(a) for k, a in casos.items()}, "extra": extra}))
'''


class TestCessaoPequena(unittest.TestCase):
    """Critério escolhido pela Raphaela em 31/12/2026: qualquer mineral, até 200 ha, só pesquisa. Nasce desligado."""

    @staticmethod
    def liga(c):
        if "M9A" in c["modulos"]: c["modulos"]["M9A"]["encaminhamento"]["cessao_pequena"]["ativo"] = True

    @staticmethod
    def tira(c):
        if "M9A" in c["modulos"]: del c["modulos"]["M9A"]["encaminhamento"]["cessao_pequena"]

    def test_no_repositorio_esta_desligado_e_nao_muda_nada(self):
        self.assertIs(cartas_config.opcional("direitos-minerarios", "modulos.M9A.encaminhamento.cessao_pequena")["ativo"], False)
        self.assertEqual(rodar("m9a_movimentacoes", lambda c: None, CASO_CESSAO), rodar("m9a_movimentacoes", self.tira, CASO_CESSAO))

    def test_ligado_so_arquiva_a_cessao_pequena_de_pesquisa(self):
        antes, r = rodar("m9a_movimentacoes", lambda c: None, CASO_CESSAO), rodar("m9a_movimentacoes", self.liga, CASO_CESSAO)
        pega = {"abre_campo", "so_ouro", "efetivada", "no_limite"}
        for k, v in r["casos"].items():
            if k in pega:
                self.assertEqual((antes["casos"][k]["status"], v["status"], v["a_apurar"]), ("em_apuracao", "arquivado", False), k)
                self.assertTrue(v["texto"].startswith("Transferência burocrática"), k)
                self.assertEqual([v[c] for c in ("nota", "crit", "motivo", "eleg")], [antes["casos"][k][c] for c in ("nota", "crit", "motivo", "eleg")], k)
            else:
                self.assertEqual(v, antes["casos"][k], k)
        self.assertEqual(r["extra"], {"serie": False, "mesmo_processo": True, "com_impacto": False, "renuncia": False, "vazio": False})

    def test_bloco_na_regra_de_carteira_e_conferido(self):
        import copy, gerar_sementes_regras as g, regras_config as rc
        bloco = json.loads(Path(RAIZ, "cartas", "ajustes", "direitos-minerarios.json").read_text(encoding="utf-8"))["modulos"]["M9A"]["encaminhamento"]["cessao_pequena"]
        cfg = g.configuracao(semente(NOVAS, "movimentacoes-anm"))
        def com(**k):
            c = copy.deepcopy(cfg); c["modulos"]["M9A"]["encaminhamento"]["cessao_pequena"] = {**bloco, **k}; return rc.erros_config(c)
        self.assertEqual(com(), [])
        for k in ({"ativo": "sim"}, {"area_maxima_ha": 0}, {"area_maxima_ha": "200"}, {"fases_do_processo": ["concessao_lavra"]}, {"fases_do_processo": []}, {"texto": " "}, {"extra": 1}):
            self.assertTrue(com(**k), k)

    def test_bloco_errado_para_a_coleta(self):
        def quebra(c):
            if "M9A" in c["modulos"]: c["modulos"]["M9A"]["encaminhamento"]["cessao_pequena"]["area_maxima_ha"] = 0
        with self.assertRaises(AssertionError) as e:
            rodar("m9a_movimentacoes", quebra, CASO_CESSAO)
        self.assertIn("area_maxima_ha", str(e.exception))


def semente(arquivo, chave):
    return next(r for r in json.loads(Path(RAIZ, "cartas", "regras", arquivo).read_text(encoding="utf-8"))["regras"] if (r.get("chave") or r["config"]["chave"]) == chave)


def rodar_pela_regra(arquivo, chave, codigo):
    """O mesmo código, com a carta que o orquestrador monta a partir da regra cadastrada."""
    import gerar_sementes_regras as g, regras_config as rc
    s, f = semente(arquivo, chave), semente("minera-minas.json", "descoberta-p1-p12")
    r = rc.Regra("r1", s["versao"], "x", s["tipo_evento"], g.configuracao(s), {"id": "e"}, {"id": "c"}, {})
    filtro = rc.Regra("f1", 1, "f", f["tipo_evento"], g.configuracao(f), {"id": "e"}, {"id": "c"}, {})
    with tempfile.TemporaryDirectory() as d:
        rc.materializar(r, [r, filtro], d)
        p = subprocess.run([sys.executable, "-c", SEM_BANCO + codigo], cwd=os.path.join(RAIZ, "coletores", "m9a_movimentacoes"), capture_output=True, text=True,
                           env={**os.environ, "RADAR_CARTAS_DIR": d, "RADAR_REGRA_ID": "r1", "RADAR_REGRA_VERSAO": str(s["versao"]), "PYTHONPATH": os.path.join(RAIZ, "coletores", "comum")})
        if p.returncode:
            raise AssertionError(p.stderr[-1500:])
        return json.loads(p.stdout.strip().splitlines()[-1])


NOVAS, ANTERIORES = "minera-minas-20270109-triagem-aprovada.json", "minera-minas-20261229-impacto-comprovado.json"


class TestTriagemNasRegras(unittest.TestCase):
    """As correções aprovadas em 30/12/2026 valem também quando a coleta é pela regra da carteira."""

    def test_as_novas_versoes_so_acrescentam_os_blocos_aprovados(self):
        import gerar_sementes_regras as g, regras_config as rc
        for chave, versao, tema, mod, blocos in (("movimentacoes-anm", 6, "direitos-minerarios", "M9A", ("identidade_empresas", "encaminhamento.lista_a_apurar")),
                                                 ("acidentes-semad", 4, "acidentes-ambientais", "M8", ("identidade_empresas",))):
            nova, velha = semente(NOVAS, chave), semente(ANTERIORES, chave)
            self.assertEqual((nova["versao"], velha["versao"]), (versao, versao - 1))
            cfg, antes = g.configuracao(nova), g.configuracao(velha)
            self.assertEqual(rc.erros_config(cfg), [])
            aprovado = json.loads(Path(RAIZ, "cartas", "ajustes", f"{tema}.json").read_text(encoding="utf-8"))["modulos"][mod]
            for b in blocos:
                alvo, certo = cfg["modulos"][mod], aprovado
                *meio, fim = b.split(".")
                for k in meio:
                    alvo, certo = alvo[k], certo[k]
                self.assertEqual(alvo.pop(fim), certo[fim], b)
            self.assertEqual(cfg, antes)        # régua, janela, filtro e termos iguais aos da versão anterior

    def test_transferencia_fica_em_apuracao_com_nota_zero(self):
        ligada = rodar("m9a_movimentacoes", lambda c: None, CASO_M9A)
        r, v5 = rodar_pela_regra(NOVAS, "movimentacoes-anm", CASO_M9A), rodar_pela_regra(ANTERIORES, "movimentacoes-anm", CASO_M9A)
        self.assertEqual({k: v["status"] for k, v in r.items()}, {k: v["status"] for k, v in ligada.items()})
        self.assertEqual({(v["nota"], v["crit"]) for v in r.values()}, {(0.0, 0.0)})
        self.assertEqual({v["status"] for v in v5.values()}, {"arquivado"})      # o que se perderia com a versão 5

    def test_transferencia_a_apurar_tem_vaga_no_lote(self):
        codigo = CASO_M9A.split("print(json.dumps(")[0] + """
cfg = {"nome": "x", "bandas": {"A": 80.0, "B": 60.0, "C": 40.0}, "pesos": [], "criterios": {}}
def pre(a):
    p = m._preclassificar_carteira([a], cfg, criticidade_caso.criticidade_do_caso([a], regua.carregar("direitos-minerarios", "M9A"), date(2026, 12, 30)))
    return [p["prioridade"], p["score"]]
print(json.dumps([pre(ato()), pre(ato(data_evento="2026-06-01"))]))
"""
        for r in (rodar("m9a_movimentacoes", lambda c: None, codigo), rodar_pela_regra(NOVAS, "movimentacoes-anm", codigo)):
            self.assertEqual(r, [["A", 0], ["D", 0]])

    def test_bloco_errado_bloqueia_a_regra(self):
        import copy, gerar_sementes_regras as g, regras_config as rc
        cfg = g.configuracao(semente(NOVAS, "movimentacoes-anm"))
        def estragar(f):
            c = copy.deepcopy(cfg); f(c["modulos"]["M9A"]); return rc.erros_config(c)
        for f in (lambda m: m["identidade_empresas"].pop("nomes"), lambda m: m["identidade_empresas"]["nomes"].update(vale={}), lambda m: m["identidade_empresas"]["nomes"].update(vale={"nome_exato": "vale"}),
                  lambda m: m["encaminhamento"]["lista_a_apurar"].pop("texto"), lambda m: m["encaminhamento"]["lista_a_apurar"].update(atualidade_dias=0),
                  lambda m: m["encaminhamento"]["lista_a_apurar"].update(exige_um_de=["porte"]), lambda m: m["encaminhamento"].update(lista_nova={})):
            self.assertTrue(estragar(f))


CASO_M6 = '''
import json
from unittest import mock
import main as m
def rodar(criado, finalidade):
    w = mock.MagicMock(); w.upsert_evento.return_value = ("EV", criado)
    a = m.AtoParaProcessar(processo_ou_portaria="1/2026", titular="Fulano", municipio="Araxá", data_decisao="2026-12-01", trecho_decisorio="Deferido. Finalidade: " + finalidade, documento_id="D", url_documento="https://x")
    with mock.patch.object(m, "db_writer", w), mock.patch.object(m.regra_execucao, "deve_preservar", lambda *x: False):
        r = m.processar_ato(mock.MagicMock(), "EX", a, empresa_id="E")
    return [r["acao"], [c.args[2] for c in w.gravar_motivo_descarte.call_args_list]]
print(json.dumps([rodar(True, "Irrigação"), rodar(False, "Irrigação"), rodar(True, "extração mineral"), rodar(True, "não informada")]))
'''


class TestMotivoDoDescarte(unittest.TestCase):
    def test_desligado_nao_grava(self):
        def desliga(c):
            if "M6" in c["modulos"]: c["modulos"]["M6"]["encaminhamento"]["grava_motivo_descarte"] = False
        self.assertTrue(all(not x[1] for x in rodar("m6_outorgas", desliga, CASO_M6)))

    def test_ligado_grava_so_no_descarte_novo(self):
        def liga(c):
            if "M6" in c["modulos"]: c["modulos"]["M6"]["encaminhamento"]["grava_motivo_descarte"] = True
        r = rodar("m6_outorgas", liga, CASO_M6)
        self.assertEqual(r[0], ["descartado", ["Descartado: o documento indica uso que não é mineração (“irrigacao”)."]])
        self.assertEqual(r[1], ["descartado", []])
        self.assertFalse(r[2][1] or r[3][1])


if __name__ == "__main__":
    unittest.main()
