"""Rotina de produção com banco e IA falsos: nenhuma rede, nenhuma chamada paga."""
import io
import json
import re
import unittest
import urllib.error
from pathlib import Path

import producao_diaria as pd

RASCUNHO = {"ok": True, "execucao_id": "ex", "chamou_provider": True, "resposta": {"proposta_abordagem": {"rascunho_pre_release": "Texto."}}}


class Banco:
    def __init__(self, plano, textos=0, ias=0, modulo="M6_outorgas", quebra=()):
        self.plano, self.fila, self.fechadas, self.chamadas = plano, {"texto_simples": textos, "ia": ias}, [], []
        self.modulo, self.quebra, self.n = modulo, quebra, 0

    def __call__(self, nome, p):
        self.chamadas.append(nome)
        if nome in self.quebra:
            raise RuntimeError("caiu")
        if nome == "producao_planejar":
            return self.plano
        if nome == "producao_reservar":
            r = p["p_responsavel"]
            if self.fila[r] <= 0:
                return None
            self.fila[r] -= 1
            self.n += 1
            return {"id": f"t{self.n}", "fato": {"modulo": self.modulo}}
        if nome == "producao_texto_simples":
            return {"situacao": "aguardando_editor"}
        if nome == "producao_encerrar":
            self.fechadas.append((p["p_situacao"], p["p_resultado"].get("motivo"), p.get("p_execucao")))
            return {}
        raise AssertionError(nome)


PILOTO = {"situacao": "planejada", "modo": "piloto", "criadas": {"ia": 2}}


def rodar(b, ia=lambda t, p: RASCUNHO):
    return pd.rodar_carteira(b, ia, {"m6": "M6_ANALISE_EDITORIAL_V6"}, "c")


class Producao(unittest.TestCase):
    def test_desligada_simulacao_e_interrompida_nao_executam_nada(self):
        for plano in ({"situacao": "desligada"}, {"situacao": "planejada", "modo": "simulacao"}, {"situacao": "interrompida", "modo": "piloto", "motivo": "falhas_seguidas"}):
            b = Banco(plano, 3, 3)
            self.assertEqual(rodar(b, lambda *a: self.fail("chamou a IA"))["feito"], {})
            self.assertEqual(b.chamadas, ["producao_planejar"])

    def test_piloto_faz_o_texto_simples_e_depois_a_ia(self):
        b = Banco(PILOTO, 2, 1)
        self.assertEqual(rodar(b)["feito"], {"texto_simples:aguardando_editor": 2, "ia:aguardando_editor": 1})
        self.assertEqual(b.fechadas, [("aguardando_editor", None, "ex")])

    def test_orcamento_acabou_devolve_a_tarefa_e_para(self):
        b, pedidos = Banco(PILOTO, 0, 5), []
        r = rodar(b, lambda t, p: pedidos.append(t) or {"ok": False, "code": "orcamento_excedido", "chamou_provider": False, "execucao_id": "bloq"})
        self.assertEqual((len(pedidos), b.fechadas), (1, [("na_fila", "orcamento_excedido", None)]))
        self.assertEqual(r["feito"]["ia_parou:orcamento_excedido"], 1)

    def test_resposta_sem_rascunho_nao_conta_como_materia(self):
        self.assertEqual(pd.desfecho_ia({"ok": True, "execucao_id": "e", "resposta": {"proposta_abordagem": {"rascunho_pre_release": None}}})[0], "recusada")

    def test_resposta_reaproveitada_vale(self):
        self.assertEqual(pd.desfecho_ia({"ok": True, "execucao_id": "e", "texto": json.dumps(RASCUNHO["resposta"])})[0], "aguardando_editor")
        self.assertEqual(pd.desfecho_ia({"ok": True, "execucao_id": "e", "texto": "quebrado"})[0], "recusada")

    def test_resposta_invalida_e_queda_sao_falha_e_nao_voltam_para_a_fila(self):
        self.assertEqual(pd.desfecho_ia({"ok": False, "code": "resposta_invalida", "chamou_provider": True, "execucao_id": "e"}), ("falhou", {"motivo": "resposta_invalida"}, "e", False))
        b = Banco(PILOTO, 0, 2)
        def cai(t, p):
            raise TimeoutError()
        rodar(b, cai)
        self.assertEqual([f[0] for f in b.fechadas], ["falhou", "falhou"])

    def test_dispensa_do_servidor_nao_e_falha(self):
        self.assertEqual(pd.desfecho_ia({"ok": False, "code": "pre_ia_fato_historico", "chamou_provider": False})[0], "recusada")

    def test_modulo_sem_prompt_nao_chama(self):
        b = Banco(PILOTO, 0, 1, modulo="M7_copam_cmi")
        rodar(b, lambda *a: self.fail("chamou a IA"))
        self.assertEqual(b.fechadas[0][:2], ("falhou", "sem_prompt_para_o_modulo"))

    def test_erro_ao_fechar_para_a_rodada_de_ia(self):
        b, n = Banco(PILOTO, 0, 5, quebra=("producao_encerrar",)), []
        rodar(b, lambda t, p: n.append(t) or RASCUNHO)
        self.assertEqual(len(n), 1)

    def test_erro_num_texto_nao_derruba_os_outros(self):
        b = Banco(PILOTO, 2, 0, quebra=("producao_texto_simples",))
        self.assertEqual(rodar(b)["feito"], {"texto_simples:falhou": 2})

    def test_chamada_leva_so_a_tarefa_e_recusa_http_vira_resposta(self):
        visto = {}
        def abrir(req, timeout):
            visto.update(corpo=json.loads(req.data), url=req.full_url, rotina=req.get_header("X-radar-rotina"))
            raise urllib.error.HTTPError(req.full_url, 429, "x", {}, io.BytesIO(b'{"ok":false,"code":"orcamento_excedido"}'))
        self.assertEqual(pd.chamar_ia("https://b/", "k", "t1", "P", abrir)["code"], "orcamento_excedido")
        self.assertEqual(visto, {"corpo": {"tarefa_id": "t1", "prompt": "P"}, "url": "https://b/functions/v1/executar-ai", "rotina": "1"})

    def test_banco_sem_a_migracao_avisa_e_nao_quebra(self):
        class SB:
            def rpc(self, *_):
                raise RuntimeError("{'code': 'PGRST202', 'message': 'Could not find the function'}")
        with self.assertRaises(pd.NaoInstalado):
            pd.criar_rpc(SB())("producao_planejar", {})

    def test_resumo_publico_so_tem_contagem(self):
        md = pd.resumo_md("X", [{"plano": PILOTO, "feito": {"ia:falhou": 1}}], {"novos": [{"tipo": "coleta_com_falha", "resumo": "FONTE SECRETA"}], "encerrados": [], "abertos": 2})
        self.assertNotIn("SECRETA", md)
        self.assertIn("coleta_com_falha 1", md)

    def test_workflows_so_ligam_por_variavel(self):
        pasta = Path(__file__).parents[2] / ".github" / "workflows"
        self.assertRegex((pasta / "radar_diario.yml").read_text(encoding="utf-8"), r"producao_automatica:[\s\S]*?if: [^\n]*vars\.RADAR_PRODUCAO == 'ligada'")
        regras = (pasta / "coletor_regras.yml").read_text(encoding="utf-8")
        self.assertRegex(regras, r"planejar:\n\s+if: [^\n]*vars\.RADAR_REGRAS_AGENDA == 'ligada' && vars\.RADAR_REGRAS_ORIGEM == 'supabase'")
        self.assertFalse(re.search(r"OPENAI|sk-", regras))


if __name__ == "__main__":
    unittest.main()
