"""Sessões, emendas e votações. Dados fictícios; os casos reais de referência ficam fora do repositório."""
import copy
import unittest
from datetime import date

import emendas
import sessoes
import votacoes

CFG = {"chave": ["id"], "casa": "casa", "inicio": "data", "situacao": "sit", "resultado": "res",
       "situacoes": {"prevista": ["Convocada"], "cancelada": ["Cancelada"], "realizada": ["Encerrada"]}}
CAMPOS = {"id", "casa", "data", "sit", "res"}


def s(i, dia, sit="Convocada", casa="CD", res=None):
    return {"id": i, "casa": casa, "data": dia, "sit": sit, "res": res}


def ler(regs, antes, dia, completa=True):
    return sessoes.conferir(CFG, regs, antes, date.fromisoformat(dia), completa)


def tipos(r):
    return [a["tipo"] for a in r["alertas"]]


class TestSessoes(unittest.TestCase):
    def test_caminho_completo_ate_o_resultado(self):
        r1 = ler([s(1, "2026-03-10T10:00")], [], "2026-03-09")
        self.assertEqual(r1["resumo"], {"prevista": 1})
        r2 = ler([s(1, "2026-03-10T10:00", "Encerrada")], r1["itens"], "2026-03-10")
        self.assertEqual((r2["resumo"], list(r2["itens"][0]["conferencias"])), ({"realizada_documentos_pendentes": 1}, ["fechamento"]))
        r3 = ler([s(1, "2026-03-10T10:00", "Encerrada", res="Aprovado")], r2["itens"], "2026-03-11")
        r4 = ler([s(1, "2026-03-10T10:00", "Encerrada", res="Aprovado")], r3["itens"], "2026-03-13")
        c = r4["itens"][0]["conferencias"]
        self.assertEqual([(k, v["estado"]) for k, v in c.items()], [("fechamento", "realizada_documentos_pendentes"),
                         ("D+1", "realizada_com_resultado"), ("D+3", "realizada_com_resultado")])
        self.assertEqual(ler([], r4["itens"], "2026-03-14")["itens"], [])   # conferida: sai sem alerta

    def test_remarcada_cancelada_e_vencida(self):
        antes = ler([s(1, "2026-03-10"), s(2, "2026-03-10"), s(3, "2026-03-10")], [], "2026-03-09")["itens"]
        r = ler([s(1, "2026-03-20"), s(2, "2026-03-10", "Cancelada"), s(3, "2026-03-10")], antes, "2026-03-12")
        self.assertEqual({i["chave"]: i["estado"] for i in r["itens"]},
                         {"CD|1": "remarcada", "CD|2": "cancelada_oficialmente", "CD|3": "prevista"})
        self.assertEqual(sorted(tipos(r)), ["sessao_remarcada", "sessao_vencida_sem_desfecho"])

    def test_reuniao_ausente_nao_vira_cancelada(self):
        antes = ler([s(1, "2026-03-10")], [], "2026-03-09")["itens"]
        r = ler([], antes, "2026-03-10")
        self.assertEqual((r["itens"][0]["estado"], tipos(r), r["zero_confirmado"]), ("prevista", ["sessao_sumiu_da_agenda"], False))
        self.assertEqual(tipos(ler([], antes, "2026-03-10", completa=False)), [])   # leitura truncada não acusa sumiço
        self.assertEqual(tipos(ler([], r["itens"], "2026-03-25")), ["sessao_encerrada_sem_resultado"])

    def test_casa_faz_parte_da_chave(self):
        r = ler([s(9, "2026-03-10", "Encerrada", "CD", "x"), s(9, "2026-03-10", "Encerrada", "SF")], [], "2026-03-10")
        self.assertEqual([(i["chave"], i["estado"]) for i in r["itens"]],
                         [("CD|9", "realizada_com_resultado"), ("SF|9", "realizada_documentos_pendentes")])

    def test_zero_so_quando_a_leitura_terminou(self):
        self.assertTrue(ler([], [], "2026-03-10")["zero_confirmado"])
        self.assertFalse(ler([], [], "2026-03-10", completa=False)["zero_confirmado"])

    def test_fonte_fora_guarda_o_que_era_esperado(self):
        antes = ler([s(1, "2026-03-10")], [], "2026-03-09")["itens"]
        r = sessoes.fonte_fora(antes, "HTTP 503")
        self.assertEqual((r["itens"][0]["estado"], r["itens"][0]["ultimo_estado"]), ("fonte_indisponivel", "prevista"))

    def test_situacao_nova_da_fonte_avisa(self):
        self.assertEqual(tipos(ler([s(1, "2026-03-10", "Suspensa")], [], "2026-03-09")), ["situacao_desconhecida"])

    def test_situacao_em_dois_campos_e_resultado_negado(self):
        cfg = {**CFG, "situacao": ["desc", "ocorreu"], "situacoes": {"prevista": ["N/N"], "cancelada": ["S/N"], "realizada": ["N/S"]}}
        self.assertEqual(sessoes.erros(cfg, CAMPOS | {"desc", "ocorreu"}), [])
        base = {"casa": "AL", "data": "2026-03-10"}
        r = sessoes.conferir(cfg, [{**base, "id": 1, "desc": "N", "ocorreu": "S", "res": "N"}, {**base, "id": 2, "desc": "S", "ocorreu": "N"},
                                   {**base, "id": 3, "desc": "N", "ocorreu": "S", "res": "S"}], [], date(2026, 3, 10))
        self.assertEqual([i["estado"] for i in r["itens"]],
                         ["realizada_documentos_pendentes", "cancelada_oficialmente", "realizada_com_resultado"])

    def test_nao_realizada_e_desfecho_oficial(self):
        cfg = {**CFG, "situacoes": {**CFG["situacoes"], "nao_realizada": ["Não Realizada"]}}
        self.assertEqual(sessoes.erros(cfg, CAMPOS), [])
        r = sessoes.conferir(cfg, [s(1, "2026-03-10", "Não realizada")], [], date(2026, 3, 11))
        self.assertEqual((r["resumo"], r["alertas"]), ({"nao_realizada": 1}, []))
        self.assertEqual(sessoes.conferir(cfg, [], r["itens"], date(2026, 3, 12))["itens"], [])

    def test_validacao(self):
        self.assertEqual(sessoes.erros(CFG, CAMPOS), [])
        for mudar in ({"casa_fixa": "CD"}, {"inicio": "x"}, {"situacoes": {}}, {"chave": []}, {"extra": 1}, {"resultado": "nada"}):
            self.assertTrue(sessoes.erros({**copy.deepcopy(CFG), **mudar}, CAMPOS), mudar)


def lanc(etapa, valor, doc="NE1", **k):
    return emendas.Lancamento(emenda="9001", exercicio=2030, etapa=etapa, centavos=emendas.centavos(valor), fonte="F", documento=doc, **k)


class TestEmendas(unittest.TestCase):
    def test_etapas_nunca_se_somam(self):
        e = emendas.livro([lanc("empenhado", "100,00"), lanc("liquidado", "80,00"), lanc("pago", "50,00"),
                           lanc("rap_pago", "10,00", exercicio_financeiro=2031)])["2030/9001"]
        self.assertEqual(e["documento"], {"empenhado": 10000, "liquidado": 8000, "pago": 5000, "rap_pago": 1000})
        self.assertEqual((e["desembolso"]["centavos"], e["desembolso"]["parcelas"]), (6000, {"pago": 5000, "rap_pago": 1000}))

    def test_reler_nao_duplica_e_linha_igual_avisa(self):
        a, b = lanc("indicado", "10,00", "ATA", linha="1"), lanc("indicado", "10,00", "ATA", linha="2")
        e = emendas.livro([a, b, a, b])["2030/9001"]
        self.assertEqual((e["documento"]["indicado"], e["lancamentos"]), (2000, 2))
        self.assertEqual([x["tipo"] for x in e["alertas"]], ["linhas_iguais_no_mesmo_documento"])

    def test_total_e_documentos_ficam_lado_a_lado(self):
        e = emendas.livro([lanc("pago", "30,00", "OB1"), lanc("pago", "90,00", "OB2"), lanc("pago", "100,00", "ARQ", nivel="total")])["2030/9001"]
        self.assertEqual((e["total"]["pago"], e["documento"]["pago"], e["desembolso"]["centavos"]), (10000, 12000, 10000))
        self.assertEqual([x["tipo"] for x in e["alertas"]], ["documentos_acima_do_total"])

    def test_exercicios_diferentes_sao_emendas_diferentes(self):
        outro = emendas.Lancamento("9001", 2031, "indicado", 500, "F", "ATA31")
        self.assertEqual(sorted(emendas.livro([lanc("indicado", "1,00"), outro])), ["2030/9001", "2031/9001"])

    def test_linha_da_cgu(self):
        linha = {"Código da Emenda": "203090010001", "Ano da Emenda": "2030", "Valor Empenhado": "1.000,50", "Valor Pago": "0,00", "Município": "X"}
        l = emendas.da_cgu(linha, "arquivo")
        self.assertEqual({(x.emenda, x.exercicio) for x in l}, {("90010001", 2030)})
        self.assertEqual([(x.etapa, x.centavos, x.nivel) for x in l], [("empenhado", 100050, "total"), ("pago", 0, "total")])

    def test_lacuna_nao_e_zero(self):
        frases = emendas.leitura(emendas.livro([lanc("indicado", "1.500,00", "ATA")])["2030/9001"])
        self.assertIn("R$ 1.500,00 indicados a beneficiários (não é pagamento).", frases)
        self.assertIn("Lacuna: sem prova de pagamento.", frases)

    def test_valor_ilegivel_e_erro(self):
        for v in ("", None, "a definir", True):
            with self.assertRaises(emendas.LancamentoInvalido):
                emendas.centavos(v)
        self.assertEqual([emendas.centavos(v) for v in ("R$ 1.234,56", 1234.56, "1.234", "0.1")], [123456, 123456, 123400, 10])


class TestVotacoes(unittest.TestCase):
    @staticmethod
    def votos(n, valor, uf="AA", de=0):
        return [{"n": f"P{i}", "v": valor, "uf": uf} for i in range(de, de + n)]

    def test_placar_por_casa_e_veto(self):
        cam = votacoes.placar(self.votos(300, "Não") + self.votos(20, "Sim", "BB", 300) + self.votos(1, "Não"), "v", "n", "uf", "bb")
        sen = votacoes.placar(self.votos(40, "Não"), "v", "n", "uf")
        self.assertEqual((cam["votos"], cam["total"], cam["repetidos"], cam["da_uf"]), ({"Não": 300, "Sim": 20}, 320, ["P0"], {"Sim": 20}))
        r = votacoes.veto(cam, sen, "Rejeitado")      # Senado sem maioria: a conta não fecha com o oficial
        self.assertEqual((r["calculado"], r["confere"]), ("Mantido", False))
        self.assertTrue(votacoes.veto(cam, votacoes.placar(self.votos(41, "Não"), "v", "n"), "Rejeitado")["confere"])


if __name__ == "__main__":
    unittest.main()
