"""Conta votos nominais por Casa e confere com o resultado publicado. Sem rede, sem banco e sem IA.

Numa sessão conjunta as duas Casas votam em separado: o placar nunca é somado entre elas. Ausência na lista não é voto.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional

from motor_regras import normalizar

MAIORIA_ABSOLUTA = {"camara": 257, "senado": 41}      # rejeição de veto (Constituição, art. 66, § 4º)


def placar(votos: Iterable[Mapping[str, Any]], campo_voto: str, campo_nome: str, campo_uf: Optional[str] = None,
           uf: Optional[str] = None) -> Dict:
    """{'votos': {'Não': 447, ...}, 'total': n, 'repetidos': [...], 'da_uf': {...}}"""
    vistos, conta, da_uf, repetidos = {}, {}, {}, []
    for v in votos:
        nome, voto = str(v.get(campo_nome) or "").strip(), str(v.get(campo_voto) or "").strip()
        quem = (normalizar(nome), normalizar(v.get(campo_uf)) if campo_uf else "")
        if not nome or not voto:
            raise ValueError(f"voto sem nome ou sem valor: {dict(v)!r}"[:200])
        if quem in vistos:
            repetidos.append(nome)
            continue
        vistos[quem] = voto
        conta[voto] = conta.get(voto, 0) + 1
        if uf and campo_uf and normalizar(v.get(campo_uf)) == normalizar(uf):
            da_uf[voto] = da_uf.get(voto, 0) + 1
    return {"votos": conta, "total": len(vistos), "repetidos": repetidos, "da_uf": da_uf}


def veto(camara: Mapping, senado: Mapping, situacao_oficial: str) -> Dict:
    """Confere a situação do dispositivo com os votos. 'Não' ao veto é voto pela rejeição, e cada Casa precisa da maioria."""
    nao = {"camara": camara["votos"].get("Não", 0), "senado": senado["votos"].get("Não", 0)}
    calculado = "Rejeitado" if all(nao[c] >= MAIORIA_ABSOLUTA[c] for c in nao) else "Mantido"
    pendencias: List[str] = []
    if normalizar(calculado) != normalizar(situacao_oficial):
        pendencias.append(f"os votos dão {calculado!r} e a fonte informa {situacao_oficial!r}: conferir votação em cédula, nulidades e separações")
    return {"nao": nao, "calculado": calculado, "oficial": situacao_oficial, "confere": not pendencias, "pendencias": pendencias}
