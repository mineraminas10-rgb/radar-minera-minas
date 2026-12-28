"""CPF completo não pode chegar ao banco por nenhum coletor. Números fictícios."""
import importlib
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import novidades
from dados_pessoais import sem_cpf

CPF, OCULTO = "111.222.333-44", "***.222.333-**"


class _Resposta:
    def __init__(self, data):
        self.data = data


class _Tabela:
    def __init__(self, banco, nome):
        self.banco, self.nome, self.nova = banco, nome, None

    def insert(self, linha):
        self.nova = {**linha, "id": f"{self.nome}-{len(self.banco.linhas(self.nome)) + 1}"}
        return self

    def __getattr__(self, _):
        return lambda *a, **k: self

    def execute(self):
        if self.nova:
            self.banco.linhas(self.nome).append(self.nova)
            return _Resposta([self.nova])
        return _Resposta(list(self.banco.linhas(self.nome)))


class Banco:
    def __init__(self):
        self.tabelas = {}

    def linhas(self, nome):
        return self.tabelas.setdefault(nome, [])

    def table(self, nome):
        return _Tabela(self, nome)

    def trechos(self):
        return [x["trecho_literal"] for t in ("evidencias", "timeline_processual") for x in self.linhas(t)]


def _escritor(modulo):
    """Cada coletor tem o seu db_writer: carrega o do módulo pedido."""
    pasta = os.path.join(AQUI, "..", modulo)
    for nome in ("db_writer", "discovery", "scoring", "classificacao_scm"):
        sys.modules.pop(nome, None)
    sys.path.insert(0, pasta)
    try:
        return importlib.import_module("db_writer")
    finally:
        sys.path.remove(pasta)
        for nome in ("db_writer", "discovery", "scoring", "classificacao_scm"):
            sys.modules.pop(nome, None)


class SemCpf(unittest.TestCase):
    def test_esconde_e_mantem_o_tamanho(self):
        self.assertEqual(sem_cpf(f"a {CPF}, b {CPF}."), f"a {OCULTO}, b {OCULTO}.")
        self.assertEqual(len(sem_cpf(CPF)), len(CPF))

    def test_nao_mexe_em_cnpj_processo_nem_vazio(self):
        for t in ("12.345.678/0001-90", "830.123/2020", "11122233344", "", None):
            self.assertEqual(sem_cpf(t), t)


class Coletores(unittest.TestCase):
    def conferir(self, banco, quantos):
        self.assertEqual(len(banco.trechos()), quantos)
        for t in banco.trechos():
            self.assertNotIn(CPF, t)
            self.assertIn(OCULTO, t)

    def test_m6(self):
        b = Banco()
        _escritor("m6_outorgas").gravar_evidencia(b, "e", None, f"Outorgado {CPF}")
        self.conferir(b, 1)

    def test_m7_mascara_e_nao_duplica(self):
        b, w = Banco(), _escritor("m7_copam")
        w.garantir_evidencia(b, "e", "d", "c", f"Requerente {CPF}", "emp")
        self.assertFalse(w.garantir_evidencia(b, "e", "d", "c", f"Requerente {CPF}", "emp")[1])
        self.conferir(b, 1)

    def test_m8(self):
        b, w = Banco(), _escritor("m8_acidentes")
        w.gravar_evidencia(b, "e", None, f"Condutor {CPF}")
        w.gravar_evidencias_campo(b, "e", None, [{"campo": "descricao_literal", "trecho_literal": f"Condutor {CPF}"}])
        w.gravar_marco_timeline(b, "e", "documento", "2026-12-01", trecho_literal=f"Condutor {CPF}")
        self.conferir(b, 3)

    def test_m9a(self):
        b, w = Banco(), _escritor("m9a_movimentacoes")
        w.gravar_evidencias_caso(b, "e", [{"campo": "titular", "trecho_literal": f"Titular {CPF}"}])
        w.gravar_ato_na_timeline(b, "e", "documento", "2026-12-01", trecho_literal=f"Titular {CPF}")
        self.conferir(b, 2)

    def test_novidade_mascara_e_reconhece_o_que_ja_foi_gravado(self):
        b, evento = Banco(), {"id": "e", "id_evento": "x"}
        fato = novidades.Fato(tipo="t", data="2026-12-01", trecho=f"Condutor {CPF}", tipo_marco="documento")
        gravadas = novidades.registrar(b, "emp", evento, [fato])
        self.conferir(b, 2)
        self.assertNotIn(CPF, gravadas[0]["trecho"])
        for linha in b.linhas("evidencias"):
            linha["hash_evidencia"] = None  # força a comparação pelo texto
        self.assertEqual(novidades.registrar(b, "emp", evento, [fato]), [])


if __name__ == "__main__":
    unittest.main()
