"""Cruzamento da área de um processo minerário com camadas oficiais (unidade de conservação, terra indígena...).

Só mede: diz quais feições a área sobrepõe ou de quais está perto. O que isso vale na régua é decidido em
relevancia.py. Endereços, camadas, filtros e distâncias vêm da regra da carteira; nada disso está escrito aqui.

Cada camada é baixada INTEIRA uma vez por rodada (as de Minas têm poucos MB) e o cálculo é local. Não se usa o filtro
espacial do servidor: no GeoServer da IDE-Sisema ele espera latitude antes de longitude e, com a ordem trocada, responde
"nada encontrado" sem erro. Camada vazia, cortada ou fora do ar conta como falha, nunca como "sem impacto".

O shapely só é importado na hora de medir: quem apenas valida a regra não precisa dele instalado.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from typing import Dict, List, Optional

COM_ACHADO, SEM_ACHADO, NAO_REALIZADO = "com_achado", "sem_sobreposicao", "indeterminado"
PROJECAO = "plano local equirretangular sobre SIRGAS 2000 (EPSG:4674)"
_RAIO_TERRA_KM = 6371.0088


class FalhaDeCamada(RuntimeError):
    """A fonte não respondeu, ou respondeu algo que não dá para usar."""


def _projetar(geom, lat0: float):
    """Graus (SIRGAS 2000) para km num plano local. Para até algumas dezenas de km o erro é menor que 1%."""
    from shapely.affinity import scale
    k = math.radians(1) * _RAIO_TERRA_KM
    return scale(geom, k * math.cos(math.radians(lat0)), k, origin=(0, 0))


def _geometria(feicao: dict):
    from shapely.geometry import shape
    from shapely.validation import make_valid
    bruta = feicao.get("geometry")
    if not bruta:
        return None
    g = shape(bruta)
    return g if g.is_valid else make_valid(g)


def medir(area, camada: dict, feicoes: List[dict]) -> List[dict]:
    """Feições da camada que a área sobrepõe ou das quais está a até `distancia_km`."""
    lat0 = area.centroid.y
    plano = _projetar(area, lat0)
    margem = camada["distancia_km"] / (math.radians(1) * _RAIO_TERRA_KM)
    folga = margem / max(math.cos(math.radians(lat0)), 0.1) * 1.05 + 1e-9
    x0, y0, x1, y1 = area.bounds
    achados = []
    for f in feicoes:
        g = _geometria(f)
        if g is None or g.is_empty:
            continue
        a0, b0, a1, b1 = g.bounds
        if a0 > x1 + folga or a1 < x0 - folga or b0 > y1 + folga or b1 < y0 - folga:
            continue
        g = _projetar(g, lat0)
        sobrepoe_ha = plano.intersection(g).area * 100
        distancia = plano.distance(g)
        if sobrepoe_ha > 0 and sobrepoe_ha >= camada["sobreposicao_min_ha"]:
            relacao = "sobreposicao"
        elif g.area == 0 and distancia == 0:
            relacao = "dentro_da_area"          # camada de pontos: não existe área de sobreposição a calcular
        elif camada["distancia_km"] > 0 and distancia <= camada["distancia_km"]:
            relacao = "proximidade"
        else:
            continue
        propriedades = f.get("properties") or {}
        contexto = {rotulo: propriedades[campo] for campo, rotulo in (camada.get("campos_contexto") or {}).items() if propriedades.get(campo) not in (None, "")}
        achados.append({"camada": camada["chave"], "tipo": camada["tipo"], "relacao": relacao,
                        "nome": propriedades.get(camada["campo_nome"]),
                        "sobreposicao_ha": round(sobrepoe_ha, 2) if g.area else None, "distancia_km": round(distancia, 2),
                        **({"contexto": contexto} if contexto else {})})
    return sorted(achados, key=lambda a: (a["relacao"] == "proximidade", a["distancia_km"], -(a["sobreposicao_ha"] or 0), str(a["nome"])))


def _chave(v) -> str:
    from criticidade import normalizar
    return normalizar(v)


def _impressao(feicoes: List[dict]) -> str:
    """Versão do que foi lido. As fontes não publicam número de versão: vale o conteúdo, sem a hora da resposta."""
    return hashlib.sha256(json.dumps(feicoes, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _filtrar(camada: dict, feicoes: List[dict]) -> List[dict]:
    for modo, manter in (("incluir", True), ("excluir", False)):
        f = camada.get(modo)
        if not f:
            continue
        if not any(f["campo"] in (x.get("properties") or {}) for x in feicoes):
            raise FalhaDeCamada(f"campo {f['campo']!r} não existe na camada")
        valores = {_chave(v) for v in f["valores"]}
        feicoes = [x for x in feicoes if (_chave(x["properties"].get(f["campo"])) in valores) is manter]
        if not feicoes:
            raise FalhaDeCamada(f"filtro {modo} de {f['campo']!r} não deixou nenhuma feição")
    return feicoes


class Cruzador:
    """Uma instância por rodada: guarda as camadas já baixadas. `baixar(url, params)` devolve o corpo em bytes."""

    def __init__(self, config: dict, baixar):
        self.config, self.baixar = config, baixar
        self._camadas: Dict[str, object] = {}
        self._procedencia: Dict[str, dict] = {}

    def _geojson(self, url: str, params: dict) -> dict:
        try:
            d = json.loads(self.baixar(url, params))
        except Exception as e:  # noqa: BLE001 - rede, barreira ou resposta que não é JSON: tudo é "não consegui ler"
            raise FalhaDeCamada(f"{type(e).__name__}: {str(e)[:160]}") from e
        if not isinstance(d, dict) or not isinstance(d.get("features"), list):
            raise FalhaDeCamada(f"resposta sem feições: {str(d)[:160]}")
        return d

    def _feicoes(self, camada: dict) -> List[dict]:
        ja = self._camadas.get(camada["chave"])
        if ja is None:
            try:
                d = self._geojson(camada["url"], camada["parametros"])
                total = d.get("totalFeatures", d.get("numberMatched"))
                if not d["features"]:
                    raise FalhaDeCamada("camada vazia")
                if isinstance(total, int) and total != len(d["features"]):
                    raise FalhaDeCamada(f"camada cortada: {len(d['features'])} de {total}")
                ja = _filtrar(camada, d["features"])
                self._procedencia[camada["chave"]] = {
                    "chave": camada["chave"], "nome": camada["nome"], "fonte": camada["fonte"], "url": camada["url"],
                    "camada": camada["parametros"].get("typeNames"), "consultado_em": _agora(), "versao_sha256": _impressao(d["features"]),
                    "feicoes_lidas": len(d["features"]), "feicoes_usadas": len(ja), "precisao": camada["precisao"],
                    "distancia_km": camada["distancia_km"]}
            except FalhaDeCamada as e:
                ja = e
            self._camadas[camada["chave"]] = ja
        if isinstance(ja, FalhaDeCamada):
            raise ja
        return ja

    def _area(self, processos: List[str]):
        from shapely.ops import unary_union
        a = self.config["area_do_processo"]
        geoms, lidas = [], []
        for p in processos:
            valor = str(p).replace("'", "''")
            d = self._geojson(a["url"], {**a["parametros"], "where": f"{a['campo_processo']} = '{valor}'"})
            achadas = [g for g in map(_geometria, d["features"]) if g is not None and not g.is_empty]
            if not achadas:
                raise FalhaDeCamada(f"processo {p} sem área no mapa da ANM")
            geoms += achadas
            lidas += d["features"]
        area = unary_union(geoms)
        return area, {"fonte": a["fonte"], "url": a["url"], "processos": processos, "consultado_em": _agora(), "versao_sha256": _impressao(lidas),
                      "geometria": area.geom_type, "area_ha": round(_projetar(area, area.centroid.y).area * 100, 2), "calculo": PROJECAO,
                      "precisao": a["precisao"]}

    def cruzar(self, processos: List[str]) -> dict:
        """{situacao, achados, falhas, area, camadas_lidas, limitacoes}. Falha em parte das camadas sem nenhum achado =
        indeterminado: só há "sem sobreposição" quando todas as camadas da regra foram lidas."""
        limites = list(self.config.get("limitacoes") or [])
        try:
            area, procedencia = self._area(sorted(set(processos)))
        except FalhaDeCamada as e:
            return {"situacao": NAO_REALIZADO, "achados": [], "falhas": {"area_do_processo": str(e)}, "area": None,
                    "camadas_lidas": [], "limitacoes": limites}
        achados, falhas, lidas = [], {}, []
        for camada in self.config["camadas"]:
            try:
                achados += medir(area, camada, self._feicoes(camada))
                lidas.append(self._procedencia[camada["chave"]])
            except FalhaDeCamada as e:
                falhas[camada["chave"]] = str(e)
        situacao = COM_ACHADO if achados else NAO_REALIZADO if falhas else SEM_ACHADO
        return {"situacao": situacao, "achados": achados, "falhas": falhas, "area": procedencia, "camadas_lidas": lidas,
                "limitacoes": limites}


def erros(cfg, onde: str = "cruzamento") -> List[str]:
    """Erros da configuração do cruzamento (vazio = pode rodar)."""
    if not isinstance(cfg, dict) or not isinstance(cfg.get("camadas"), list) or not cfg["camadas"]:
        return [f"{onde}: precisa de area_do_processo e de ao menos uma camada"]
    saida = []

    def endereco(d, cam):
        if not str((d or {}).get("url") or "").startswith("https://") or not isinstance((d or {}).get("parametros"), dict):
            saida.append(f"{cam}: url https e parametros são obrigatórios")
        saida.extend(f"{cam}.{k}: ausente" for k in ("fonte", "precisao") if not (d or {}).get(k))

    a = cfg.get("area_do_processo")
    endereco(a, f"{onde}.area_do_processo")
    if not (a or {}).get("campo_processo"):
        saida.append(f"{onde}.area_do_processo.campo_processo: ausente")
    chaves = [c.get("chave") for c in cfg["camadas"]]
    if len(set(chaves)) != len(chaves) or not all(chaves):
        saida.append(f"{onde}.camadas: cada camada precisa de uma chave própria")
    for c in cfg["camadas"]:
        cam = f"{onde}.camadas.{c.get('chave')}"
        endereco(c, cam)
        if c.get("tipo") not in ("ambiental", "social"):
            saida.append(f"{cam}.tipo: 'ambiental' ou 'social'")
        saida.extend(f"{cam}.{k}: ausente" for k in ("nome", "campo_nome") if not c.get(k))
        for k in ("distancia_km", "sobreposicao_min_ha"):
            v = c.get(k)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100:
                saida.append(f"{cam}.{k}: número de 0 a 100 (está {v!r})")
        ctx = c.get("campos_contexto")
        if ctx is not None and not (isinstance(ctx, dict) and ctx and all(isinstance(v, str) and v.strip() for v in ctx.values())):
            saida.append(f"{cam}.campos_contexto: campo da camada -> nome que aparece no texto")
        for modo in ("incluir", "excluir"):
            if modo in c and not (isinstance(c[modo], dict) and c[modo].get("campo") and isinstance(c[modo].get("valores"), list) and c[modo]["valores"]):
                saida.append(f"{cam}.{modo}: precisa de campo e valores")
    return saida


def cruzador_da_regua(par: dict, acessador) -> Optional[Cruzador]:
    """Cruzador da régua em uso, ou None quando ela não pede cruzamento."""
    cfg = ((par["m9a"].get("relevancia") or {}).get("situacoes") or {}).get("impacto_potencial", {}).get("cruzamento")
    if not cfg:
        return None
    return Cruzador(cfg, lambda url, params: acessador.get(url, params, metodo_acesso="cruzamento_geografico").corpo)
