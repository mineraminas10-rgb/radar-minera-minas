"""Leitura do Diário do Legislativo da ALMG (PDF) em texto corrido, guardando a página de cada trecho.

Não acessa rede. Recebe o caminho de um PDF já baixado (L<AAAAMMDD>.pdf) e devolve o texto limpo
(sem cabeçalho e rodapé de página) com um mapa de posição -> página física (1 = primeira página do PDF).
"""
from __future__ import annotations

import bisect
import hashlib
import io
import os
import re
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

_RE_ARQUIVO = re.compile(r"L(\d{4})(\d{2})(\d{2})\.pdf$", re.IGNORECASE)
_RE_RODAPE = re.compile(r"^\s*P[áa]gina\s+\d+\s+de\s+\d+\b.*$", re.IGNORECASE)
_RE_DATA_CABECALHO = re.compile(
    r"^\s*(Segunda-feira|Ter[çc]a-feira|Quarta-feira|Quinta-feira|Sexta-feira|S[áa]bado|Domingo),"
    r"\s+\d{1,2}\s+de\s+\w+\s+de\s+\d{4}\s*$", re.IGNORECASE)
_RE_HIFEN_FIM = re.compile(r"(\w)-\n(?=[a-zà-ÿ])")


@dataclass
class Diario:
    data: str            # AAAA-MM-DD
    arquivo: str
    sha256: str
    paginas: int
    texto: str
    # inicio[i] = posição em `texto` onde começa a página i+1
    inicio: List[int] = field(default_factory=list)

    def pagina_de(self, pos: int) -> int:
        return bisect.bisect_right(self.inicio, pos)


def data_do_arquivo(caminho: str) -> Optional[str]:
    m = _RE_ARQUIVO.search(os.path.basename(caminho))
    if not m:
        return None
    a, mes, d = (int(x) for x in m.groups())
    return date(a, mes, d).isoformat()


def limpar_pagina(bruto: str) -> str:
    linhas = []
    for ln in (bruto or "").splitlines():
        if _RE_RODAPE.match(ln) or _RE_DATA_CABECALHO.match(ln):
            continue
        linhas.append(ln.rstrip())
    txt = "\n".join(linhas)
    txt = _RE_HIFEN_FIM.sub(r"\1", txt)  # "pressu-\npostos" -> "pressupostos"
    return txt


def montar(paginas: List[str], data: str, arquivo: str = "", sha256: str = "") -> Diario:
    """Junta as páginas num texto só. Usado também pelos testes, sem PDF."""
    partes, inicio, pos = [], [], 0
    for p in paginas:
        inicio.append(pos)
        t = limpar_pagina(p) + "\n"
        partes.append(t)
        pos += len(t)
    return Diario(data=data, arquivo=arquivo, sha256=sha256, paginas=len(paginas),
                  texto="".join(partes), inicio=inicio)


def ler_pdf(caminho: str) -> Diario:
    data = data_do_arquivo(caminho)
    if not data:
        raise ValueError(f"nome de arquivo fora do padrão L<AAAAMMDD>.pdf: {caminho}")
    with open(caminho, "rb") as f:
        return ler_bytes(f.read(), data, os.path.basename(caminho))


def ler_bytes(corpo: bytes, data: str, arquivo: str) -> Diario:
    """Mesma leitura, para PDF recebido da rede (edição ou errata)."""
    import pdfplumber  # só aqui: os testes de texto não precisam da biblioteca

    with pdfplumber.open(io.BytesIO(corpo)) as pdf:
        paginas = [(pg.extract_text() or "") for pg in pdf.pages]
    if not any(p.strip() for p in paginas):
        raise ValueError(f"PDF sem texto extraível (precisaria de OCR): {arquivo}")
    return montar(paginas, data, arquivo, hashlib.sha256(corpo).hexdigest())
