"""As 18 regras genéricas do Minera (RAD-009): nenhuma pontua pelo ato, pelo valor ou pelo porte sozinhos."""
import json
import os
import unittest

import gerar_sementes_regras as g
import motor_regras as m
import regras_config

BANDAS = {"A": 80, "B": 60, "C": 35}
ARQUIVO = os.path.join(g.DIR_REGRAS, "minera-minas-20270110-impacto.json")
with open(ARQUIVO, encoding="utf-8") as f:
    REGRAS = {r["config"]["chave"]: r for r in json.load(f)["regras"]}
CINCO = ("barragens-sigbm", "descaracterizacao-sigbm", "cfem-autuacoes-mg", "producao-minerais-criticos", "acordo-rio-doce-empenhos")


def pontuar(chave, **campos):
    cfg = REGRAS[chave]["config"]
    pontos, mem = m.pontuar(cfg, {**dict.fromkeys(cfg["captura"]["campos"]), **campos})
    return pontos, mem["impacto"]["resultado"]


class TestRegrasPorImpacto(unittest.TestCase):
    def test_as_18_sao_validas_e_nao_tem_base_nem_piso(self):
        self.assertEqual(len(REGRAS), 18)
        for k, r in REGRAS.items():
            p = r["config"]["pontuacao"]
            self.assertEqual(regras_config.erros_config(r["config"]), [], k)
            self.assertEqual((p["base"], p["pisos"], p["impacto"]["ajuste_maximo"]), (0, [], 20), k)
            self.assertGreaterEqual(r["versao"], 2, k)

    def test_todo_modulador_ligado_sem_impacto_continua_zero(self):
        for k, r in REGRAS.items():
            cfg = r["config"]
            for gat in cfg["pontuacao"]["gatilhos"]:
                q = gat["quando"]
                valor = q["igual"][0] if "igual" in q else q["termos"][0] if "termos" in q else q.get("minimo", 1)
                campos = {c: valor for c in (q.get("campos") or [q["campo"]])}
                self.assertEqual(pontuar(k, **campos)[0], 0, (k, gat["nome"]))

    def test_mesmo_impacto_vale_mais_com_porte_e_nunca_passa_do_ajuste(self):
        for k in CINCO:
            campo = REGRAS[k]["config"]["pontuacao"]["impacto"]["campos"][0]
            so_impacto = pontuar(k, **{campo: "vazamento de rejeito no rio"})
            self.assertEqual(so_impacto, (80, "comprovado"), k)
        campo = {"nivel": "contaminou o córrego"}
        self.assertEqual(pontuar("barragens-sigbm", **campo)[0], 65)
        self.assertEqual(pontuar("barragens-sigbm", **campo, dano="Alto", populacao="Existente (pessoas ocupam permanentemente)")[0], 80)

    def test_nivel_de_emergencia_abre_apuracao_e_nao_da_nota(self):
        for nivel in ("Nível de Alerta", "Emergência Nivel 1", "Emergência Nivel 2", "Emergência Nivel 3"):
            self.assertEqual(pontuar("barragens-sigbm", nivel=nivel, dano="Alto"), (0, "a_apurar"), nivel)
        self.assertEqual(pontuar("descaracterizacao-sigbm", nivel="Emergência Nivel 3"), (0, "a_apurar"))
        self.assertEqual(pontuar("barragens-sigbm", nivel="Sem emergência", dce_estabilidade="Atestado"), (0, "indeterminado"))

    def test_cobranca_empenho_e_producao_medem_porte_nao_consequencia(self):
        self.assertEqual(pontuar("cfem-autuacoes-mg", cobranca="48054.1/2026", valor=90_000_000), (0, "indeterminado"))
        self.assertEqual(pontuar("acordo-rio-doce-empenhos", item="obras de pavimentação", empenhado=50_000_000), (0, "indeterminado"))
        self.assertEqual(pontuar("acordo-rio-doce-empenhos", item="indenização a atingidos", empenhado=50_000_000), (0, "a_apurar"))
        self.assertEqual(pontuar("producao-minerais-criticos", substancia="Lítio"), (0, "a_apurar"))

    def test_ressalva_e_negacao_nao_viram_prova(self):
        self.assertEqual(pontuar("autos-ibama-mineracao", descricao="risco de contaminação do solo")[0], 0)
        self.assertEqual(pontuar("autos-ibama-mineracao", descricao="vistoria sem dano ambiental")[0], 0)
        self.assertGreaterEqual(pontuar("autos-ibama-mineracao", descricao="causou poluição ao lançar rejeito no córrego")[0], 65)


if __name__ == "__main__":
    unittest.main()
