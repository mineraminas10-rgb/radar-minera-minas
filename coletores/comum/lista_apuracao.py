"""Conferência do bloco `modulos.M9A.encaminhamento.lista_a_apurar` quando ele vem dentro de uma regra de carteira.

A lista diz que transferência de direitos fica em apuração em vez de ir para o arquivo. Não dá ponto nem muda nota; quem a
aplica é signals.a_apurar, do M9A.
"""
from __future__ import annotations

from typing import List

CAMINHO = "modulos.M9A.encaminhamento.lista_a_apurar"
CAMPOS = {"ativo", "objetos", "fases", "atualidade_dias", "atualidade_dias_entre_grandes", "exige_um_de", "texto"}
FASES = ("pedido", "negativa", "efetiva", "indefinida")
REFORCOS = ("empresa_relevante", "mineral_estrategico", "varios_municipios")


def erros(cfg) -> List[str]:
    if not isinstance(cfg, dict) or set(cfg) != CAMPOS:
        return [f"{CAMINHO}: precisa ter exatamente {sorted(CAMPOS)}"]
    saida = [] if isinstance(cfg["ativo"], bool) else [f"{CAMINHO}.ativo: verdadeiro ou falso"]
    for k in ("objetos", "fases", "exige_um_de"):
        if not isinstance(cfg[k], list) or not cfg[k] or any(not isinstance(t, str) or not t.strip() for t in cfg[k]):
            saida.append(f"{CAMINHO}.{k}: lista de textos")
        elif (k == "fases" and set(cfg[k]) - set(FASES)) or (k == "exige_um_de" and set(cfg[k]) - set(REFORCOS)):
            saida.append(f"{CAMINHO}.{k}: só {list(FASES if k == 'fases' else REFORCOS)}")
    saida += [f"{CAMINHO}.{k}: inteiro de 1 a 3650" for k in ("atualidade_dias", "atualidade_dias_entre_grandes")
              if isinstance(cfg[k], bool) or not isinstance(cfg[k], int) or not 1 <= cfg[k] <= 3650]
    return saida + ([] if isinstance(cfg["texto"], str) and cfg["texto"].strip() else [f"{CAMINHO}.texto: texto que a editora lê"])
