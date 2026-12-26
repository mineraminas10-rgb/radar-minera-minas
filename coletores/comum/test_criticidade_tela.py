"""A criticidade do card vem da nota CRIT vigente, em qualquer ordem que o banco devolva as notas (index.html real, via Node)."""
import json
import pathlib
import re
import shutil
import subprocess
import unittest

RAIZ = pathlib.Path(__file__).resolve().parents[2]
CRIT = {"versao_score": "CRIT-V1.3", "vigente": True, "componentes": {"criticidade": "MEDIA"}}
CRIT_ANTIGA = {"versao_score": "CRIT-V1.2", "vigente": False, "componentes": {"criticidade": "ALTA"}}
M8 = {"versao_score": "SCORE-M8-V1.0", "vigente": True, "componentes": {"dano_risco": 27.27}}


@unittest.skipUnless(shutil.which("node"), "node não instalado")
class TestCriticidadeDaTela(unittest.TestCase):
    def _ler(self, notas):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        funcao = re.search(r"^function criticidadeVigente\(.*?^}", html, re.S | re.M).group(0)
        js = f"{funcao}\nconsole.log(JSON.stringify(criticidadeVigente({json.dumps(notas)})))"
        return json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)

    def test_ordem_das_notas_nao_importa(self):
        self.assertEqual(self._ler([M8, CRIT]), "MEDIA")
        self.assertEqual(self._ler([CRIT, M8]), "MEDIA")

    def test_nota_crit_antiga_nao_conta(self):
        self.assertEqual(self._ler([CRIT_ANTIGA, M8, CRIT]), "MEDIA")
        self.assertIsNone(self._ler([CRIT_ANTIGA, M8]))

    def test_sem_notas(self):
        self.assertIsNone(self._ler([]))
        self.assertIsNone(self._ler(None))

    def test_o_card_usa_a_funcao(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        self.assertIn("const criticidade = criticidadeVigente(e.event_scores)", html)


if __name__ == "__main__":
    unittest.main()
