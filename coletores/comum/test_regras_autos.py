"""Autos de infração do Ibama ligados à mineração: da resposta do serviço ao evento. Formato e exemplos conferidos em 28/12/2026. Sem rede."""
import json
import os
import unittest
from datetime import date, datetime, timezone

import acesso
import adaptadores
import motor_regras
import regras_config
from test_adaptadores import Sessao

AQUI = os.path.dirname(os.path.abspath(__file__))
BANDAS = {"A": 70, "B": 50, "C": 30}
HOJE = date(2026, 12, 28)
with open(os.path.join(AQUI, "..", "..", "cartas", "regras", "minera-minas-20261230-autos.json"), encoding="utf-8") as f:
    LOTE = json.load(f)
REGRA = LOTE["regras"][0]["config"]
URL = LOTE["fontes_novas"]["ibama_autos"]["url_base"]


def auto(numero, descricao, valor=110500, autuado="EMPRESA LTDA", dia=(2026, 10, 8), cancelado="N", cnpj="00000000000191"):
    return {"attributes": {"num_auto_infracao": numero, "tipo_auto": "Multa simples", "val_auto_infracao": valor, "municipio": "BAEPENDI",
                           "dat_hora_auto_infracao": int(datetime(*dia, 12, tzinfo=timezone.utc).timestamp() * 1000), "nome_infrator": autuado,
                           "cpf_cnpj_infrator": cnpj, "des_auto_infracao": descricao, "ds_enquadramento_administrativo": "Art. 72 - Lei 9605/98",
                           "num_processo": "02015000000202600", "sit_cancelado": cancelado}}


def rodar(*autos):
    paginas = [{"features": list(autos)}, {"features": []}]
    sessao = Sessao(lambda p: json.dumps(paginas[min(len(sessao.pedidos), 2) - 1]).encode())
    a = acesso.Acessador("REGRAS", session=sessao, hosts_autorizados=(URL.split("/")[2],), espera=lambda x: None)
    c = adaptadores.capturar(REGRA["adaptador"], REGRA["captura"], URL, a, HOJE)
    return [motor_regras.avaliar(REGRA, r.campos, BANDAS, HOJE) for r in c.registros], sessao.pedidos


class TestAutosIbama(unittest.TestCase):
    def test_regra_valida_e_so_pede_empresa(self):
        self.assertEqual(regras_config.erros_config(REGRA), [])
        _, pedidos = rodar(auto("A1", "Executar pesquisa mineral sem licença ambiental"))
        p = pedidos[0]["params"]
        self.assertIn("tp_pessoa_infrator='PJ'", p["where"])      # pessoa física não chega a ser lida
        self.assertIn("timestamp '2026-07-01 00:00:00'", p["where"])
        self.assertEqual([x["params"]["resultOffset"] for x in pedidos], [0, 1000])

    def test_seleciona_mineracao_e_deixa_o_resto_fora(self):
        a, _ = rodar(auto("A1", "Fazer funcionar atividade de extração de ouro sem a licença ambiental"),
                     auto("A2", "Transportar carvão sem documento de origem"),
                     auto("A3", "Captar água mineral sem outorga"),
                     auto("A4", "Lançar resíduo em curso d'água", autuado="MINERAÇÃO EXEMPLO LTDA"),
                     auto("A5", "Romper barragem de rejeito", dia=(2026, 1, 5)))
        self.assertEqual([x.situacao == "selecionado" for x in a], [True, False, False, True, False])
        self.assertEqual(a[0].id_evento, "ibama-auto-a1")
        self.assertEqual((a[0].campos_evento["data_evento"], a[0].campos_evento["cnpj"]), ("2026-10-08", "00000000000191"))

    def test_pontos(self):
        a, _ = rodar(auto("A1", "Atividade de mineração sem a licença ambiental"),
                     auto("A2", "Operar barragem de rejeito em desacordo com a licença", 2000000),
                     auto("A3", "Transportar produtos perigosos", 2500, autuado="MINERAÇÃO EXEMPLO LTDA"),
                     auto("A4", "Atividade de mineração sem a licença ambiental", cancelado="S"))
        self.assertEqual([(x.pontos, x.prioridade) for x in a], [(60, "B"), (100, "A"), (20, "D"), (30, "C")])


if __name__ == "__main__":
    unittest.main()
