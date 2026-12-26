"""
Módulo 7 — extração da página da reunião CMI (view-externo) e dos itens da pauta.

VALIDADO contra o HTML real de view-externo?id=2096 (GET 22/12/2026) e contra
o texto da pauta SEI 155207935 (143ª RO, 18/12/2026): item 11.2 Vale/Timbopeba,
barragem Doutor, PA/SLA 1317/2023, Ouro Preto.

Decisão vazia nunca é inventada: só `presente=True` quando há arquivo/link.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import discovery

_RE_DATA = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
# Itens da pauta são 11.1, 11.2, 12.1 — não 11.428 (lei) nem o cabeçalho "11. Processos".
_RE_ITEM = re.compile(
    r"(?<!\d)(\d{1,2}\.\d{1,2})(?!\d)\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])"
)
_RE_PROCESSO = re.compile(
    r"\bPA(?:\s*/\s*SLA)?\s*/?\s*N[ºo°]?\s*(\d{1,6}/\d{4}(?:/\d{1,4}/\d{4})?)",
    re.IGNORECASE,
)
_RE_MUNICIPIO = re.compile(
    r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ][A-Za-záéíóúâêôãõçÁÉÍÓÚÂÊÔÃÕÇ' ]+?)/MG\b"
)
# Retificação publicada: "Onde se lê:" (texto antigo) / "Leia-se:" (texto que vale), em início de linha.
_RE_TRECHO = re.compile(r"^[ \t]*(?:(onde\s+se\s+l[êe])|(leia-se))\b", re.IGNORECASE | re.MULTILINE)
_OMISSAO = "(...)"
# Título da seção seguinte ("12. Processo Administrativo…", "16. Assuntos gerais"): onde o item acaba.
_RE_SECAO = re.compile(r"(?:^[ \t]*|(?<=[.:;)])\s+)\d{1,2}\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ])", re.MULTILINE)
# Rodapé e cabeçalho que o SEI imprime em cada página; podem cair no meio de um item.
_RE_LINHA_SEI = re.compile(
    r"^[ \t]*(?:https?://www\.sei\.mg\.gov\.br/\S*.*|\d{2}/\d{2}/\d{4},? \d{2}:\d{2}\s+SEI/GOVMG.*)$\n?",
    re.MULTILINE,
)
# Começo da descrição da atividade; o que vem entre a empresa e ela é o nome do projeto.
_RE_ATIVIDADE = re.compile(
    r"(?:atividades?\b|lavra\b|unidade de tratamento|extra[çc][ãa]o\b|pilhas?\b|postos?\b|disposi[çc][ãa]o\b|"
    r"correias?\b|estradas?\b|barragem de conten|reaproveitamento\b|aparelhamento\b|formula[çc][ãa]o\b)",
    re.IGNORECASE,
)
_RE_RAZAO_SOCIAL = re.compile(r"\b(?:ltda|s\.?\s?/?a|eireli|epp|me)\b\.?\s*$", re.IGNORECASE)
_RE_SEM_DECISAO = re.compile(r"n[aã]o possui decis", re.IGNORECASE)


@dataclass
class Anexo:
    url: str
    nome: str = ""


@dataclass
class DocumentoPauta:
    nome: str
    municipio: str
    url: str


@dataclass
class Decisao:
    presente: bool
    links: List[Anexo] = field(default_factory=list)


@dataclass
class ItemPauta:
    numero: str
    texto: str
    processo: Optional[str] = None
    municipio: Optional[str] = None
    trecho: Optional[str] = None  # "onde_se_le" | "leia_se" | None (pauta comum)
    empresa: Optional[str] = None
    projeto: Optional[str] = None  # None quando a pauta não traz nome de projeto reconhecível


@dataclass
class DetalheReuniao:
    id_reuniao: str
    titulo: str
    data_listada: str
    data_iso: Optional[str]
    pautas: List[Anexo]
    documentos: List[DocumentoPauta]
    decisao: Decisao


def _texto(el) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True) if el is not None else "").strip()


def url_absoluta(href: str, base: str = discovery.URL_BASE) -> str:
    if not href:
        return ""
    return urljoin(base, href)


def _fieldset_por_legend(soup: BeautifulSoup, alvo: str):
    alvo_cf = alvo.casefold()
    fieldsets = soup.find_all("fieldset")
    for fs in fieldsets:
        legend = fs.find("legend")
        if legend and _texto(legend).casefold() == alvo_cf:
            return fs
    for fs in fieldsets:
        legend = fs.find("legend")
        if legend and alvo_cf in _texto(legend).casefold():
            return fs
    return None


def _anexos_de(fieldset) -> List[Anexo]:
    if fieldset is None:
        return []
    saida = []
    vistos = set()
    for a in fieldset.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        url = url_absoluta(href)
        if url in vistos:
            continue
        vistos.add(url)
        saida.append(Anexo(url=url, nome=_texto(a)))
    return saida


def _parse_decisao(soup: BeautifulSoup) -> Decisao:
    fs = _fieldset_por_legend(soup, "Decisão")
    if fs is None:
        return Decisao(presente=False, links=[])
    links = _anexos_de(fs)
    if links:
        return Decisao(presente=True, links=links)
    bloco = _texto(fs)
    if _RE_SEM_DECISAO.search(bloco) or "text-muted" in str(fs):
        return Decisao(presente=False, links=[])
    return Decisao(presente=False, links=[])


def _parse_documentos(soup: BeautifulSoup) -> List[DocumentoPauta]:
    fs = _fieldset_por_legend(soup, "Documento(s) inerente(s) à pauta")
    if fs is None:
        return []
    docs: List[DocumentoPauta] = []
    tbody = fs.find("tbody")
    if tbody is None:
        return docs
    for tr in tbody.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        nome = _texto(tds[0])
        municipio = _texto(tds[1]) if len(tds) > 1 else ""
        link = tr.find("a", href=True)
        href = (link.get("href") if link else "") or ""
        if not nome:
            continue
        docs.append(DocumentoPauta(nome=nome, municipio=municipio, url=url_absoluta(href)))
    return docs


def parse_view(html: str, id_reuniao: str = "") -> DetalheReuniao:
    soup = BeautifulSoup(html or "", "html.parser")
    h1 = soup.find(class_="title-detalhes-reuniao") or soup.find("h1")
    h4 = soup.find(class_="data-detalhes-reuniao") or soup.find("h4")
    titulo = _texto(h1)
    data_txt = _texto(h4)
    m_data = _RE_DATA.search(data_txt)
    data_listada = m_data.group(1) if m_data else data_txt
    data_iso = discovery.data_iso(data_listada) if m_data else None
    pautas = _anexos_de(_fieldset_por_legend(soup, "Pauta"))
    return DetalheReuniao(
        id_reuniao=str(id_reuniao or ""),
        titulo=titulo,
        data_listada=data_listada,
        data_iso=data_iso,
        pautas=pautas,
        documentos=_parse_documentos(soup),
        decisao=_parse_decisao(soup),
    )


def _processo_do_item(texto: str) -> Optional[str]:
    matches = list(_RE_PROCESSO.finditer(texto or ""))
    if not matches:
        return None
    sla = [m.group(1) for m in matches if "SLA" in (m.group(0).upper())]
    if sla:
        return sla[0]
    return matches[0].group(1)


def _municipio_do_item(texto: str) -> Optional[str]:
    matches = list(_RE_MUNICIPIO.finditer(texto or ""))
    if not matches:
        return None
    return re.sub(r"\s+", " ", matches[-1].group(1)).strip()


def _empresa_e_projeto(texto: str):
    """"11.2 Vale S.A. - Mina de Timbopeba (…) - Atividades…" -> ("Vale S.A.", "Mina de Timbopeba (…)").
    O projeto só é devolvido quando a descrição da atividade aparece depois dele; na dúvida, None."""
    partes = re.sub(r"^\d{1,2}\.\d{1,2}\s+", "", texto or "").split(" - ")
    if len(partes) < 2:
        return None, None
    # A barra separa empresa de projeto ("AMG Brasil S.A./Ampliação…") ou de outra empresa ("X Ltda./Y Ltda.").
    empresas, projeto = [], []
    for i, nome in enumerate(re.split(r"(?<!\bS)/|/(?!A\b)", partes[0])):
        (empresas if i == 0 or _RE_RAZAO_SOCIAL.search(nome) else projeto).append(nome.strip())
    achou_atividade = False
    for parte in partes[1:]:
        if _RE_ATIVIDADE.match(parte):
            achou_atividade = True
            break
        if _RE_MUNICIPIO.search(parte) or _RE_PROCESSO.search(parte):
            break
        projeto.append(parte.strip())
    return "/".join(empresas) or None, (" - ".join(projeto) or None) if achou_atividade else None


def extrair_itens_pauta(texto: str) -> List[ItemPauta]:
    """Segmenta itens numerados (11.1, 11.2…). Não inventa processo nem município."""
    if not texto:
        return []
    texto = _RE_LINHA_SEI.sub("", texto)
    secoes = [m.start() for m in _RE_SECAO.finditer(texto)]
    achados = list(_RE_ITEM.finditer(texto))
    marcas = [(m.start(), "onde_se_le" if m.group(1) else "leia_se") for m in _RE_TRECHO.finditer(texto)]
    itens: List[ItemPauta] = []
    for i, m in enumerate(achados):
        inicio = m.start()
        fim = achados[i + 1].start() if i + 1 < len(achados) else len(texto)
        fim = min([fim] + [pos for pos in secoes if pos > inicio])
        trecho = next((t for pos, t in reversed(marcas) if pos < inicio), None)
        if trecho:
            # Na retificação, o item acaba na próxima marca ou na omissão "(...)".
            fim = min([fim] + [pos for pos, _ in marcas if pos > inicio])
            omissao = texto.find(_OMISSAO, inicio, fim)
            fim = omissao if omissao != -1 else fim
        bloco = re.sub(r"\s+", " ", texto[inicio:fim]).strip()
        numero = m.group(1)
        empresa, projeto = _empresa_e_projeto(bloco)
        itens.append(
            ItemPauta(
                numero=numero,
                texto=bloco,
                processo=_processo_do_item(bloco),
                municipio=_municipio_do_item(bloco),
                trecho=trecho,
                empresa=empresa,
                projeto=projeto,
            )
        )
    return itens


def texto_pdf(conteudo: bytes) -> str:
    """Texto nativo do PDF da pauta. Vazio se não for PDF ou se não houver camada de texto.
    Falha de leitura (inclusive pdfplumber ausente) levanta exceção: quem chama registra o motivo."""
    if not conteudo or not conteudo.startswith(b"%PDF"):
        return ""
    import pdfplumber

    textos = []
    with pdfplumber.open(io.BytesIO(conteudo)) as pdf:
        for page in pdf.pages:
            textos.append(page.extract_text() or "")
    return "\n".join(textos).strip()
