"""Testes da leitura das cartas pelos coletores (cartas_config).

Prova que, com RADAR_CARTAS_ORIGEM=carta (padrão), o valor usado pelo coletor é o da carta e não o
escrito no código; que RADAR_CARTAS_ORIGEM=codigo reverte; e que carta ausente ou incompleta bloqueia.
Não acessa rede nem banco. Rodar: cd coletores/comum && python -m unittest test_cartas_config -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import cartas_config  # noqa: E402
import test_carta_paridade as paridade  # noqa: E402


def _importar_com(origem, diretorio, pasta, modulo):
    """Importa o módulo de novo com a origem e a pasta de cartas indicadas."""
    salvo = {k: os.environ.get(k) for k in (cartas_config.VAR_ORIGEM, cartas_config.VAR_DIR)}
    os.environ[cartas_config.VAR_ORIGEM] = origem
    if diretorio:
        os.environ[cartas_config.VAR_DIR] = diretorio
    else:
        os.environ.pop(cartas_config.VAR_DIR, None)
    cartas_config.limpar_cache()
    caminho = os.path.join(paridade.COLETORES, pasta)
    for nome in paridade._NOMES_LOCAIS:
        sys.modules.pop(nome, None)
    sys.path[:0] = [caminho, AQUI]
    try:
        import importlib
        return importlib.import_module(modulo)
    finally:
        del sys.path[:2]
        for k, v in salvo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cartas_config.limpar_cache()


class TestColetorLeACarta(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        for nome in os.listdir(paridade.DIR_CARTAS):
            shutil.copy(os.path.join(paridade.DIR_CARTAS, nome), self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp)
        for nome in paridade._NOMES_LOCAIS:
            sys.modules.pop(nome, None)

    def _editar(self, tema, mudar):
        p = os.path.join(self.tmp, f"{tema}.json")
        with open(p, encoding="utf-8") as f:
            carta = json.load(f)
        mudar(carta)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(carta, f, ensure_ascii=False)

    def test_peso_m9a_vem_da_carta(self):
        self._editar("direitos-minerarios",
                     lambda c: c["modulos"]["M9A"]["score"]["pesos"].__setitem__("empresa_relevante", 2))
        scoring = _importar_com("carta", self.tmp, "m9a_movimentacoes", "scoring")
        self.assertEqual(scoring.PESOS_M9A["empresa_relevante"], 2)
        sig = scoring.SignaisM9A(empresa_relevante=True)
        _, _, just = scoring.score_m9a(sig)
        self.assertIn("empresa relevante — fator secundário (+2)", just)

    def test_reversao_para_o_codigo(self):
        self._editar("direitos-minerarios",
                     lambda c: c["modulos"]["M9A"]["score"]["pesos"].__setitem__("empresa_relevante", 2))
        scoring = _importar_com("codigo", self.tmp, "m9a_movimentacoes", "scoring")
        self.assertEqual(scoring.PESOS_M9A["empresa_relevante"], 1)

    def test_termo_m8_vem_da_carta(self):
        self._editar("acidentes-ambientais",
                     lambda c: c["modulos"]["M8"]["gravidade"]["termos_curso_dagua"].append("termo de teste da carta"))
        signals = _importar_com("carta", self.tmp, "m8_acidentes", "signals")
        self.assertIn("termo de teste da carta", signals._KW_CURSO_DAGUA)
        padrao = _importar_com("codigo", self.tmp, "m8_acidentes", "signals")
        self.assertNotIn("termo de teste da carta", padrao._KW_CURSO_DAGUA)

    def test_campo_ausente_bloqueia(self):
        self._editar("outorgas-agua", lambda c: c["modulos"].pop("M6"))
        with self.assertRaises(cartas_config.ErroCarta):
            _importar_com("carta", self.tmp, "m6_outorgas", "scoring")

    def test_carta_ausente_bloqueia(self):
        os.remove(os.path.join(self.tmp, "acidentes-ambientais.json"))
        with self.assertRaises(cartas_config.ErroCarta):
            _importar_com("carta", self.tmp, "m8_acidentes", "scoring")

    def test_origem_invalida_bloqueia(self):
        os.environ[cartas_config.VAR_ORIGEM] = "banco"
        try:
            with self.assertRaises(cartas_config.ErroCarta):
                cartas_config.origem()
        finally:
            os.environ.pop(cartas_config.VAR_ORIGEM, None)

    def test_forma_dos_valores_igual_ao_padrao(self):
        """Com a carta igual ao código, cada constante lida da carta é igual (e do mesmo tipo) ao padrão."""
        for tema, campos in paridade.MAPA.items():
            for _, (pasta, modulo, constante) in campos.items():
                da_carta = getattr(_importar_com("carta", None, pasta, modulo), constante)
                do_codigo = getattr(_importar_com("codigo", None, pasta, modulo), constante)
                with self.subTest(tema=tema, constante=f"{pasta}/{modulo}.{constante}"):
                    self.assertEqual(da_carta, do_codigo)
                    self.assertIs(type(da_carta), type(do_codigo))


if __name__ == "__main__":
    unittest.main()
