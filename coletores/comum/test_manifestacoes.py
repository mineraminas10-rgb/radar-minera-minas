"""Manifestações no dossiê: classe pela prova, faixa territorial da regra, tratamento, fatos novos e neutralidade. Nomes fictícios."""
import copy
import json
import os
import shutil
import subprocess
import unittest

import enriquecimento as en
import manifestacoes as mf
from test_enriquecimento import TestEnriquecimento as Base, evento

CFG = {"territorio": {"ufs": ["XX"], "faixas": [{"minimo": 2, "rotulo": "dois"}, {"minimo": 1, "rotulo": "um"}, {"minimo": 0, "rotulo": "nenhum", "exige_efeito_local": True}]},
       "papeis": {"contam": ["mandato", "lideranca"], "coletivos": ["bancada"]}, "consequencias": ["compromisso novo"], "exige_cobertura": True,
       "tratamentos": [{"chave": "desdobramento", "rotulo": "Desdobramento", "classes": ["desdobramento"]},
                       {"chave": "repercussao", "rotulo": "Repercussão", "classes": ["resposta_direta", "coletiva"], "papeis": ["lideranca"], "exige_acrescimo": True},
                       {"chave": "nota", "rotulo": "Nota no dia"}]}
COB = [{"veiculo": "Jornal", "url": "https://jornal.example/1", "frase": "Os dois divergiram."}]
ATO = {"tipo": "requerimento", "numero": "10/2026", "data": "2026-12-28", "etapa": "apresentado", "url": "https://casa.example/10"}


def fala(id_, autor="Ana", uf="XX", **c):
    return {"id": id_, "autor": autor, "papel": "mandato", "partido": "PA", "uf": uf, "data": "2026-12-28", "url": "https://casa.example/" + id_,
            "localizador": "vídeo, 12min", "trecho": "disse que " + id_, **c}


def montar(*itens, antes=None, **c):
    return mf.montar(CFG, {"itens": list(itens), "cobertura": COB, **c}, antes)


class TestManifestacoes(unittest.TestCase):
    def test_classe_sai_da_prova(self):
        resposta = fala("b", "Bia", "YY", responde_a="a", prova_da_resposta="cita Ana pelo nome", acrescenta="dado novo")
        r = montar(fala("a"), resposta, fala("c", "Caio", papel="bancada"), fala("d", "Davi", papel="bancada", coletiva={"tipo": "nota", "url": "https://x.example/n"}), fala("e", "Eva", ato=ATO))
        self.assertEqual({m["id"]: m["classe"] for m in r["itens"]}, {"a": "independente", "b": "resposta_direta", "c": "independente", "d": "coletiva", "e": "desdobramento"})
        c = r["itens"][2]
        self.assertEqual(c["papel_provado"], "individual")          # fala de um integrante não vira posição da bancada
        self.assertIn("não como posição coletiva", c["alerta"])
        self.assertEqual([m["abre_apuracao"] for m in r["itens"]], [False, False, False, False, True])

    def test_duas_reacoes_nao_sao_troca(self):
        r = montar(fala("a"), fala("b", "Bia", acrescenta="algo"))
        self.assertEqual(({m["classe"] for m in r["itens"]}, r["tratamento_sugerido"]), ({"independente"}, "nota"))
        for ruim in (fala("b", responde_a="z", prova_da_resposta="x"), fala("b", responde_a="a"), fala("b", responde_a="a", prova_da_resposta="x", data="2026-12-27")):
            with self.assertRaises(ValueError):
                montar(fala("a"), ruim)

    def test_tres_tratamentos(self):
        self.assertEqual(montar(fala("a"))["tratamento_sugerido"], "nota")
        direta = fala("b", "Bia", responde_a="a", prova_da_resposta="cita Ana")
        self.assertEqual(montar(fala("a"), direta)["tratamento_sugerido"], "nota")                      # não diz o que acrescenta
        self.assertEqual(montar(fala("a"), {**direta, "acrescenta": "dado"})["tratamento_sugerido"], "repercussao")
        self.assertEqual(montar(fala("a", papel="lideranca", acrescenta="dado"))["tratamento_sugerido"], "repercussao")
        self.assertEqual(montar(fala("a", ato=ATO))["tratamento_sugerido"], "desdobramento")

    def test_territorio_e_cobertura_vem_da_regra(self):
        faixa = lambda *f, **c: (lambda r: (r["faixa"], r["tratamento_sugerido"]))(montar(*f, **c))     # noqa: E731
        self.assertEqual(faixa(fala("a"), fala("b", "Bia")), ("dois", "nota"))
        self.assertEqual(faixa(fala("a"), fala("a2", " ANA ")), ("um", "nota"))                         # a mesma pessoa conta uma vez
        fora = fala("a", uf="YY")
        self.assertEqual(faixa(fora), ("nenhum", None))
        self.assertEqual(faixa(fora, efeito_local={"texto": "corta verba de XX", "url": "https://x.example/p"}), ("nenhum", "nota"))
        self.assertIsNone(mf.montar(CFG, {"itens": [fala("a")]})["tratamento_sugerido"])               # sem o que já saiu
        outra = {**CFG, "territorio": {"ufs": ["YY"], "faixas": [{"minimo": 1, "rotulo": "daqui"}]}}
        self.assertEqual(mf.montar(outra, {"itens": [fora], "cobertura": COB})["faixa"], "daqui")

    def test_partido_e_lado_nao_mudam_nada(self):
        a, b = fala("a", partido="PA"), fala("b", "Bia", partido="PB", responde_a="a", prova_da_resposta="cita", acrescenta="dado")
        limpa = lambda r: json.dumps({**r, "itens": [{k: v for k, v in m.items() if k != "partido"} for m in r["itens"]]}, sort_keys=True)  # noqa: E731
        referencia = limpa(montar(a, b))
        for x, y in (("PB", "PA"), ("PA", "PA"), (None, "PZ")):
            self.assertEqual(limpa(montar({**a, "partido": x}, {**b, "partido": y})), referencia)
        self.assertTrue(mf.erros({**CFG, "partidos": ["PA"]}))                                         # a regra nem aceita filtrar por partido

    def test_rastreio_obrigatorio(self):
        for ruim in ({"url": ""}, {"url": "http://x"}, {"trecho": " "}, {"localizador": None}, {"data": "28/12/2026"}, {"papel": "influenciador"},
                     {"consequencia": "torcida"}, {"coletiva": {"tipo": "nota"}}, {"ato": {**ATO, "etapa": ""}}, {"nota_pessoal": "x"}):
            with self.assertRaises(ValueError, msg=str(ruim)):
                montar(fala("a", **ruim))

    def test_mesmo_dossie_e_fatos_novos(self):
        base = Base()
        sb = base.banco(events=[evento("1"), evento("2"), {**evento("3"), "empresa_id": "outra"}])
        ev, cfg = sb.linhas("events")[0], {"familias": ["F"], "trilhas": en.PADRAO, "manifestacoes": CFG}

        def passo(m=None, c=cfg):
            a = en.ultimo(sb, "1")
            d = en.montar(sb, ev, c, sb.linhas("regras_evento"), a and a["conteudo"], manifestacoes=m)
            return en.gravar(sb, ev, "fontes_complementares", d, a), d.get("manifestacoes")
        self.assertEqual(passo(), (1, None))
        self.assertEqual(en.impressao(en.montar(sb, ev, cfg, [])), en.impressao(en.montar(sb, ev, {k: v for k, v in cfg.items() if k != "manifestacoes"}, [])))
        self.assertEqual(passo({"itens": [fala("a")], "cobertura": COB})[0], 2)
        self.assertIsNone(passo()[0])                                                                  # rodada sem novidade não grava nem apaga
        v, m = passo({"itens": [fala("e", "Eva", ato=ATO)], "relacionados": ["ev-2"]})
        self.assertEqual((v, m["fatos_novos"], m["tratamento_sugerido"]), (3, ["e"], None))            # falta dizer o que reabre
        self.assertIn("diga qual fato reabre", m["pendencias"][0])
        v, m = passo({"fato_que_reabre": "novo requerimento"})                                         # completar a pendência mantém o fato novo
        self.assertEqual((v, m["fatos_novos"], m["tratamento_sugerido"], len(m["itens"]), m["relacionados"]), (4, ["e"], "desdobramento", 2, ["ev-2"]))
        v, m = passo({"itens": [fala("f", "Gil")], "fato_que_reabre": "terceira voz"})                 # o ato anterior não conta de novo
        self.assertEqual((v, m["fatos_novos"], m["tratamento_sugerido"], len(m["itens"])), (5, ["f"], "nota", 3))
        for alheio in ("ev-3", "ev-1", "nao-existe"):
            with self.assertRaises(ValueError):
                passo({"itens": [], "relacionados": [alheio]})
        with self.assertRaises(ValueError):
            passo({"itens": [fala("z")]}, {"trilhas": en.PADRAO})                                       # regra sem critérios
        self.assertEqual((sb.alteradas, {t for t, _ in sb.gravadas}), ([], {"dossies_enriquecimento"}))  # evento, nota e texto intactos

    @unittest.skipUnless(shutil.which("node"), "sem node")
    def test_tela_valida_igual(self):
        def com(caminho, valor):
            c = copy.deepcopy(CFG)
            alvo = c
            for k in caminho[:-1]:
                alvo = alvo[k]
            alvo[caminho[-1]] = valor
            return c
        casos = [CFG, None, [], {}, com(["x"], 1), com(["territorio"], None), com(["territorio", "ufs"], []), com(["territorio", "faixas"], []),
                 com(["territorio", "faixas", 0, "minimo"], 1), com(["territorio", "faixas", 0, "minimo"], True), com(["territorio", "faixas", 0, "minimo"], -1),
                 com(["territorio", "faixas", 0, "x"], 1), com(["papeis", "contam"], [""]), com(["papeis", "coletivos"], None), com(["consequencias"], "a"),
                 com(["exige_cobertura"], 1), com(["tratamentos"], {}), com(["tratamentos", 0, "classes"], ["x"]), com(["tratamentos", 2, "chave"], "repercussao"),
                 com(["tratamentos", 1, "exige_acrescimo"], "sim"), com(["tratamentos", 0, "rotulo"], " ")]
        motor = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "regras-motor.js"))
        codigo = "const m=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(c=>m.errosEnriquecimento({manifestacoes:c}))))"
        r = subprocess.run(["node", "-e", codigo, motor, json.dumps(casos)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-500:])
        for c, js in zip(casos, json.loads(r.stdout)):
            self.assertEqual(js, en.erros({"manifestacoes": c}), c)
        self.assertEqual([bool(mf.erros(c)) for c in casos], [False] + [True] * (len(casos) - 1))


if __name__ == "__main__":
    unittest.main()
