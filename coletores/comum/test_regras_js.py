"""O motor da tela (assets/regras-motor.js) decide igual ao motor da coleta (motor_regras.py). Pulado sem node."""
import copy
import json
import os
import random
import shutil
import subprocess
import unittest
from datetime import date

import adaptadores
import execucao_generica
import gerar_sementes_regras
import motor_regras
import regras_config

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
BANDAS = {"A": 85.0, "B": 65.0, "C": 45.0}
HOJE = "2026-12-26"
_NODE = """
const m = require(process.argv[1]); let t = ''; process.stdin.on('data', d => t += d).on('end', async () => {
  const e = JSON.parse(t), s = { avaliacoes: [], erros: [], grupos: [] };
  for (const [c, r] of e.avaliacoes) s.avaliacoes.push(await m.avaliar(c, r, e.bandas, e.hoje));
  for (const [c, l] of e.grupos) s.grupos.push(await m.avaliarTodos(c, l, e.bandas, e.hoje));
  for (const [c, b] of e.configs) s.erros.push(m.errosConfig(c, e.catalogo, e.bases[b]));
  console.log(JSON.stringify(s)); });
"""


def sementes():
    pastas = (os.path.join(RAIZ, "cartas", "regras"), os.path.join(RAIZ, "coletores", "comum", "exemplos_regras"))
    for caminho in (os.path.join(p, n) for p in pastas for n in sorted(os.listdir(p))):
        with open(caminho, encoding="utf-8") as f:
            yield from (gerar_sementes_regras.configuracao(r) for r in json.load(f)["regras"])


@unittest.skipUnless(shutil.which("node"), "sem node")
class TestParidadeJs(unittest.TestCase):
    def rodar(self, avaliacoes, configs, grupos=()):
        temas = {i["tema"] for i in adaptadores.CATALOGO.values() if i["tipo"] != "generico"}
        entrada = {"avaliacoes": avaliacoes, "configs": configs, "grupos": grupos, "bandas": BANDAS, "hoje": HOJE, "catalogo": adaptadores.CATALOGO,
                   "bases": {t: regras_config.carta_base(t) for t in temas}}
        r = subprocess.run(["node", "-e", _NODE, os.path.abspath(os.path.join(RAIZ, "assets", "regras-motor.js"))],
                           input=json.dumps(entrada), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-800:])
        return json.loads(r.stdout)

    def test_mesmas_decisoes(self):
        sorteio = random.Random(26)
        valores = [None, "", " ", 0, 7, 1500000, 12000000.5, "1.234.567,89", "R$ 10,00", "2026-12-20", "20/11/2026", "20270105", "31/02/2026",
                   1766534400000, "1631", "1", True, "Alienação de bens", "OBRA de concessão mineral", "manobra", "17.316.563/0001-96",
                   "ção ã Ê x" * 20, "123/2026", "retirada_pauta", "RQN 1845/2023", "Ata da comissão",
                   "Causou contaminação do rio e deixou feridos", "risco de rompimento da barragem", "vistoria sem dano_ambiental", "Interrupção do abastecimento de água; multa por poluição"]
        casos = []
        for cfg in (c for c in sementes() if regras_config.CATALOGO[c["adaptador"]]["tipo"] == "generico"):
            campos = sorted(motor_regras.campos_lidos(cfg))
            casos += [(cfg, {c: sorteio.choice(valores) for c in campos}) for _ in range(300)]
        saida = self.rodar(casos, [])["avaliacoes"]
        situacoes = set()
        for (cfg, campos), js in zip(casos, saida):
            py = motor_regras.avaliar(cfg, campos, BANDAS, date.fromisoformat(HOJE))
            situacoes.add(py.situacao)
            self.assertEqual((js["situacao"], js["id_evento"]), (py.situacao, py.id_evento), (cfg["chave"], campos, py.motivo, js["motivo"]))
            if py.situacao == "selecionado":
                self.assertEqual((js["pontos"], js["prioridade"], js["na_fila"]),
                                 (py.pontos, py.prioridade, py.componentes["elegibilidade_fila_editorial"]["selecionavel"]), (cfg["chave"], campos))
        self.assertEqual(situacoes, {"selecionado", "descartado", "pendencia"})

    def test_mesmos_grupos(self):
        sorteio, casos = random.Random(28), []
        cfg = next(c for c in sementes() if c.get("agrupar"))
        for _ in range(200):
            casos.append((cfg, [{**dict.fromkeys(motor_regras.campos_lidos(cfg), "x"), "uf": sorteio.choice(["MG", "MG", "MG", "PA"]), "tipo_pessoa": "J",
                                 "cobranca": sorteio.choice(["1/2026", "2/2026", "3/2019"]), "cnpj": sorteio.choice(["11", "22", ""]),
                                 "titular": sorteio.choice(["Vale", "Vale ", "AMG", ""]), "municipio": sorteio.choice(["ITABIRA", "SÃO TIAGO", "Ouro Preto", ""]),
                                 "valor": sorteio.choice(["6619,7732", "5015,0226", "0,005", "1.371.000.000,99", "-12,3456", "7"] * 5 + ["a definir"])}
                                for _ in range(sorteio.randint(1, 12))]))
        vistas = set()
        for (cfg, registros), js in zip(casos, self.rodar([], [], casos)["grupos"]):
            regra = regras_config.Regra(id="r", versao=1, nome="R", tipo_evento="t", config=cfg, empresa={}, fonte={},
                                        carteira={f"banda_{k.lower()}_min": v for k, v in BANDAS.items()})
            captura = adaptadores.Captura([adaptadores.Registro(r, "u", "h", "") for r in registros])
            py = [a for _, a in execucao_generica.avaliar_registros(regra, captura, date.fromisoformat(HOJE))]
            vistas |= {a.situacao for a in py}
            self.assertEqual([(a["situacao"], a.get("titulo"), a.get("pontos"), a.get("prioridade")) for a in js],
                             [(a.situacao, a.campos_evento.get("titulo_fato"), a.pontos, a.prioridade) for a in py], registros)
        self.assertEqual(vistas, {"selecionado", "agrupado", "descartado", "pendencia"})

    def test_palavra_inteira_com_hifen_e_barra(self):
        """Termo como "BR-381" derrubava a simulação da tela (escape inválido na expressão)."""
        cfg = next(copy.deepcopy(c) for c in sementes() if regras_config.CATALOGO[c["adaptador"]]["tipo"] == "generico" and c["captura"].get("campos"))
        campo = sorted(motor_regras.campos_lidos(cfg))[0]
        cfg["filtros"] = {"incluir": [{"campos": [campo], "termos": ["BR-381", "LP+LI/LO (LAC1)"], "palavra_inteira": True}], "excluir": []}
        casos = [(cfg, {c: "1" for c in motor_regras.campos_lidos(cfg)} | {campo: v}) for v in ("obra na br-381.", "abr-3810", "lp+li/lo (lac1)")]
        js = [a["situacao"] for a in self.rodar(casos, [])["avaliacoes"]]
        self.assertEqual(js, [motor_regras.avaliar(c, r, BANDAS, date.fromisoformat(HOJE)).situacao for c, r in casos])

    def test_mesma_validacao(self):
        """Regra boa passa nos dois; regra estragada em qualquer seção é recusada nos dois."""
        configs = []
        for cfg in sementes():
            tema = adaptadores.CATALOGO[cfg["adaptador"]].get("tema") or ""
            configs.append((cfg, tema))
            for chave in list(cfg):
                sem = copy.deepcopy(cfg)
                del sem[chave]
                configs.append((sem, tema))
                if isinstance(cfg[chave], dict):
                    for sub in list(cfg[chave]):
                        for estrago in ("?", None, -1, [], {"x": 1}):
                            ruim = copy.deepcopy(cfg)
                            ruim[chave][sub] = estrago
                            configs.append((ruim, tema))
                    intruso = copy.deepcopy(cfg)
                    intruso[chave]["intruso"] = 1
                    configs.append((intruso, tema))
        js = self.rodar([], configs)["erros"]
        divergentes = []
        for (cfg, _), n in zip(configs, js):
            try:
                py = regras_config.erros_config(cfg)
            except Exception as e:  # noqa: BLE001
                self.fail(f"validação quebrou em vez de apontar o erro: {cfg.get('chave')} {type(e).__name__}: {e}")
            if bool(py) != bool(n):
                divergentes.append((cfg.get("chave"), py[:2], n[:2]))
        self.assertEqual(divergentes, [], "\n".join(map(str, divergentes)))


if __name__ == "__main__":
    unittest.main()
