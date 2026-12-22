"""
Módulo 7 — descoberta das reuniões da CMI no índice público COPAM.

Fonte (ROTAS-V1 M7): https://sistemas.meioambiente.mg.gov.br/reunioes/
Lista: GET /reuniao-copam/index-externo?ReuniaoCopamSearch[tipo_id]=15
Detalhe: GET /reuniao-copam/view-externo?id=

VALIDADO contra o HTML real do índice (GET 22/12/2026, filtro CMI tipo_id=15):
grid Yii2, 20 itens/página, data descendente, coluna "Unidade colegiada".
Recorte desta rodada: só CMI; janela = 30 dias atrás + datas futuras.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import List, Optional
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

URL_BASE = "https://sistemas.meioambiente.mg.gov.br/reunioes/"
URL_INDICE = urljoin(URL_BASE, "reuniao-copam/index-externo")
TIPO_ID_CMI = 15
MARCA_CMI = "cmi"
PARAM_TIPO = "ReuniaoCopamSearch[tipo_id]"

_RE_DATA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
_RE_ID_VIEW = re.compile(r"view-externo\?id=(\d+)")


@dataclass
class ItemReuniao:
    id_reuniao: str
    titulo: str
    data_listada: str
    data_iso: Optional[str]
    unidade: str
    sede: str
    url_view: str
    eh_cmi: bool
    hash_linha: str


def params_indice_cmi() -> dict:
    return {PARAM_TIPO: str(TIPO_ID_CMI)}


def url_indice_cmi(page: Optional[int] = None) -> str:
    q = params_indice_cmi()
    if page and page > 1:
        q["page"] = str(page)
    return URL_INDICE + "?" + urlencode(q)


def _texto(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True) if el is not None else "").strip()


def _hash_linha(texto: str) -> str:
    return hashlib.sha256(texto.strip().encode("utf-8")).hexdigest()


def data_iso(data_dd_mm_aaaa: str) -> Optional[str]:
    try:
        return datetime.strptime(data_dd_mm_aaaa.strip(), "%d/%m/%Y").date().isoformat()
    except (ValueError, AttributeError):
        return None


def eh_cmi(unidade: str, titulo: str = "") -> bool:
    u = (unidade or "").casefold()
    if "atividades miner" in u or re.search(r"\bcmi\b", u):
        return True
    t = (titulo or "").casefold()
    return bool(re.search(r"\bcmi\b", t)) and "miner" in u


def parse_indice(html: str, base_url: str = URL_INDICE) -> List[ItemReuniao]:
    """Extrai reuniões CMI do tbody. Outras unidades colegiadas são ignoradas."""
    soup = BeautifulSoup(html, "html.parser")
    itens: List[ItemReuniao] = []
    vistos = set()
    tbody = soup.find("tbody")
    if tbody is None:
        return itens
    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 6:
            continue
        link = tr.find("a", href=True)
        href = (link["href"] if link else "") or ""
        m_id = _RE_ID_VIEW.search(href) or _RE_ID_VIEW.search(str(tr))
        id_reuniao = (tr.get("data-key") or (m_id.group(1) if m_id else "")).strip()
        if not id_reuniao or not id_reuniao.isdigit():
            continue
        if id_reuniao in vistos:
            continue
        data_txt = _texto(tds[1])
        m_data = _RE_DATA.search(data_txt)
        data_listada = m_data.group(1) if m_data else data_txt
        titulo = _texto(tds[2])
        sede = _texto(tds[3])
        unidade = _texto(tds[4])
        if not eh_cmi(unidade, titulo):
            continue
        vistos.add(id_reuniao)
        url_view = urljoin(base_url, href) if href else urljoin(URL_BASE, f"reuniao-copam/view-externo?id={id_reuniao}")
        itens.append(ItemReuniao(
            id_reuniao=id_reuniao,
            titulo=titulo,
            data_listada=data_listada,
            data_iso=data_iso(data_listada) if m_data else None,
            unidade=unidade,
            sede=sede,
            url_view=url_view,
            eh_cmi=True,
            hash_linha=_hash_linha(f"{id_reuniao}|{data_listada}|{titulo}|{unidade}"),
        ))
    return itens


def filtrar_janela(itens: List[ItemReuniao], hoje: Optional[date] = None, dias_atras: int = 30,
                   incluir_futuro: bool = True) -> List[ItemReuniao]:
    """Mantém data >= hoje-dias_atras; futuro entra se incluir_futuro. Sem data ISO = fora."""
    hoje = hoje or date.today()
    corte = hoje - timedelta(days=dias_atras)
    saida = []
    for it in itens:
        if not it.data_iso:
            continue
        d = date.fromisoformat(it.data_iso)
        if d < corte:
            continue
        if d > hoje and not incluir_futuro:
            continue
        saida.append(it)
    return saida


def urls_outras_paginas(html: str, base_url: str = URL_INDICE) -> List[str]:
    soup = BeautifulSoup(html, "html.parser")
    urls = []
    vistos = set()
    for a in soup.select("ul.pagination a[href]"):
        href = a.get("href") or ""
        if not href or href.startswith("#"):
            continue
        url = urljoin(base_url, href)
        if url in vistos:
            continue
        vistos.add(url)
        qs = parse_qs(urlparse(url).query)
        if qs.get("page", ["1"]) == ["1"]:
            continue
        urls.append(_forcar_filtro_cmi(url))
    return urls


def _forcar_filtro_cmi(url: str) -> str:
    p = urlparse(url)
    qs = parse_qs(p.query)
    qs[PARAM_TIPO] = [str(TIPO_ID_CMI)]
    nova = urlencode({k: v[0] if isinstance(v, list) else v for k, v in qs.items()})
    return urlunparse((p.scheme, p.netloc, p.path, p.params, nova, p.fragment))


def pagina_esgotou_janela(itens_da_pagina: List[ItemReuniao], hoje: Optional[date] = None,
                          dias_atras: int = 30) -> bool:
    """Lista é data descendente: se o último item com data já é anterior ao corte, não busca a próxima página."""
    hoje = hoje or date.today()
    corte = hoje - timedelta(days=dias_atras)
    com_data = [date.fromisoformat(i.data_iso) for i in itens_da_pagina if i.data_iso]
    if not com_data:
        return False
    return com_data[-1] < corte
