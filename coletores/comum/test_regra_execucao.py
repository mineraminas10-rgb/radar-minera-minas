"""Regra em execução vista pelo módulo: rastreabilidade e preservação do que já rodou."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import regra_execucao as r


class Banco:
    def __init__(self, existentes):
        self.existentes, self.filtros = existentes, {}

    def table(self, _):
        self.filtros = {}
        return self

    def select(self, _):
        return self

    def limit(self, _):
        return self

    def eq(self, c, v):
        self.filtros[c] = v
        return self

    def execute(self):
        achou = (self.filtros["empresa_id"], self.filtros["id_evento"]) in self.existentes
        return SimpleNamespace(data=[{"id": "x"}] if achou else [])


class TestRegraExecucao(unittest.TestCase):
    def test_sem_variaveis_tudo_como_antes(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual((r.campos_da_regra(), r.campos_da_execucao(), r.regras_adicionais()), ({}, {}, []))
            self.assertEqual(r.totais({"a": 1}), {"a": 1})
            self.assertFalse(r.deve_preservar(Banco({("e", "ev")}), "e", "ev"))

    def test_preserva_so_o_que_existe_na_mesma_empresa(self):
        with mock.patch.dict(os.environ, {r.VAR_PRESERVAR: "1"}):
            b = Banco({("e1", "ev")})
            self.assertTrue(r.deve_preservar(b, "e1", "ev"))
            self.assertFalse(r.deve_preservar(b, "e2", "ev"))
            with self.assertRaises(RuntimeError):
                r.deve_preservar(b, "", "ev")

    def test_regra_sem_versao_e_erro(self):
        with mock.patch.dict(os.environ, {r.VAR_ID: "abc", r.VAR_VERSAO: ""}):
            with self.assertRaises(RuntimeError):
                r.regra_atual()


if __name__ == "__main__":
    unittest.main()
