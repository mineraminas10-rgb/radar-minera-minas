"""Testes do coletor único (coletores/coletor.py). Não acessa rede nem banco.

Rodar: cd coletores && python -m unittest test_coletor -v
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from types import SimpleNamespace
from unittest import mock

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(AQUI, "comum"))

import coletor  # noqa: E402
import registro_modulos  # noqa: E402
import validar_cartas  # noqa: E402

SABADO = date(2026, 12, 12)
SEGUNDA = date(2026, 12, 14)


class Base(unittest.TestCase):
    def setUp(self):
        self.raiz = tempfile.mkdtemp()
        self.base = os.path.join(self.raiz, "base")
        shutil.copytree(os.path.join(coletor.DIR_CARTAS, "base"), self.base)
        self._dir = coletor.DIR_CARTAS
        coletor.DIR_CARTAS = self.raiz

    def tearDown(self):
        coletor.DIR_CARTAS = self._dir
        shutil.rmtree(self.raiz)

    def editar(self, tema, mudar, pasta=None):
        p = os.path.join(pasta or self.base, f"{tema}.json")
        with open(p, encoding="utf-8") as f:
            carta = json.load(f)
        mudar(carta)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(carta, f, ensure_ascii=False)


class TestPlanejar(Base):
    def test_hoje_roda_as_tres_cartas(self):
        plano = coletor.planejar(["MINERAMINAS"], SABADO)
        self.assertEqual({(p["carta"], p["modulo"]) for p in plano},
                         {("outorgas-agua", "M6"), ("acidentes-ambientais", "M8"), ("direitos-minerarios", "M9A")})
        self.assertTrue(all(p["empresa"] == "MINERAMINAS" for p in plano))
        self.assertEqual({p["carta"]: p["timeout_minutos"] for p in plano},
                         {"outorgas-agua": 30, "acidentes-ambientais": 30, "direitos-minerarios": 60})

    def test_filtro_de_descoberta_nao_vira_coleta(self):
        self.assertNotIn("descoberta", {p["carta"] for p in coletor.planejar(["MINERAMINAS"], SABADO)})

    def test_carta_inativa_nao_roda(self):
        self.editar("outorgas-agua", lambda c: c["execucao"].__setitem__("ativa", False))
        self.assertNotIn("outorgas-agua", {p["carta"] for p in coletor.planejar(["MINERAMINAS"], SABADO)})

    def test_agenda_por_dia_da_semana(self):
        self.editar("acidentes-ambientais",
                    lambda c: c["execucao"].__setitem__("dias_semana", ["seg", "ter", "qua", "qui", "sex"]))
        self.assertNotIn("acidentes-ambientais", {p["carta"] for p in coletor.planejar(["X"], SABADO)})
        self.assertIn("acidentes-ambientais", {p["carta"] for p in coletor.planejar(["X"], SEGUNDA)})

    def test_carta_com_execucao_invalida_bloqueia_o_plano(self):
        self.editar("direitos-minerarios", lambda c: c["execucao"].__setitem__("dias_semana", ["domingo"]))
        with self.assertRaises(coletor.ErroColetor):
            coletor.planejar(["MINERAMINAS"], SABADO)

    def test_empresa_com_cartas_proprias_usa_as_suas(self):
        propria = os.path.join(self.raiz, "outraempresa")
        shutil.copytree(self.base, propria)
        self.editar("outorgas-agua", lambda c: c["execucao"].__setitem__("ativa", False), pasta=propria)
        self.assertEqual(coletor.pasta_cartas("OUTRAEMPRESA"), propria)
        self.assertEqual(coletor.pasta_cartas("MINERAMINAS"), self.base)
        cartas = {(p["empresa"], p["carta"]) for p in coletor.planejar(["MINERAMINAS", "OUTRAEMPRESA"], SABADO)}
        self.assertIn(("MINERAMINAS", "outorgas-agua"), cartas)
        self.assertNotIn(("OUTRAEMPRESA", "outorgas-agua"), cartas)


    def test_pasta_so_com_cartas_editoriais_usa_a_carta_base(self):
        editoriais = os.path.join(self.raiz, "mineraminas")
        os.makedirs(editoriais)
        with open(os.path.join(editoriais, "carta-4-licenciamento-agua.json"), "w", encoding="utf-8") as f:
            json.dump({"schema": "radar-carta-editorial/1", "tema": "licenciamento-agua"}, f)
        self.assertEqual(coletor.pasta_cartas("MINERAMINAS"), self.base)
        self.assertEqual(len(coletor.planejar(["MINERAMINAS"], SABADO)), 3)

    def test_pasta_real_da_mineraminas_hoje_usa_a_carta_base(self):
        coletor.DIR_CARTAS = self._dir
        self.assertEqual(coletor.pasta_cartas("MINERAMINAS"), os.path.join(self._dir, "base"))


class TestLinhaDeComando(Base):
    """Os parâmetros da carta reproduzem exatamente a rodada diária de hoje (radar_diario.yml)."""

    def carta(self, tema):
        return coletor.ler_carta(self.base, tema)

    def test_m6_igual_a_rodada_diaria(self):
        self.assertEqual(coletor.linha_de_comando(self.carta("outorgas-agua"), "piloto"),
                         ["--ambiente", "piloto", "--limite", "10"])

    def test_m8_igual_a_rodada_diaria(self):
        self.assertEqual(coletor.linha_de_comando(self.carta("acidentes-ambientais"), "piloto"),
                         ["--ambiente", "piloto", "--janela-dias", "30"])

    def test_m9a_igual_a_rodada_diaria(self):
        self.assertEqual(coletor.linha_de_comando(self.carta("direitos-minerarios"), "piloto"),
                         ["--ambiente", "piloto", "--microdados", "../../.scm_dump/microdados",
                          "--registro-download", "../../.scm_dump/registro_download.json",
                          "--limite-casos", "100", "--offset-casos", "0"])

    def test_ajuste_manual_substitui_a_carta(self):
        args = coletor.linha_de_comando(self.carta("acidentes-ambientais"), "piloto",
                                        {"janela_dias": 90, "max_requisicoes": "450", "reverificar": "sim"})
        self.assertEqual(args, ["--ambiente", "piloto", "--janela-dias", "90",
                                "--max-requisicoes", "450", "--reverificar"])

    def test_ajuste_que_o_modulo_nao_aceita_bloqueia(self):
        with self.assertRaises(coletor.ErroColetor):
            coletor.linha_de_comando(self.carta("outorgas-agua"), "piloto", {"janela_dias": 30})


class TestRodar(Base):
    def setUp(self):
        super().setUp()
        self.falso = os.path.join(AQUI, "_modulo_falso_teste")
        os.makedirs(self.falso, exist_ok=True)
        self.saida = os.path.join(self.raiz, "chamada.json")
        with open(os.path.join(self.falso, "main.py"), "w", encoding="utf-8") as f:
            f.write("import json, os, sys\n"
                    f"json.dump({{'args': sys.argv[1:], 'cartas': os.environ.get('RADAR_CARTAS_DIR')}},"
                    f" open({self.saida!r}, 'w'))\n"
                    "sys.exit(int(os.environ.get('SAIDA_FALSA', '0')))\n")
        self._m6 = dict(registro_modulos.MODULOS["M6"])
        registro_modulos.MODULOS["M6"]["pasta"] = "_modulo_falso_teste"

    def tearDown(self):
        registro_modulos.MODULOS["M6"].clear()
        registro_modulos.MODULOS["M6"].update(self._m6)
        shutil.rmtree(self.falso)
        os.environ.pop("SAIDA_FALSA", None)
        super().tearDown()

    def test_chama_o_modulo_com_os_parametros_e_as_cartas_da_empresa(self):
        self.assertEqual(coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", None, False), 0)
        with open(self.saida, encoding="utf-8") as f:
            chamada = json.load(f)
        self.assertEqual(chamada["args"], ["--ambiente", "piloto", "--limite", "10"])
        self.assertEqual(chamada["cartas"], self.base)

    def test_falha_do_modulo_volta_como_falha(self):
        os.environ["SAIDA_FALSA"] = "3"
        self.assertEqual(coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", None, False), 3)

    def _pela_regra(self, regras, origem="supabase", ajustes=None, resultados=(), invalidas=()):
        """Roda a carta do M6 com `regras` como as habilitadas no banco. Devolve (código, chamadas ao orquestrador)."""
        import orquestrador
        import regras_config
        chamadas = []
        conjunto = regras_config.Conjunto(regras=[SimpleNamespace(adaptador=a, rotulo=a) for a in regras], invalidas=list(invalidas))
        with mock.patch.dict(os.environ, {"RADAR_EMPRESA_ID": "emp", "RADAR_REGRAS_ORIGEM": origem}), \
                mock.patch.object(regras_config, "carregar", lambda sb, empresas: conjunto), \
                mock.patch.object(orquestrador, "rodar", lambda *a, **k: chamadas.append((a[4:], k["adaptador"])) or {"manifesto": "m", "resultados": list(resultados)}):
            return coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", ajustes, False, sb=object()), chamadas

    def test_regra_ligada_coleta_no_lugar_da_carta(self):
        codigo, chamadas = self._pela_regra(["M6"], resultados=[{"status": "concluída"}])
        self.assertEqual((codigo, chamadas), (0, [((["emp"],), "M6")]))
        self.assertFalse(os.path.exists(self.saida))        # a carta não roda junto: o caso nasceria sem vínculo

    def test_falha_da_regra_aparece_e_nao_cai_na_carta(self):
        self.assertEqual(self._pela_regra(["M6"], resultados=[{"status": "falha"}])[0], 1)
        self.assertFalse(os.path.exists(self.saida))

    def test_sem_regra_do_modulo_vale_a_carta(self):
        for caso in ({"regras": ["M9A"]}, {"regras": [], "invalidas": [{"rotulo": "x", "erros": ["y"]}]}, {"regras": ["M6"], "origem": "carta"},
                     {"regras": ["M6"], "ajustes": {"limite": 3}}):
            self.assertEqual(self._pela_regra(**caso), (0, []), caso)
            self.assertTrue(os.path.exists(self.saida), caso)
            os.remove(self.saida)

    def test_simular_nao_chama_nada(self):
        self.assertEqual(coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", None, True), 0)
        self.assertFalse(os.path.exists(self.saida))

    def test_carta_inativa_nao_chama_nada(self):
        self.editar("outorgas-agua", lambda c: c["execucao"].__setitem__("ativa", False))
        self.assertEqual(coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", None, False), 0)
        self.assertFalse(os.path.exists(self.saida))

    def test_carta_invalida_bloqueia_antes_de_coletar(self):
        self.editar("outorgas-agua", lambda c: c.pop("versao"))
        with self.assertRaises(coletor.ErroColetor):
            coletor.rodar("outorgas-agua", "MINERAMINAS", "piloto", None, False)
        self.assertFalse(os.path.exists(self.saida))


class TestValidacaoDaExecucao(Base):
    def test_cartas_base_validas(self):
        self.assertEqual(validar_cartas.validar_estrutura(self.base), [])

    def test_sem_execucao_bloqueia(self):
        self.editar("acidentes-ambientais", lambda c: c.pop("execucao"))
        self.assertTrue(any("execucao" in e for e in validar_cartas.validar_estrutura(self.base)))

    def test_parametro_de_outro_modulo_bloqueia(self):
        self.editar("outorgas-agua", lambda c: c["execucao"]["parametros"].__setitem__("janela_dias", 30))
        self.assertTrue(any("janela_dias" in e for e in validar_cartas.validar_estrutura(self.base)))

    def test_modulo_trocado_bloqueia(self):
        self.editar("outorgas-agua", lambda c: c["execucao"].__setitem__("modulo", "M8"))
        self.assertTrue(any("alimenta_modulos" in e for e in validar_cartas.validar_estrutura(self.base)))

    def test_tempo_fora_da_faixa_bloqueia(self):
        self.editar("direitos-minerarios", lambda c: c["execucao"].__setitem__("timeout_minutos", 0))
        self.assertTrue(any("timeout" in e for e in validar_cartas.validar_estrutura(self.base)))


if __name__ == "__main__":
    unittest.main()
