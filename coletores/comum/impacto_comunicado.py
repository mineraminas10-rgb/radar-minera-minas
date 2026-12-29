"""Módulo 8: separa impacto COMPROVADO de impacto POSSÍVEL na leitura do comunicado (M8-IMPACTO).

Só vale para a regra de carteira que trouxer `modulos.M8.gravidade.impacto`. Sem esse bloco, a leitura é a de antes.

    comprovado   o comunicado afirma o fato ("a polpa atingiu o córrego", "duas vítimas"): soma a nota de gravidade
    possivel     hipótese, prevenção ou simples menção ("pode atingir o rio", "risco à comunidade", "às margens do rio"):
                 nota zero, e o caso vai para a conferência de uma pessoa

Todos os termos e distâncias vêm da regra da carteira. Nada aqui confirma fato para publicação: isso é da revisão humana.
"""
from __future__ import annotations

import re
from typing import List, Optional

import cartas_config

CAMINHO = "modulos.M8.gravidade.impacto"
LISTAS = ("ressalvas", "ressalvas_depois", "termos_so_possiveis", "negacoes", "afirmacoes_curso_dagua", "negacoes_curso_dagua", "nomes_de_lugar")
NUMEROS = ("janela_ressalva_caracteres", "janela_ressalva_depois_caracteres", "janela_negacao_caracteres", "janela_afirmacao_caracteres")
_FIM_DE_FRASE = re.compile(r"[.;!?](?=\s|$)")


def erros(cfg) -> List[str]:
    if not isinstance(cfg, dict) or set(cfg) != {"versao", *LISTAS, *NUMEROS}:
        return [f"{CAMINHO}: precisa ter exatamente {sorted(('versao', *LISTAS, *NUMEROS))}"]
    saida = [f"{CAMINHO}.{k}: lista de textos" for k in LISTAS
             if not isinstance(cfg[k], list) or not cfg[k] or any(not isinstance(t, str) or not t.strip() for t in cfg[k])]
    saida += [f"{CAMINHO}.{k}: inteiro de 1 a 500" for k in NUMEROS
              if isinstance(cfg[k], bool) or not isinstance(cfg[k], int) or not 1 <= cfg[k] <= 500]
    return saida + ([] if str(cfg["versao"]).startswith("M8-IMPACTO-V") else [f"{CAMINHO}.versao: M8-IMPACTO-V..."])


def carregar() -> Optional[dict]:
    cfg = cartas_config.opcional("acidentes-ambientais", CAMINHO)
    if cfg is None:
        return None
    achados = erros(cfg)
    if achados:
        raise cartas_config.ErroCarta("; ".join(achados))
    return {**cfg, **{k: [t.lower() for t in cfg[k]] for k in LISTAS}}


def _na_frase(texto: str, inicio: int, fim: int, antes: int, depois: int) -> tuple:
    """Pedaços antes e depois do termo, sem atravessar o fim da frase."""
    a, d = texto[max(0, inicio - antes):inicio], texto[fim:fim + depois]
    cortes = [m.end() for m in _FIM_DE_FRASE.finditer(a)]
    corte = _FIM_DE_FRASE.search(d)
    return a[cortes[-1]:] if cortes else a, d[:corte.start()] if corte else d


def _tem(trecho: str, termos: List[str]) -> bool:
    """O termo casa pelo começo da palavra: 'pode' casa 'poderia', 'risco' não casa 'arisco'."""
    return any(re.search(r"(?<!\w)" + re.escape(t), trecho) for t in termos)


def posicoes(texto: str, termo: str):
    """Onde o termo aparece como começo de palavra."""
    return (m.start() for m in re.finditer(r"(?<!\w)" + re.escape(termo), texto))


def ler(cfg: dict, texto: str, termo: str, posicao: int, curso_dagua: bool = False) -> Optional[bool]:
    """`texto` já em minúsculas. True: esta ocorrência afirma o fato; False: hipótese ou menção; None: o texto nega o fato
    ou o termo é só nome de lugar ("município: Córrego Danta", "rua Rio Doce")."""
    fim = posicao + len(termo)
    oracao = _na_frase(texto, posicao, fim, cfg["janela_negacao_caracteres"], 1)[0].rsplit(",", 1)[-1]
    if _tem(oracao, cfg["negacoes"]) or texto[:posicao].rstrip().endswith(tuple(t.strip() for t in cfg["nomes_de_lugar"])):
        return None
    if termo.strip() in cfg["termos_so_possiveis"]:
        return False
    antes, depois = _na_frase(texto, posicao, fim, cfg["janela_ressalva_caracteres"], cfg["janela_ressalva_depois_caracteres"])
    if _tem(antes, cfg["ressalvas"]) or _tem(depois, cfg["ressalvas_depois"]):
        return False
    if not curso_dagua:
        return True
    if _tem(texto, cfg["negacoes_curso_dagua"]):     # o próprio comunicado diz que a água não foi atingida: não há o que afirmar
        return False
    antes, depois = _na_frase(texto, posicao, fim, cfg["janela_afirmacao_caracteres"], cfg["janela_afirmacao_caracteres"])
    return _tem(antes, cfg["afirmacoes_curso_dagua"]) or _tem(depois, cfg["afirmacoes_curso_dagua"])
