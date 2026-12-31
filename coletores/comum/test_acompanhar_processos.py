"""DJEN: publicação nova entra no mesmo dossiê uma vez; histórico fica fora; resposta estranha ou bloqueio nunca vira "sem novidade"."""
import json, os, sys, unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import acompanhar_processos as ap  # noqa: E402
from banco_falso import Banco  # noqa: E402

N, E1 = "1002348-61.2025.8.13.0518", "empresa-1"


def item(h="h1", data="2027-01-10", tipo="Ato ordinatório", texto="<table><tr><td>ADVOGADO(A) FULANO</td></tr></table><p>Manifestem-se sobre as provas.</p>", **k):
    return {"numero_processo": "10023486120258130518", "data_disponibilizacao": data, "hash": h, "tipoDocumento": tipo, "tipoComunicacao": "Intimação",
            "nomeOrgao": "1ª Vara Cível da Comarca de Poços de Caldas", "texto": texto, "link": "https://eproc1g.tjmg.jus.br/doc?" + h, "ativo": True, "data_cancelamento": None, "motivo_cancelamento": None, **k}


def resposta(*itens, count=None, **k):
    return lambda *_: json.dumps({"status": "success", "count": len(itens) if count is None else count, "items": list(itens), **k})


class ComRpc(Banco):
    def __init__(self, fila, **k):
        super().__init__(**k)
        self.fila, self.chamadas = fila, []

    def rpc(self, nome, params):
        self.chamadas.append((nome, params))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data={"acompanhamento_a_ler": self.fila, "acompanhamento_sugerir": {"eventos": 0}}.get(nome)))


def banco(n=1):
    fila = [{"id": f"p{i}", "event_id": "ev", "orgao": "TJMG", "processo": N, "chave": "x", "desde": "2026-12-31", "carteira_id": "c5"} for i in range(n)]
    return ComRpc(fila, events=[{"id": "ev", "id_evento": "tce-1", "empresa_id": E1, "data_evento": "2026-12-15", "status_editorial": "em_apuracao", "created_at": "2026-12-31", "titulo_fato": "T"}])


class TestLeitura(unittest.TestCase):
    def ler(self, f, desde="2026-12-31"):
        return ap.ler_djen("TJMG", N, desde, f)

    def test_ato_sem_nomes_de_advogado_e_com_marco_certo(self):
        a, b = self.ler(resposta(item("h2", "2027-01-11", "Decisão"), item()))
        self.assertEqual((a.tipo_marco, b.tipo_marco, a.data), ("publicacao", "decisao", "2027-01-10"))
        self.assertNotIn("FULANO", a.trecho)
        self.assertIn("Manifestem-se sobre as provas.", a.trecho)

    def test_anterior_ao_acompanhamento_fica_fora_e_cancelamento_posterior_entra(self):
        velho = item(data="2026-11-30")
        self.assertEqual(self.ler(resposta(velho)), [])
        (c,) = self.ler(resposta({**velho, "ativo": False, "data_cancelamento": "2027-01-05"}))
        self.assertIn("CANCELADA", c.trecho)

    def test_resposta_estranha_incompleta_ou_de_outro_processo_falha(self):
        for f in (resposta(status="error"), lambda *_: "[]", resposta(item(), count=60), resposta(item(numero_processo="1")), resposta(item(data_disponibilizacao=None))):
            with self.assertRaises(ap.FonteMudou):
                self.ler(f)
        with self.assertRaises(ValueError):
            ap.ler_djen("TCE-MG", "1.217.836", "2026-12-31", resposta())


class TestRotina(unittest.TestCase):
    def test_entra_no_mesmo_evento_uma_vez_e_nada_do_evento_muda(self):
        b = banco()
        antes = dict(b.linhas("events")[0])
        self.assertEqual(ap.rodar(b, E1, resposta(item()))["novos"], 1)
        self.assertEqual(ap.rodar(b, E1, resposta(item()))["novos"], 0)
        self.assertEqual([len(b.linhas(t)) for t in ("events", "evidencias", "timeline_processual", "documentos")], [1, 1, 1, 1])
        self.assertEqual((b.linhas("events")[0], b.linhas("timeline_processual")[0]["event_id"]), (antes, "ev"))
        self.assertEqual(b.linhas("apuracao_editorial"), [])      # ler não é conferir

    def test_bloqueio_e_registrado_como_falha_e_nao_como_sem_novidade(self):
        def nega(*_):
            raise ap.acesso.BarreiraDeAcesso("barreira", "acesso_negado", {})
        b = banco(2)
        t = ap.rodar(b, E1, nega)
        self.assertEqual((t["lidos"], t["erros"], b.linhas("execucoes")[0]["status_final"]), (0, 2, "falha"))
        self.assertTrue(all(p["p_falha"] for n, p in b.chamadas if n == "acompanhamento_lido"))

    def test_sem_processo_a_ler_nao_abre_execucao(self):
        b = banco(0)
        ap.rodar(b, E1, resposta())
        self.assertEqual(b.linhas("execucoes"), [])


if __name__ == "__main__":
    unittest.main()
