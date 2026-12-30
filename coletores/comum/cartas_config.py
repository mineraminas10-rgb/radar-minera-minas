"""Leitura dos valores de configuração dos coletores a partir das cartas (cartas/base/*.json).

Etapa "coletores leem a carta": cada constante editorial de M6, M8, M9A e do filtro de descoberta
continua escrita no código como VALOR PADRÃO, mas o valor usado na execução vem da carta.

    EMPRESAS_RELEVANTES = cartas_config.valor(
        "direitos-minerarios", "modulos.M9A.watchlist.empresas_relevantes", EMPRESAS_RELEVANTES)

Regras:
  * Origem escolhida por RADAR_CARTAS_ORIGEM: "carta" (padrão) ou "codigo" (reversão: usa os valores
    escritos no código, sem abrir nenhuma carta).
  * Fail closed: carta ausente, JSON inválido, schema errado ou campo ausente levanta ErroCarta na
    importação do módulo — o coletor não roda com configuração pela metade.
  * O valor da carta é convertido para a mesma forma do valor padrão (set, tuple, list de sets...),
    para que o resto do código não perceba diferença.
  * Pasta das cartas: RADAR_CARTAS_DIR, ou <raiz do repositório>/cartas/base.
Não acessa rede nem banco.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
DIR_PADRAO = os.path.join(RAIZ, "cartas", "base")
SCHEMA = "radar-carta/1"
VAR_ORIGEM = "RADAR_CARTAS_ORIGEM"
VAR_DIR = "RADAR_CARTAS_DIR"
DIR_AJUSTES = os.path.join(RAIZ, "cartas", "ajustes")
VAR_AJUSTES = "RADAR_CARTAS_AJUSTES_DIR"

_cache: Dict[str, dict] = {}
_cache_ajustes: Dict[str, dict] = {}


class ErroCarta(RuntimeError):
    """Carta ausente ou inválida: a coleta não pode continuar."""


def origem() -> str:
    o = (os.environ.get(VAR_ORIGEM) or "carta").strip().lower()
    if o not in ("carta", "codigo"):
        raise ErroCarta(f"{VAR_ORIGEM} deve ser 'carta' ou 'codigo' (recebido {o!r})")
    return o


def diretorio() -> str:
    return os.environ.get(VAR_DIR) or DIR_PADRAO


def limpar_cache() -> None:
    _cache.clear()
    _cache_ajustes.clear()


def carregar(tema: str) -> dict:
    caminho = os.path.join(diretorio(), f"{tema}.json")
    if caminho in _cache:
        return _cache[caminho]
    try:
        with open(caminho, encoding="utf-8") as f:
            carta = json.load(f)
    except FileNotFoundError:
        raise ErroCarta(f"Carta {tema!r} não encontrada em {caminho}") from None
    except json.JSONDecodeError as e:
        raise ErroCarta(f"Carta {tema!r} com JSON inválido: {e}") from None
    if not isinstance(carta, dict) or carta.get("schema") != SCHEMA:
        raise ErroCarta(f"Carta {tema!r} sem schema {SCHEMA}")
    if carta.get("tema") != tema:
        raise ErroCarta(f"Carta {caminho} declara tema {carta.get('tema')!r}, esperado {tema!r}")
    _cache[caminho] = carta
    return carta


def _como(padrao: Any, v: Any, onde: str) -> Any:
    """Converte o valor da carta (JSON) para a forma do valor padrão do código."""
    if isinstance(padrao, frozenset):
        return frozenset(v)
    if isinstance(padrao, set):
        return set(v)
    if isinstance(padrao, (list, tuple)):
        if not isinstance(v, list):
            raise ErroCarta(f"{onde}: esperado lista na carta, veio {type(v).__name__}")
        itens = []
        for i, x in enumerate(v):
            # Tuplas heterogêneas (ex.: ("trecho", 8.0)) convertem posição a posição; listas homogêneas
            # usam o primeiro elemento do padrão como modelo.
            if isinstance(padrao, tuple) and len(padrao) == len(v):
                modelo = padrao[i]
            else:
                modelo = padrao[0] if padrao else None
            itens.append(_como(modelo, x, f"{onde}[{i}]"))
        return tuple(itens) if isinstance(padrao, tuple) else itens
    if isinstance(padrao, dict):
        if not isinstance(v, dict):
            raise ErroCarta(f"{onde}: esperado objeto na carta, veio {type(v).__name__}")
        return {k: _como(padrao.get(k), x, f"{onde}.{k}") for k, x in v.items()}
    if isinstance(padrao, float) and isinstance(v, int) and not isinstance(v, bool):
        return float(v)
    return v


def valor(tema: str, caminho: str, padrao: Any) -> Any:
    """Valor do campo `caminho` (separado por pontos) da carta `tema`, na forma de `padrao`.

    Com RADAR_CARTAS_ORIGEM=codigo devolve `padrao` sem abrir a carta."""
    if origem() == "codigo":
        return padrao
    v: Any = carregar(tema)
    for chave in caminho.split("."):
        if not isinstance(v, dict) or chave not in v:
            raise ErroCarta(f"Carta {tema!r}: campo {caminho!r} ausente")
        v = v[chave]
    return _como(padrao, v, f"{tema}:{caminho}")


def opcional(tema: str, caminho: str) -> Any:
    """Bloco que só algumas regras de carteira trazem. Ausente (ou com RADAR_CARTAS_ORIGEM=codigo): None, e nada muda."""
    if origem() == "codigo":
        return None
    achado = _achar(carregar(tema), caminho)
    return achado if achado is not None else _achar(_ajuste(tema), caminho)


def _achar(v: Any, caminho: str) -> Any:
    for chave in caminho.split("."):
        if not isinstance(v, dict) or chave not in v:
            return None
        v = v[chave]
    return v


def _ajuste(tema: str) -> dict:
    """cartas/ajustes/<tema>.json: blocos opcionais da rodada diária pela carta-base, que continua igual ao código.
    A coleta por regra de carteira (RADAR_CARTAS_DIR) não passa por aqui: a regra traz tudo o que vale para ela
    (acidentes-semad a partir da versão 4 e movimentacoes-anm a partir da versão 6 trazem estes mesmos blocos)."""
    pasta = os.environ.get(VAR_AJUSTES) or (DIR_AJUSTES if diretorio() == DIR_PADRAO else None)
    caminho = pasta and os.path.join(pasta, f"{tema}.json")
    if not caminho or not os.path.exists(caminho):
        return {}
    if caminho not in _cache_ajustes:
        try:
            with open(caminho, encoding="utf-8") as f:
                a = json.load(f)
        except json.JSONDecodeError as e:
            raise ErroCarta(f"Ajuste da carta {tema!r} com JSON inválido: {e}") from None
        if not isinstance(a, dict) or a.get("schema") != SCHEMA or a.get("tema") != tema:
            raise ErroCarta(f"Ajuste da carta {tema!r} sem schema {SCHEMA} ou de outro tema")
        _cache_ajustes[caminho] = a
    return _cache_ajustes[caminho]


def usadas() -> Dict[str, dict]:
    """Versão de cada carta já carregada nesta execução (para registrar no resumo da execução)."""
    return {c["tema"]: {"versao": c.get("versao"), "status": c.get("status")} for c in _cache.values()}
