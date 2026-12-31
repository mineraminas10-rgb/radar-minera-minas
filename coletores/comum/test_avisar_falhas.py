"""Aviso de leitura que falhou: abre uma vez, soma na repetição, fecha com a leitura boa e não mexe em mais nada."""
import os, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import avisar_falhas as af  # noqa: E402
from banco_falso import Banco  # noqa: E402

E1 = "empresa-1"
# nomes e resultados da rodada real de 31/12/2026 (52935715380)
JOBS = [{"name": n, "conclusion": c} for n, c in (
    ("conferir_dia", "success"), ("validar_cartas", "success"), ("casos_prioritarios (MINERAMINAS)", "failure"), ("planejar", "success"),
    ("coletar (MINERAMINAS, direitos-minerarios, M9A, 60) / MINERAMINAS - direitos-minerarios", "failure"),
    ("coletar (MINERAMINAS, outorgas-agua, M6, 30) / MINERAMINAS - outorgas-agua", "success"),
    ("coletar (MINERAMINAS, acidentes-ambientais, M8, 30) / MINERAMINAS - acidentes-ambientais", "success"),
    ("producao_automatica (MINERAMINAS)", "success"), ("reavaliacao_pos_ia", "skipped"), ("avisar_falhas (MINERAMINAS)", None))]


def rodada(n):
    return {"rodada": f"{n}.1", "inicio": "2026-12-31T09:00:01Z", "link": "https://x"}


class TestAvisos(unittest.TestCase):
    def test_rodada_real_de_31_12(self):
        self.assertEqual(af.resultados(JOBS, "MINERAMINAS"),
                         {"preparo": True, "casos-prioritarios": False, "direitos-minerarios": False, "outorgas-agua": True, "acidentes-ambientais": True})
        self.assertEqual(af.resultados(JOBS, "PODERMINAS"), {"preparo": True})      # falha de uma empresa não aparece na outra

    def test_carta_invalida_vira_aviso_e_o_que_nao_rodou_nao_conta(self):
        self.assertEqual(af.resultados([{"name": "validar_cartas", "conclusion": "failure"}, {"name": "planejar", "conclusion": "skipped"},
                                        {"name": "coletar", "conclusion": "skipped"}], "MINERAMINAS"), {"preparo": False})

    def test_abre_soma_e_fecha_com_prova(self):
        sb = Banco(operacao_incidentes=[{"id": "outro", "empresa_id": E1, "tipo": "coleta_com_falha", "alvo": "radar_diario", "ocorrencias": 1, "encerrado_em": None}])
        ruim = {"direitos-minerarios": False, "outorgas-agua": True}
        self.assertEqual(af.registrar(sb, E1, ruim, rodada(1))["abertos"], ["direitos-minerarios"])
        self.assertEqual(af.registrar(sb, E1, ruim, rodada(1)), {"abertos": [], "repetidos": [], "encerrados": []})   # a mesma rodada não soma
        self.assertEqual(af.registrar(sb, E1, ruim, rodada(2))["repetidos"], ["direitos-minerarios"])
        i = sb.linhas("operacao_incidentes")[1]
        self.assertEqual((i["resumo"], i["ocorrencias"], i["gravidade"], len(sb.linhas("operacao_incidentes"))), ("ANM (direitos minerários)", 2, "alta", 2))
        self.assertEqual(af.registrar(sb, E1, {"outorgas-agua": True}, rodada(3))["encerrados"], [])       # não rodou: continua aberto
        self.assertEqual(af.registrar(sb, E1, {"direitos-minerarios": True}, rodada(4))["encerrados"], ["direitos-minerarios"])
        self.assertTrue(i["encerrado_em"] and i["prova_da_volta"]["rodada"] == "4.1")
        self.assertIsNone(sb.linhas("operacao_incidentes")[0]["encerrado_em"])       # aviso de outra rotina não é tocado
        self.assertEqual({t for t, *_ in sb.gravadas + sb.alteradas}, {"operacao_incidentes"})

    def test_site_complementar_fora_do_ar(self):
        sb = Banco(execucoes=[{"id": "x", "empresa_id": E1, "versao_coletor": "casos-prioritarios-v1", "inicio": "2026-12-31T09:01:00+00:00",
                               "totais": {"avisos": ["TCE-MG: FonteMudou: Untrusted Connection"]}}])
        self.assertEqual(af.complementares(sb, E1, "2026-12-31T09:00:01Z"), ["TCE-MG"])
        self.assertIsNone(af.complementares(sb, E1, "2027-01-01T09:00:01Z"))
        af.registrar(sb, E1, {}, rodada(1), ["TCE-MG"])
        i = sb.linhas("operacao_incidentes")[0]
        self.assertEqual((i["resumo"], i["gravidade"]), ("Leituras complementares dos casos prioritários: TCE-MG", "aviso"))
        self.assertEqual(af.registrar(sb, E1, {}, rodada(2), [])["encerrados"], ["complementares"])

    def test_processo_acompanhado_que_nao_foi_lido(self):
        job = [{"name": "acompanhar_processos (MINERAMINAS)", "conclusion": "success"}]
        self.assertEqual(af.resultados(job, "MINERAMINAS"), {"processos-acompanhados": True})
        self.assertEqual(af.resultados([{**job[0], "conclusion": "skipped"}], "MINERAMINAS"), {})      # desligada: nem consulta o banco nem avisa
        p = {"empresa_id": E1, "orgao": "TJMG", "processo": "1", "estado": "acompanhando", "falha": "BarreiraDeAcesso"}
        sb = Banco(processos_acompanhados=[p, {**p, "processo": "2", "falha": None}, {**p, "processo": "3", "estado": "encerrado"}, {**p, "processo": "4", "empresa_id": "empresa-2"}])
        self.assertEqual(af.processos_com_falha(sb, E1), ["TJMG 1"])
        self.assertEqual(af.registrar(sb, E1, {"processos-acompanhados": True}, rodada(1), None, ["TJMG 1"])["abertos"], ["processos-acompanhados"])
        i = sb.linhas("operacao_incidentes")[0]
        self.assertEqual((i["resumo"], i["gravidade"]), ("Processos acompanhados (Diário de Justiça): TJMG 1", "alta"))
        self.assertEqual(af.registrar(sb, E1, {"processos-acompanhados": True}, rodada(2), None, [])["encerrados"], ["processos-acompanhados"])


if __name__ == "__main__":
    unittest.main()
