"""Validação isolada dos mapas: mesmo caso real do teste de relevância, sem rede."""
import json
import unittest

import validar_mapas as v
from test_relevancia import FORA, NO_PARQUE, Mapa

with open(v.REGUA_PADRAO, encoding="utf-8") as f:
    REGUA = json.load(f)


class TestValidarMapas(unittest.TestCase):
    def test_separa_sobreposicao_de_proximidade_e_guarda_a_procedencia(self):
        r = v.validar(REGUA, [NO_PARQUE, FORA], Mapa())
        self.assertTrue(r["aprovada"], r["camadas_nao_lidas"])
        self.assertEqual([(len(c["sobreposicao"]), len(c["proximidade"])) for c in r["casos"]], [(1, 0), (0, 0)])
        self.assertTrue(all(c["versao_sha256"] and c["consultado_em"] for c in r["camadas_lidas"]))
        self.assertIn("não definição legal", r["aviso"])

    def test_camada_fora_do_ar_reprova_a_validacao(self):
        r = v.validar(REGUA, [NO_PARQUE], Mapa(federais=ConnectionError("fora do ar")))
        self.assertFalse(r["aprovada"])
        self.assertIn("uc-protecao-integral-federal", r["camadas_nao_lidas"])

    def test_recusa_ambiente_com_credencial_do_banco(self):
        with self.assertRaises(SystemExit):
            v.exigir_isolamento({"SUPABASE_URL": "x"})
        v.exigir_isolamento({"PATH": "x"})

    def test_so_acessa_os_sites_citados_na_regua(self):
        self.assertEqual(v.hosts(v.configuracao(REGUA)), ("geo.anm.gov.br", "geoserver.meioambiente.mg.gov.br"))


if __name__ == "__main__":
    unittest.main()
