"""O evento precisa sair do coletor com a carteira da execução (senão aparece como "Sem carteira" na Fila).
Sem rede e sem banco. Rodar (a partir de coletores/comum): python -m unittest -v test_carteira_evento.py"""
import importlib
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import escopo  # noqa: E402

EXEC, CART, EMP = "exec-1", "cart-mineracao", "emp-1"


class Q:
    def __init__(self, sb, tabela):
        self.sb, self.t, self.f, self.op, self.p = sb, tabela, {}, "select", None
    def select(self, *_): return self
    def eq(self, k, v): self.f[k] = v; return self
    def limit(self, *_): return self
    def insert(self, p): self.op, self.p = "insert", p; return self
    def update(self, p): self.op, self.p = "update", p; return self
    def execute(self):
        class R: data = []
        r = R()
        linhas = self.sb.tabelas.setdefault(self.t, [])
        if self.op == "select":
            r.data = [x for x in linhas if all(x.get(k) == v for k, v in self.f.items())]
        elif self.op == "insert":
            novo = {"id": f"{self.t}-{len(linhas)+1}", **self.p}; linhas.append(novo); r.data = [novo]
        else:
            for x in linhas:
                if all(x.get(k) == v for k, v in self.f.items()): x.update(self.p)
        return r


class SB:
    def __init__(self, eventos=()):
        self.tabelas = {"execucoes": [{"id": EXEC, "carteira_id": CART}], "events": [dict(e) for e in eventos]}
    def table(self, t): return Q(self, t)


def db_writer(modulo):
    pasta = os.path.join(os.path.dirname(AQUI), modulo)
    for n in ("db_writer", "signals", "scoring", "checklist_editorial", "classificacao_scm"):
        sys.modules.pop(n, None)
    sys.path.insert(0, pasta)
    try:
        return importlib.import_module("db_writer")
    finally:
        sys.path.remove(pasta)


class TestCarteiraNoEvento(unittest.TestCase):
    def setUp(self):
        escopo._CARTEIRA_POR_EXECUCAO.clear()

    def casos(self):
        return [("m8_acidentes", "upsert_evento"), ("m6_outorgas", "upsert_evento"),
                ("m9a_movimentacoes", "upsert_caso_editorial")]

    def test_evento_novo_nasce_com_a_carteira_da_execucao(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB()
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "x"}, EXEC, empresa_id=EMP)
                self.assertEqual(sb.tabelas["events"][0]["carteira_id"], CART)

    def test_evento_antigo_sem_carteira_ganha_a_carteira(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB([{"id": "e1", "id_evento": "EV-1", "empresa_id": EMP, "carteira_id": None, "titulo_fato": "x"}])
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "x"}, EXEC, empresa_id=EMP)
                self.assertEqual(sb.tabelas["events"][0]["carteira_id"], CART)

    def test_evento_que_ja_tem_carteira_nao_e_trocado(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB([{"id": "e1", "id_evento": "EV-1", "empresa_id": EMP, "carteira_id": "outra", "titulo_fato": "x"}])
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "x"}, EXEC, empresa_id=EMP)
                self.assertEqual(sb.tabelas["events"][0]["carteira_id"], "outra")

    def test_evento_novo_nasce_com_a_fonte_da_coleta(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB()
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "x"}, EXEC, empresa_id=EMP, fonte_id="F1")
                self.assertEqual(sb.tabelas["events"][0]["fonte_id"], "F1")

    def test_evento_existente_nao_tem_a_fonte_trocada(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB([{"id": "e1", "id_evento": "EV-1", "empresa_id": EMP, "fonte_id": "outra", "titulo_fato": "x"}])
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "y"}, EXEC, empresa_id=EMP, fonte_id="F1")
                self.assertEqual(sb.tabelas["events"][0]["fonte_id"], "outra")

    def test_reprocessar_nao_apaga_a_revisao(self):
        for modulo, fn in self.casos():
            with self.subTest(modulo=modulo):
                sb = SB([{"id": "e1", "id_evento": "EV-1", "empresa_id": EMP, "carteira_id": CART, "titulo_fato": "x",
                          "status_editorial": "pronto_para_publicar", "revisao_humana": "Dispensada pela IA"}])
                getattr(db_writer(modulo), fn)(sb, "EV-1", {"titulo_fato": "y", "status_editorial": "em_apuracao",
                                                            "revisao_humana": "Pendente"}, EXEC, empresa_id=EMP)
                ev = sb.tabelas["events"][0]
                self.assertEqual((ev["status_editorial"], ev["revisao_humana"], ev["titulo_fato"]),
                                 ("pronto_para_publicar", "Dispensada pela IA", "y"))
                self.assertEqual([a["campo_alterado"] for a in sb.tabelas["auditoria_correcoes"]], ["titulo_fato"])

    def test_m9a_ainda_arquiva_o_evento_que_acabou_de_criar(self):
        dbw = db_writer("m9a_movimentacoes")
        sb = SB()
        dbw.upsert_caso_editorial(sb, "EV-1", {"status_editorial": "em_apuracao"}, EXEC, empresa_id=EMP)
        dbw.upsert_caso_editorial(sb, "EV-1", {"status_editorial": "arquivado"}, EXEC, empresa_id=EMP, recem_criado=True)
        self.assertEqual(sb.tabelas["events"][0]["status_editorial"], "arquivado")


if __name__ == "__main__":
    unittest.main()
