"""Mapa falso para testes: responde às URLs da régua com o recorte real de gandarela.json. Não acessa rede."""
import json
import os

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gandarela.json"), encoding="utf-8") as f:
    DADOS = json.load(f)
LONGE = [[-50.0, -19.0], [-49.99, -19.0], [-49.99, -18.99], [-50.0, -19.0]]     # Triângulo: longe dos dois processos


def _colecao(*pares):
    feicoes = [{"type": "Feature", "properties": p, "geometry": {"type": "Polygon", "coordinates": [c]}} for p, c in pares]
    return {"type": "FeatureCollection", "features": feicoes, "totalFeatures": len(feicoes)}


class Mapa:
    """`baixar(url, params)` do Cruzador. `trocas` {trecho do typeNames: resposta ou exceção} simula falha de uma camada."""

    def __init__(self, **trocas):
        self.trocas, self.pedidos = trocas, []

    def __call__(self, url, params):
        camada = params.get("typeNames") or params["where"]
        self.pedidos.append(camada)
        for trecho, resposta in self.trocas.items():
            if trecho in camada:
                if isinstance(resposta, Exception):
                    raise resposta
                return json.dumps(resposta).encode()
        if "where" in params:
            return json.dumps(_colecao(*(({"DSProcesso": p}, c) for p, c in DADOS["processos"].items() if f"'{p}'" in camada))).encode()
        longe = {"nome_uc": "Longe", "grupo": "Proteção Integral", "terrai_nom": "Longe", "nm_comunid": "Longe", "nome": "Longe", "fase": "RTID"}
        pares = [(longe, LONGE)]
        if "federais" in camada:
            pares.append(({k: DADOS["parque"][k] for k in ("nome_uc", "grupo")}, DADOS["parque"]["contorno"]))
        return json.dumps(_colecao(*pares)).encode()
