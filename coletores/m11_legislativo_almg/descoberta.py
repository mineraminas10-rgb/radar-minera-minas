"""Descobre as edições do Diário do Legislativo na página oficial de listagem da ALMG.

A lista é a única prova de que uma edição existe: há dias sem Diário, então o endereço do PDF nunca é adivinhado
pela data. Página sem nenhuma edição reconhecível é erro (a página mudou), não "zero edições".
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import List, Tuple
from urllib.parse import urljoin

MAX_PAGINAS = 30
_RE_ARTIGO = re.compile(r"<article\b.*?</article>", re.IGNORECASE | re.DOTALL)
_RE_DATA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_RE_LINK = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", re.IGNORECASE | re.DOTALL)
_RE_TAG = re.compile(r"<[^>]+>")


class PaginaMudou(ValueError):
    """A listagem não tem o formato conhecido."""


@dataclass
class Edicao:
    data: str                       # AAAA-MM-DD, como está na lista
    url: str
    erratas: List[str] = field(default_factory=list)


def ler_lista(pagina: str, url_pagina: str) -> List[Edicao]:
    saida = []
    for artigo in _RE_ARTIGO.findall(pagina):
        texto = html.unescape(_RE_TAG.sub(" ", artigo))
        m = _RE_DATA.search(texto)
        links = [(html.unescape(_RE_TAG.sub("", rotulo)).strip().lower(), urljoin(url_pagina, html.unescape(u)))
                 for u, rotulo in _RE_LINK.findall(artigo)]
        edicoes = [u for rotulo, u in links if rotulo in ("edição", "edicao")]
        if not m or not edicoes:
            continue
        dia = datetime.strptime(m.group(1), "%d/%m/%Y").date().isoformat()
        erratas = [u for rotulo, u in links if rotulo.startswith("errata")]
        # Mais de uma edição no mesmo dia (edição extra): cada PDF é um Diário; as erratas ficam com o primeiro.
        saida += [Edicao(dia, u, erratas if n == 0 else []) for n, u in enumerate(edicoes)]
    if not saida:
        raise PaginaMudou(f"nenhuma edição reconhecida em {url_pagina}: a página de listagem mudou?")
    return saida


def descobrir(acessador, url_lista: str, desde: date, ate: date) -> Tuple[List[Edicao], bool]:
    """Edições entre `desde` e `ate`, da mais antiga para a mais nova, e se a lista foi lida até o começo da janela."""
    achadas, vistas = {}, set()
    for n in range(1, MAX_PAGINAS + 1):
        r = acessador.get(url_lista, params={"pagina": n} if n > 1 else None, metodo_acesso="lista_de_edicoes")
        lista = ler_lista(r.texto, url_lista)
        urls = {e.url for e in lista}
        if urls <= vistas:
            raise PaginaMudou(f"{url_lista} repetiu a mesma página: a paginação mudou?")
        vistas |= urls
        achadas.update({e.url: e for e in lista if desde.isoformat() <= e.data <= ate.isoformat()})
        if min(e.data for e in lista) < desde.isoformat():
            return sorted(achadas.values(), key=lambda e: (e.data, e.url)), True
    return sorted(achadas.values(), key=lambda e: (e.data, e.url)), False
