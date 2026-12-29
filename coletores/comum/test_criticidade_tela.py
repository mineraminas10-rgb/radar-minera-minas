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

    def test_card_separa_as_tres_situacoes_da_regua_da_carteira(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        funcao = re.search(r"^function textoRelevancia\(.*?^}", html, re.S | re.M).group(0)

        def texto(relevancia):
            js = f"{funcao}\nconsole.log(textoRelevancia({json.dumps({'relevancia': relevancia})}))"
            return subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(texto(None), "")
        self.assertIn("por sobreposição no mapa, sem prova de dano: Parque X, 12,5 ha", texto({"situacoes": {"impacto_potencial": [
            {"relacao": "sobreposicao", "nome": "Parque X", "sobreposicao_ha": 12.5}]}, "cruzamento": {"situacao": "com_achado", "falhas": {}}}))
        perto = texto({"situacoes": {"impacto_potencial": [{"relacao": "proximidade", "nome": "TI Y", "distancia_km": 6.2,
                       "contexto": {"situação jurídica": "Regularizada"}}]}, "cruzamento": {"situacao": "com_achado", "falhas": {}}})
        self.assertIn("critério editorial que não indica proibição nem dano: TI Y", perto)
        self.assertIn("situação jurídica: Regularizada", perto)
        self.assertNotIn("sobreposição", perto)
        self.assertIn("Impacto comprovado", texto({"situacoes": {"impacto_comprovado": [{"trecho": "contaminacao solo"}]}, "cruzamento": None}))
        self.assertIn("indeterminado", texto({"situacoes": {}, "cruzamento": {"situacao": "indeterminado", "falhas": {"x": "y"}}}))

    def test_card_explica_causa_impacto_e_indicio(self):
        import test_contexto as t
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        funcoes = "\n".join(re.search(rf"^function {n}\(.*?^}}", html, re.S | re.M).group(0) for n in ("textoRelevancia", "textoContexto"))

        def texto(r):
            js = f"{funcoes}\nconsole.log(textoRelevancia({json.dumps(r.como_componentes())}))"
            return subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout.strip()
        comprovado = texto(t.ato(doc="Laudo confirma contaminação do rio"))
        self.assertIn("Impacto comprovado em documento.", comprovado)
        self.assertIn("(Sentença, Justiça Federal (evento x))", comprovado)
        self.assertIn("não prova que a operação parou", comprovado)
        indicio = texto(t.ato(cruzamento=t.NO_MAPA))
        self.assertIn("falta prova", indicio)
        self.assertIn("Causa: o ato não informa.", indicio)
        self.assertIn("Parque no mapa, sem prova de dano", indicio)
        self.assertNotIn("Impacto comprovado", indicio)
        self.assertIn("o ato sozinho não gera matéria", texto(t.ato("Motivo: vício formal na documentação.", **t.GRANDE)))

    def test_o_card_usa_a_funcao(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        self.assertIn("const criticidade = criticidadeVigente(e.event_scores)", html)
        self.assertIn("textoRelevancia(item.componentes)", html)


if __name__ == "__main__":
    unittest.main()
