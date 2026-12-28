"""Versão 2 de três regras, corrigida pela leitura real de 28/12/2026. Exemplos copiados das fontes. Sem rede."""
import json
import os
import unittest
from datetime import date

import acesso
import adaptadores
import execucao_generica
import gerar_sementes_regras
import motor_regras
import regras_config
from test_adaptadores import Sessao
from test_regras_temas_2 import BANDAS, BUSCA, CONFIG as V1, FONTES, VAZIA, dou, licenca, tabela

AQUI = os.path.dirname(os.path.abspath(__file__))
HOJE = date(2026, 12, 28)
CARTAS = os.path.join(AQUI, "..", "..", "cartas", "regras")
with open(os.path.join(CARTAS, "minera-minas-20261230-ajustes.json"), encoding="utf-8") as f:
    LOTE = json.load(f)
V2 = {r["config"]["chave"]: r["config"] for r in LOTE["regras"]}
with open(os.path.join(CARTAS, "minera-minas-20261228-temas.json"), encoding="utf-8") as f:
    ANTERIOR = json.load(f)
SOPLE = next(r for r in ANTERIOR["regras"] if (r.get("config") or {}).get("chave") == "areas-arrematadas-anm")
SOPLE_URL = ANTERIOR["fontes_novas"][SOPLE["fonte_nova"]]["url_base"]


def rodar(regra, url, paginas):
    sessao = Sessao(lambda p: paginas[min(len(sessao.pedidos), len(paginas)) - 1])
    a = acesso.Acessador("REGRAS", session=sessao, hosts_autorizados=(url.split("/")[2],), espera=lambda x: None)
    c = adaptadores.capturar(regra["adaptador"], regra["captura"], url, a, HOJE)
    return [motor_regras.avaliar(regra, r.campos, BANDAS, HOJE).situacao for r in c.registros]


class TestAjustes(unittest.TestCase):
    def test_regras_validas_na_versao_2_e_na_mesma_fonte(self):
        for c in V2.values():
            self.assertEqual(regras_config.erros_config(c), [], c["chave"])
        urls = {"areas-arrematadas-anm": SOPLE_URL, **{k: FONTES[k] for k in ("licencas-pilhas-semad", "dou-comunidades")}}
        for r in LOTE["regras"]:
            self.assertEqual(r["versao"], 2)
            self.assertEqual(r["fonte"], gerar_sementes_regras._id("minera-minas", "fonte", urls[r["config"]["chave"]]))

    def test_arquivo_da_anm_com_marca_de_ordem_de_bytes(self):
        colunas = list(V2["areas-arrematadas-anm"]["captura"]["campos"].values())
        linha = dict(zip(colunas, [""] * len(colunas)), Rodada="9", UnidadeFederacao="Minas Gerais", Situacao="Arrematada",
                     NomeVencedor="EMPRESA LTDA", CpfCnpjVencedor="00.000.000/0001-91")
        corpo = ("\ufeff" + ";".join(colunas) + "\n" + ";".join(linha[c] for c in colunas) + "\n").encode("utf-8")
        with self.assertRaises(adaptadores.ErroAdaptador):
            rodar(SOPLE["config"], SOPLE_URL, [corpo])
        self.assertEqual(rodar(V2["areas-arrematadas-anm"], SOPLE_URL, [corpo]), ["selecionado"])

    def test_nome_de_quem_ficou_fora_nao_vai_para_o_registro_publico(self):
        areas, pilhas = V2["areas-arrematadas-anm"], V2["licencas-pilhas-semad"]
        a = execucao_generica._id_no_registro(areas, "sople-arremate-1-fulano-de-tal")
        self.assertRegex(a, r"^sople-arremate-[0-9a-f]{10}$")
        self.assertNotEqual(a, execucao_generica._id_no_registro(areas, "sople-arremate-2-fulano-de-tal"))
        self.assertIsNone(execucao_generica._id_no_registro(areas, None))
        self.assertEqual(execucao_generica._id_no_registro(pilhas, "semad-pilha-1"), "semad-pilha-1")

    def test_pilhas_sem_unidade_de_tratamento(self):
        paginas = [tabela(
            licenca("LAC 1", "classe 3", "A-05-04-6-Pilha de rejeito/estéril de rochas ornamentais e de revestimento"),
            licenca("LAC 1", "classe 4", "A-05-01-0-unidade de Tratamento de Minerais - uTM, com tratamento a seco")).encode(), VAZIA.encode()]
        self.assertEqual(rodar(V1["licencas-pilhas-semad"], FONTES["licencas-pilhas-semad"], paginas), ["selecionado"] * 2)
        self.assertEqual(rodar(V2["licencas-pilhas-semad"], FONTES["licencas-pilhas-semad"], paginas), ["selecionado", "descartado"])

    def test_comunidades_so_de_minas(self):
        incra = "Ministério do Desenvolvimento Agrário/Instituto Nacional de Colonização e Reforma Agrária"
        texto = "delimitação do território da comunidade remanescente de quilombo"
        pagina = dou(BUSCA,
                     {"title": "Edital nº 2428/2026", "artType": "Edital", "content": texto, "hierarchyStr": incra + "/Superintendência Regional no Espírito Santo"},
                     {"title": "Portaria nº 2.404", "content": texto, "hierarchyStr": incra},
                     {"title": "Edital nº 1", "artType": "Edital", "content": texto, "hierarchyStr": incra + "/Superintendência Regional em Minas Gerais"},
                     {"title": "Portaria nº 2", "content": texto + ", em Paracatu/MG", "hierarchyStr": incra}).encode()
        url = FONTES["dou-comunidades"]
        self.assertEqual(rodar(V1["dou-comunidades"], url, [pagina])[:4], ["selecionado"] * 4)
        self.assertEqual(rodar(V2["dou-comunidades"], url, [pagina])[:4], ["descartado", "descartado", "selecionado", "selecionado"])


if __name__ == "__main__":
    unittest.main()
