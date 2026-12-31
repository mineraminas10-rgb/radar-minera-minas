"""Diário do Executivo de MG: colunas, separação das normas, falhas de disponibilidade e as regras da carteira. Sem rede.

A norma de ensaio usa ementa e dispositivos de um decreto real. A regra e o código não conhecem o número dele: ver
test_a_descoberta_nao_conhece_numero_de_norma."""
import base64
import json
import os
import re
import sys
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
sys.path[:0] = [AQUI, os.path.join(os.path.dirname(AQUI), "comum")]

import acesso  # noqa: E402
import adaptadores  # noqa: E402
import agenda  # noqa: E402
import diario_mg_captura as dc  # noqa: E402
import diario_mg_leitura as dl  # noqa: E402
import execucao_generica as eg  # noqa: E402
import motor_regras  # noqa: E402
import regras_config as rc  # noqa: E402
from banco_falso import Banco  # noqa: E402

SEMENTE = os.path.join(RAIZ, "cartas", "regras", "minera-minas-20270130-normas-estaduais.json")
with open(SEMENTE, encoding="utf-8") as _f:
    DADOS = json.load(_f)
CAPTURA = DADOS["regras"][0]["config"]["captura"]
HOJE = date(2026, 12, 30)
DECRETO = """DECRETO Nº 49.348, DE 29 DE DEZEMBRO DE 2026.
Dispõe sobre a fiscalização ambiental, a tipificação e a classificação das infrações às normas de proteção ao meio
ambiente e aos recursos hídricos, bem como sobre os procedimentos administrativos para aplicação de penalidades.
O GOVERNADOR DO ESTADO DE MINAS GERAIS, no uso de atribuição que lhe confere o inciso VII do art. 90,
DECRETA:
Art. 2º - As penalidades previstas neste decreto serão aplicadas aos responsáveis diretos pela infração.
Art. 90 - Da aplicação da penalidade de multa diária na hipótese de gestão de barragens:
I - retomada da estabilidade de barragens;
III - descaracterização das barragens alteadas pelo método de montante."""
ORCAMENTO = """DECRETO NE Nº 1.270, DE 29 DE DEZEMBRO DE 2026.
Abre crédito suplementar no valor de R$1.000,00, para despesas de fiscalização ambiental em barragens.
DECRETA:
Art. 1º – Fica aberto crédito suplementar."""
PESSOAL = """RESOLUÇÃO SEMAD Nº 3.400, DE 29 DE DEZEMBRO DE 2026.
Dispõe sobre promoção por escolaridade adicional de servidor da fiscalização ambiental de barragens.
O SECRETÁRIO DE ESTADO, no uso de suas atribuições"""


def linhas(texto, pagina=1, tamanho=8.0):
    return [dl.Linha(dl.limpar(t), pagina, 1, tamanho) for t in texto.split("\n")]


def edicao(*atos, dia="2026-12-30", paginas=1, na_capa=1):
    return dl.Edicao([dl.Linha("Governo do Estado", 1, 1, 16.0)] + [l for a in atos for l in linhas(a)], paginas, dia, "250", na_capa)


def envelope(dia, corpo=b"%PDF-1", caderno="Diário do Executivo", paginas=1):
    return {"dados": {"dataPublicacao": f"{dia}T00:00:00", "cadernos": [{"id": 1, "descricao": caderno}], "arquivoCadernoPrincipal": {
        "arquivo": base64.b64encode(corpo).decode(), "pagina": 1, "totalPaginas": paginas, "arquivoUnico": True, "descricaoCaderno": caderno}}, "erros": []}


NULO = {"dados": None, "erros": []}


def calendario(*dias, extras=()):
    itens = [(d, False) for d in dias] + [(d, True) for d in extras]
    return {"dados": {"edicoesCalendario": [{"idCadernoPrincipal": 900 + i, "edicaoExtra": x, "edicaoOrdinaria": not x, "dataPublicacao": f"{d}T00:00:00"}
                                            for i, (d, x) in enumerate(itens)]}, "erros": []}


class Site:
    """Sessão de mentira. `dias`: {data: resposta}; o que não estiver nele responde com dados nulos, como a fonte faz."""

    def __init__(self, cal, **dias):
        self.cal, self.dias, self.pedidos = cal, {k.replace("_", "-").lstrip("d"): v for k, v in dias.items()}, []

    def get(self, url, params=None, **_):
        d = (params or {}).get("dataPublicacao") or url.rsplit("/", 1)[1]
        self.pedidos.append(d)
        resposta = self.cal if d.startswith("ObterUltima") else self.dias.get(d, NULO)
        status, corpo = resposta if isinstance(resposta, tuple) else (200, json.dumps(resposta).encode())
        completa = f"{url}?dataPublicacao={d}" if params else url
        return SimpleNamespace(status_code=status, url=completa, headers={"Content-Type": "application/json"}, content=corpo, request=SimpleNamespace(url=completa))


def regras():
    saida = []
    for i, r in enumerate(DADOS["regras"]):
        cart = {"id": f"carteira{i}", "empresa_id": "emp", "nome": r["carteira"], "banda_a_min": 80, "banda_b_min": 60, "banda_c_min": 35}
        f = DADOS["fontes_novas"][r["fonte_nova"]]
        saida.append(rc.Regra(f"r{i}", 1, r["nome"], r["tipo_evento"], r["config"], {"id": "emp", "slug": "e"}, cart,
                              {"id": "fonte", "nome": f["nome"], "url_base": f["url_base"], "empresa_id": "emp"}))
    return saida


class TestLeitura(unittest.TestCase):
    @staticmethod
    def palavra(x0, topo, texto, tamanho=8.0):
        return {"x0": x0, "x1": x0 + 4 * len(texto), "top": topo, "bottom": topo + 8, "text": texto, "size": tamanho}

    def test_duas_colunas_nao_se_misturam(self):
        p = [self.palavra(60, 100, "esquerda-um"), self.palavra(428, 100, "direita-um"), self.palavra(60, 110, "esquerda-dois"), self.palavra(428, 110, "direita-dois")]
        self.assertEqual([l.texto for l in dl.linhas_da_pagina(p, 842, 1)], ["esquerda-um", "esquerda-dois", "direita-um", "direita-dois"])

    def test_quatro_colunas_e_titulo_que_atravessa_a_metade(self):
        p = [self.palavra(60, 90, "x" * 85)]
        for n in range(3):
            p += [self.palavra(60, 100 + 10 * n, f"a{n}"), self.palavra(250, 100 + 10 * n, f"b{n}")]
        ls = dl.linhas_da_pagina(p, 842, 1)
        self.assertEqual([l.texto for l in ls[1:]], ["a0", "a1", "a2", "b0", "b1", "b2"])
        self.assertEqual([l.coluna for l in ls], [1, 1, 1, 1, 2, 2, 2])

    def test_separa_normas_com_os_espacos_do_pdf_e_nao_confunde_citacao(self):
        ed = edicao(DECRETO.replace("49.348", "49 .348").replace("2026.", "2026 ."),
                    "RESOLUÇÃO SEINFRA N° 78/2026, DE\n21 DE DEZEMBRO DE 2026\nDeclara áreas.\n22 2293746 - 1\nDECRETO Nº 48.173, de 8/4/2021, ao servidor: citação\nsolta")
        n = dl.normas(ed, CAPTURA["tipos"])
        self.assertEqual([x.chave for x in n], ["Decreto 49348 2026", "Resolução SEINFRA 78 2026"])
        self.assertEqual((n[0].data_ato, n[1].data_ato), ("2026-12-29", "2026-12-21"))
        self.assertTrue(n[0].ementa.startswith("Dispõe sobre a fiscalização") and n[0].ementa.endswith("penalidades."))
        self.assertNotIn("solta", n[1].texto)       # o número da matéria fecha a publicação

    def test_titulo_de_secao_fecha_a_norma(self):
        ed = edicao(ORCAMENTO)
        ed.linhas += [dl.Linha("Atos do Governador", 1, 1, 11.0), *linhas("nomeia fulano para barragem")]
        self.assertNotIn("nomeia", dl.normas(ed, CAPTURA["tipos"])[0].texto)

    def test_destaque_e_literal_tem_pagina_e_limite(self):
        n = dl.normas(edicao(DECRETO + "\n§ 1º multa " * 40), CAPTURA["tipos"])[0]
        d = dl.destacar(n, {"consequencias": ["multa"], "contexto": ["barragens"]}, motor_regras.normalizar)
        self.assertIn("[p. 1] III - descaracterização das barragens alteadas", d["contexto"]["texto"])
        self.assertLessEqual(len(d["consequencias"]["texto"].split("\n")), dl.MAX_DISPOSITIVOS)

    def test_arquivo_que_nao_abre(self):
        with self.assertRaises(dl.PdfIlegivel):
            dl.ler_bytes(b"%PDF-1.7 cortado")


class Base(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(acesso.time, "sleep", lambda s: None)
        p.start()
        self.addCleanup(p.stop)

    def ler(self, site, ed=None, janela=0, hoje=HOJE):
        with mock.patch.object(dl, "ler_bytes", (lambda corpo: ed) if ed else dl.ler_bytes):
            return adaptadores.capturar("diario-executivo-mg", {**CAPTURA, "janela_dias": janela}, "", acesso.Acessador("T", session=site), hoje)


class TestDisponibilidade(Base):
    CAL = calendario("2026-12-30")

    def falha(self, resposta, motivo, ed=None):
        with self.assertRaises(adaptadores.ErroAdaptador) as c:
            self.ler(Site(self.CAL, d2026_12_30=resposta), ed)
        self.assertIn(motivo, str(c.exception))
        _, erro, reg = c.exception.falhas[0]
        self.assertTrue(erro.retomavel)
        self.assertEqual(reg["status_http"], 200)

    def test_http_200_sem_documento_e_falha_e_nunca_zero(self):
        for resposta, motivo in ((NULO, "dados vazios"), ({"dados": {}, "erros": ["x"]}, "dados vazios"), ((200, b""), "não é JSON"),
                                 (envelope("2026-12-30", b""), "veio vazio"), (envelope("2026-12-30", b"<html>"), "não é PDF"),
                                 (envelope("2026-12-30", b"%PDF-1.7 cortado"), "não abre"), (envelope("2026-12-30", caderno="Diário de Terceiros"), "sem o caderno"),
                                 (envelope("2018-03-10"), "2018-03-10")):       # número de caderno repetido: outra edição
            with self.subTest(motivo):
                self.falha(resposta, motivo)

    def test_paginas_faltando_ou_capa_de_outro_dia(self):
        self.falha(envelope("2026-12-30"), "só vieram 1", edicao(DECRETO, na_capa=12))
        self.falha(envelope("2026-12-30"), "a capa do arquivo traz 2026-12-24", edicao(DECRETO, dia="2026-12-24"))

    def test_dia_sem_edicao_no_calendario_nao_e_falha(self):
        s = Site(calendario("2026-12-24"), d2026_12_24=envelope("2026-12-24"))
        c = self.ler(s, edicao(DECRETO, dia="2026-12-24"), janela=3, hoje=date(2026, 12, 27))
        self.assertEqual((c.completa, s.pedidos), (True, ["ObterUltimaEdicaoECalendarioParaHome", "2026-12-24"]))

    def test_sem_calendario_dia_util_nulo_e_falha_e_domingo_nao(self):
        s = Site(NULO, d2026_12_26=envelope("2026-12-26"))
        c = self.ler(s, edicao(DECRETO, dia="2026-12-26"), janela=2, hoje=date(2026, 12, 27))     # 27 domingo, 26 sábado, 25 sexta
        self.assertEqual((c.completa, len(c.registros), len(c.falhas)), (False, 1, 1))
        self.assertIn("2026-12-25", str(c.falhas[0][1]))
        self.assertTrue(any("domingo" in a for a in c.avisos))

    def test_uma_edicao_fora_nao_apaga_a_outra(self):
        c = self.ler(Site(calendario("2026-12-29", "2026-12-30"), d2026_12_30=envelope("2026-12-30")), edicao(DECRETO), janela=1)
        self.assertEqual((c.completa, len(c.registros), len(c.falhas)), (False, 1, 1))

    def test_ordinaria_e_extra_no_mesmo_dia_sao_lidas_pelo_caderno(self):
        s = Site(calendario("2026-12-30", extras=["2026-12-30"]), **{"900": envelope("2026-12-30"), "901": envelope("2026-12-30", caderno="Edição Extra")})
        c = self.ler(s, edicao(DECRETO))
        self.assertEqual([r.campos["extra"] for r in c.registros], ["não", "sim"])

    def test_edicao_ordinaria_sem_nenhum_ato_acusa_formato(self):
        with self.assertRaisesRegex(adaptadores.ErroAdaptador, "formato do Diário mudou"):
            self.ler(Site(self.CAL, d2026_12_30=envelope("2026-12-30")), edicao("texto corrido"))

    def test_barreira_interrompe_e_nao_e_contornada(self):
        s = Site(self.CAL, d2026_12_30=(401, b""))
        with self.assertRaises(acesso.AcessoInterrompido):
            self.ler(s)


class TestRegras(Base):
    def executar(self, sb, site, ed=None, hoje=HOJE):
        grupos = rc.agrupar(regras())
        self.assertEqual(len(grupos), 1)          # duas carteiras, uma leitura
        with mock.patch.object(dl, "ler_bytes", (lambda corpo: ed) if ed else dl.ler_bytes):
            return eg.executar(sb, grupos[0], "homologacao", "m", hoje, sessao=site, agora=datetime(hoje.year, hoje.month, hoje.day, 8, tzinfo=agenda.BRASILIA))

    def test_campos_do_componente_sao_os_que_o_motor_conhece(self):
        c = self.ler(Site(TestDisponibilidade.CAL, d2026_12_30=envelope("2026-12-30")), edicao(DECRETO))
        self.assertEqual(set(c.registros[0].campos), motor_regras.campos_lidos({"adaptador": "diario-executivo-mg"}))
        self.assertEqual(set(dc.CAMPOS), set(c.registros[0].campos))

    def test_a_descoberta_nao_conhece_numero_de_norma(self):
        arquivos = [SEMENTE, dc.__file__, dl.__file__]
        for a in arquivos:
            with open(a, encoding="utf-8") as f:
                self.assertIsNone(re.search(r"49\.?348", f.read()), a)

    def test_nulo_fica_pendente_e_a_mesma_ronda_completa_sem_segunda_ficha(self):
        sb = Banco()
        for r in self.executar(sb, Site(TestDisponibilidade.CAL)):
            self.assertEqual((r["status"], r["recuperacao"]["situacao"], r["recuperacao"]["etapa_pendente"]), ("falha", "retomar", "original_obtido"))
        self.assertEqual(sb.linhas("events"), [])
        ed = edicao(ORCAMENTO, DECRETO, PESSOAL)
        r1, r2 = self.executar(sb, Site(TestDisponibilidade.CAL, d2026_12_30=envelope("2026-12-30")), ed)
        self.assertEqual((r1["novos"], r1["descartados"], r2["novos"], r2["duplicatas_bloqueadas"]), (1, 2, 0, 1))
        self.assertEqual((r1["recuperacao"]["situacao"], r1["recuperacao"]["tentativa"]), ("concluida", 2))
        ev, = sb.linhas("events")
        self.assertEqual((ev["carteira_id"], ev["status_editorial"], ev["data_publicacao"]), ("carteira0", "em_apuracao", "2026-12-30"))
        self.assertEqual([m["carteira_id"] for m in sb.linhas("carteira_membros")], ["carteira1"])
        self.assertIn("campos_pontuacao_regra", {e["campo_sustentado"] for e in sb.linhas("evidencias")})
        r1, r2 = self.executar(sb, Site(calendario("2026-12-30"), d2026_12_30=envelope("2026-12-30")), ed, date(2026, 12, 31))
        self.assertEqual((r1["identicos"], len(sb.linhas("events")), len(sb.linhas("carteira_membros"))), (1, 1, 1))

    def test_relevancia_vem_da_consequencia_e_nao_do_tipo(self):
        cfg, faixas = DADOS["regras"][0]["config"], {"A": 80, "B": 60, "C": 35}
        neutra = """DECRETO Nº 50.001, DE 29 DE DEZEMBRO DE 2026.
Institui programa voluntário de apoio à conservação dos recursos hídricos em área de preservação permanente.
DECRETA:
Art. 1º – Fica instituído o programa."""
        rs = dc.registros(edicao(DECRETO, neutra), "2026-12-30", CAPTURA, "u", "h", False)
        a, b = (motor_regras.avaliar(cfg, r.campos, faixas, HOJE) for r in rs)
        self.assertEqual((a.situacao, a.prioridade, a.componentes["impacto"]["resultado"]), ("selecionado", "A", "comprovado"))
        self.assertEqual((b.situacao, b.pontos, b.prioridade), ("selecionado", 0.0, "D"))


if __name__ == "__main__":
    unittest.main()
