"""Consolidação dos atos em um dossiê por proposição, com deduplicação.

Chave de um ato = proposição + data do Diário + página + tipo + hash do trecho. Rodar de novo o mesmo
Diário (ou juntar com uma saída anterior via --base) não cria ato repetido.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Dict, Iterable, List, Optional

from reconhecimento import Ato, Proposicao, sem_acento

TIPOS_RETIRADA = ("retirada_pauta", "retirada_tramitacao")


def chave(p: Proposicao, data_diario: str, ato_tipo: str, pagina: int, trecho: str) -> str:
    norm = re.sub(r"\s+", " ", sem_acento(trecho)).strip()
    h = hashlib.sha1(norm.encode("utf-8")).hexdigest()[:12]
    return f"{p.id}|{data_diario}|p{pagina}|{ato_tipo}|{h}"


def novo_dossie(p: Proposicao) -> Dict:
    return {"id": p.id, "tipo": p.tipo, "numero": p.numero, "ano": p.ano, "rotulo": p.rotulo,
            "aberto_em": None, "vinculos": [], "atos": [], "ficha": None}


def acrescentar(dossies: Dict[str, Dict], data_diario: str, arquivo: str, atos: Iterable[Ato],
                vinculos: Iterable, contadores: Counter) -> None:
    for a in atos:
        d = dossies.setdefault(a.proposicao.id, novo_dossie(a.proposicao))
        k = chave(a.proposicao, data_diario, a.tipo, a.pagina, a.trecho)
        if any(x["chave"] == k for x in d["atos"]):
            contadores["atos_ja_existentes"] += 1
            continue
        d["atos"].append({"chave": k, "tipo": a.tipo, "diario": data_diario, "arquivo": arquivo,
                          "pagina": a.pagina, "vinculo": a.vinculo, "trecho": a.trecho})
        contadores["atos_novos"] += 1
    for msg, p, pagina in vinculos:
        d = dossies.setdefault(p.id, novo_dossie(p))
        v = {"mensagem": msg, "diario": data_diario, "pagina": pagina}
        if v not in d["vinculos"]:
            d["vinculos"].append(v)


def fechar(dossies: Dict[str, Dict]) -> None:
    """Ordena atos e marca a abertura do dossiê (primeiro Diário e página em que a proposição aparece)."""
    for d in dossies.values():
        d["atos"].sort(key=lambda x: (x["diario"], x["pagina"], x["tipo"]))
        if d["atos"]:
            primeiro = d["atos"][0]
            d["aberto_em"] = {"diario": primeiro["diario"], "pagina": primeiro["pagina"], "tipo": primeiro["tipo"]}


def resumo(dossies: Dict[str, Dict], foco: Optional[Iterable[str]] = None) -> Dict:
    ids = list(foco) if foco else sorted(dossies)
    out = {}
    for pid in ids:
        d = dossies.get(pid)
        if not d:
            out[pid] = {"dossies": 0}
            continue
        chaves = Counter(a["chave"] for a in d["atos"])
        retiradas = [a for a in d["atos"] if a["tipo"] in TIPOS_RETIRADA]
        out[pid] = {
            "dossies": 1,
            "atos": len(d["atos"]),
            "retiradas": len(retiradas),
            "retiradas_paginas": [f'{a["diario"]} p.{a["pagina"]}' for a in retiradas],
            "duplicados": sum(n - 1 for n in chaves.values() if n > 1),
            "atos_sem_pagina": sum(1 for a in d["atos"] if not a.get("pagina")),
            "aberto_em": d["aberto_em"],
            "ficha": (d.get("ficha") or {}).get("status"),
        }
    return out


def de_saida_anterior(dados: Dict) -> Dict[str, Dict]:
    return {d["id"]: d for d in dados.get("dossies", [])}
