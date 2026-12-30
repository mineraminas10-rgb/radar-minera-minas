"""Quando o nome de uma empresa grande é também uma palavra comum ("Vale").

"Vale" aparece em nomes de outras empresas (Mineração Vale do Piranga, Belo Vale de Lima Duarte). O bloco
identidade_empresas da carta do módulo diz como a empresa de verdade se escreve; sem o bloco, ou com ativo=false,
vale o casamento de sempre. A lista de empresas continua sendo a da régua.

    "identidade_empresas": {"ativo": true, "nomes": {"vale": {"nome_exato": ["vale"], "comeca_com": ["vale s a", "vale sa"]}}}
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional

import cartas_config


def _tokens(nome: Optional[str]) -> List[str]:
    t = unicodedata.normalize("NFKD", str(nome or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^\w\s]", " ", t).split()


def _textos(v) -> bool:
    return isinstance(v, list) and all(isinstance(t, str) and _tokens(t) for t in v)


def erros(cfg, onde: str) -> List[str]:
    """Conferência do bloco quando ele vem dentro de uma regra de carteira."""
    if not isinstance(cfg, dict) or set(cfg) != {"ativo", "nomes"} or not isinstance(cfg["ativo"], bool) or not isinstance(cfg["nomes"], dict) or not cfg["nomes"]:
        return [f"{onde}: precisa de ativo (verdadeiro ou falso) e nomes"]
    return [f"{onde}.nomes.{k}: nome_exato e/ou comeca_com, listas de textos" for k, n in cfg["nomes"].items()
            if not isinstance(n, dict) or not n or set(n) - {"nome_exato", "comeca_com"} or not all(_textos(v) for v in n.values()) or not any(n.values())]


def do_modulo(tema: str, modulo: str) -> Optional[dict]:
    """{empresa: como o nome se escreve} quando a carta liga a conferência; None = nada muda."""
    cfg = cartas_config.opcional(tema, f"modulos.{modulo}.identidade_empresas")
    if not cfg or cfg.get("ativo") is not True:
        return None
    nomes = cfg.get("nomes")
    if not isinstance(nomes, dict) or not nomes or any(not (n.get("nome_exato") or n.get("comeca_com")) for n in nomes.values()):
        raise cartas_config.ErroCarta(f"{tema}: identidade_empresas ligada sem nomes válidos")
    return nomes


def e_ela(nome: Optional[str], forma: dict) -> bool:
    t = _tokens(nome)
    return any(t == _tokens(x) for x in forma.get("nome_exato", [])) or any(
        t[:len(_tokens(x))] == _tokens(x) for x in forma.get("comeca_com", []))


def lista_para(nome: Optional[str], empresas: Iterable[str], identidade: Optional[dict]) -> List[str]:
    """Empresas da lista que ainda podem casar com `nome`: tira as de nome ambíguo que não são a empresa de verdade."""
    return [e for e in empresas if e not in (identidade or {}) or e_ela(nome, identidade[e])]
