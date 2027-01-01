"""Leitura do Diário do Executivo de Minas Gerais (PDF): texto na ordem das colunas e uma entrada por norma.

Não acessa rede nem banco e não decide o que interessa: tipos de ato e termos vêm da regra da carteira.
A página tem duas colunas ("Leis e Decretos") ou quatro (secretarias), às vezes as duas coisas. Cada metade é lida em
separado; dentro dela, o trecho com calha vazia no meio é lido coluna a coluna. Quadro que atravessa a página pode sair
com as células misturadas: ele não abre norma nova, só entra no texto da norma em que está.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional

MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
TITULO = 10.5             # corpo do texto: 8 pt nas leis e decretos, 6 pt nas secretarias; daqui para cima é título de seção
CALHA = 6                 # espaço vazio no meio da meia página que separa duas colunas
MIN_LINHAS_CALHA = 3
DO_GOVERNO = ("LEI", "DECRETO")
MAX_DISPOSITIVO, MAX_DISPOSITIVOS = 500, 20

_RE_ESPACO_ANTES = re.compile(r"\s+([.,;:])(?=\s|\d|$)")              # o PDF traz "nº 49 .333" e "2026 ."
_RE_RODAPE = re.compile(r"^(Documento assinado eletronicamente|A autenticidade deste documento)", re.I)
_RE_MATERIA = re.compile(r"^\d{2} \d{6,8} ?- ?\d$")                    # número da matéria: fecha cada publicação das secretarias
_RE_DATA = re.compile(rf"(\d{{1,2}})[º°]? DE ({'|'.join(MESES)}) DE (\d{{4}})", re.I)
_RE_PREAMBULO = re.compile(r"^(?:[OA]S? [^,]{3,80}, no uso|Nos termos d|(?:N[º°] )?PROCESSO)|^(O|A|OS|AS)\s+(GOVERNADOR|VICE-GOVERNADOR|PRESIDENTE|SECRET|DIRETOR|CONSELHO|POVO|CHEFE|SUBSECRET|PLEN|COMIT|MESA)|"
                          r"^(DECRETA|RESOLVE|DELIBERA|CAP[IÍ]TULO|Art\s*\.)", re.I)
_RE_DISPOSITIVO = re.compile(r"^(Art\s*\. ?\d|§ ?\d|Parágrafo único|[IVXLC]+ ?[–-] |[a-z]\) |ANEXO|CAP[IÍ]TULO|Se[çc][ãa]o )")
_RE_FIM_DE_PALAVRA = re.compile(r"(\w)-$")


class PdfIlegivel(ValueError):
    """O arquivo veio, mas não é um Diário que dê para ler."""


@dataclass
class Linha:
    texto: str
    pagina: int
    coluna: int
    tamanho: float


@dataclass
class Edicao:
    linhas: List[Linha]
    paginas: int
    data: Optional[str] = None        # AAAA-MM-DD impressa na capa
    numero: Optional[str] = None
    paginas_na_capa: Optional[int] = None


@dataclass
class Norma:
    tipo: str
    numero: str
    ano: Optional[str]
    data_ato: Optional[str]
    titulo: str
    ementa: str
    orgao: str
    linhas: List[Linha] = field(default_factory=list)

    @property
    def texto(self) -> str:
        return corrido(self.linhas)

    @property
    def chave(self) -> str:
        """Identidade da norma: tipo, órgão (fora leis e decretos, que têm numeração única), número e ano."""
        orgao = "" if self.orgao == "Governo do Estado" else self.orgao
        return " ".join(p for p in (self.tipo, orgao, self.numero.lstrip("0") or "0", self.ano) if p)


# -- página -> linhas ----------------------------------------------------------------------------------------
def limpar(texto: str) -> str:
    return _RE_ESPACO_ANTES.sub(r"\1", re.sub(r"\s+", " ", texto)).strip()


def _em_linhas(palavras: List[dict]) -> List[List[dict]]:
    saida: List[List[dict]] = []
    for p in sorted(palavras, key=lambda p: (round(p["bottom"]), p["x0"])):
        if saida and abs(saida[-1][0]["bottom"] - p["bottom"]) <= 2:
            saida[-1].append(p)
        else:
            saida.append([p])
    return [sorted(linha, key=lambda p: p["x0"]) for linha in saida]


def _partir(linha: List[dict], corte: float) -> Optional[tuple]:
    """(esquerda, direita) se a linha respeita a calha; None se o texto passa por cima dela."""
    esq, dir_ = [p for p in linha if p["x1"] <= corte + 1], [p for p in linha if p["x0"] >= corte - 1]
    if len(esq) + len(dir_) != len(linha) or (esq and dir_ and dir_[0]["x0"] - esq[-1]["x1"] < CALHA):
        return None
    return esq, dir_


def _meia_pagina(palavras: List[dict], corte: float) -> List[tuple]:
    """[(coluna 0 ou 1, palavras)] na ordem de leitura."""
    saida, faixa = [], []

    def fechar():
        if sum(bool(e and d) for _, e, d in faixa) >= MIN_LINHAS_CALHA:
            saida.extend((0, e) for _, e, _d in faixa if e)
            saida.extend((1, d) for _, _e, d in faixa if d)
        else:                                      # linha curta ou recuada numa coluna só: a ordem é a da página
            saida.extend((0, linha) for linha, _, _ in faixa)
        faixa.clear()
    for linha in _em_linhas(palavras):
        partes = _partir(linha, corte)
        if partes is None:
            fechar()
            saida.append((0, linha))
        else:
            faixa.append((linha, *partes))
    fechar()
    return saida


def linhas_da_pagina(palavras: List[dict], largura: float, pagina: int) -> List[Linha]:
    margem = min((p["x0"] for p in palavras), default=0)
    util, saida = (largura - 2 * margem) / 4, []
    for metade in (0, 1):
        dela = [p for p in palavras if (p["x0"] + p["x1"] >= largura) == bool(metade)]
        for sub, linha in _meia_pagina(dela, margem + util * (1 + 2 * metade)):
            texto = limpar(" ".join(p["text"] for p in linha))
            if texto and not _RE_RODAPE.match(texto):
                saida.append(Linha(texto, pagina, 2 * metade + sub + 1, max(p["size"] for p in linha)))
    return saida


def _capa(texto: str) -> dict:
    texto = limpar(texto)
    d, n, p = _RE_DATA.search(texto), re.search(r"ANO \d+ – N[º°] ?(\d+)", texto), re.search(r"(\d+) P[ÁA]GINAS?", texto)
    return {"data": _iso(d) if d else None, "numero": n and n.group(1), "paginas_na_capa": int(p.group(1)) if p else None}


def _iso(m) -> Optional[str]:
    try:
        return date(int(m.group(3)), MESES.index(m.group(2).lower()) + 1, int(m.group(1))).isoformat()
    except ValueError:
        return None


def ler_bytes(corpo: bytes) -> Edicao:
    import pdfplumber  # só aqui: quem testa regra não precisa da biblioteca

    linhas, capa = [], {}
    try:
        pdf = pdfplumber.open(io.BytesIO(corpo))
    except Exception as e:  # noqa: BLE001 - qualquer defeito do arquivo é a mesma coisa para quem chama
        raise PdfIlegivel(f"o PDF não abre: {type(e).__name__}: {e}"[:200]) from None
    with pdf:
        total = len(pdf.pages)
        for n, pg in enumerate(pdf.pages, 1):
            palavras = pg.extract_words(extra_attrs=["size"])
            topo = 50                                # cabeçalho corrido: "2 – quinta-feira, 24 de dezembro... Diário do Executivo"
            if n == 1:
                grandes = [p["bottom"] for p in palavras if p["size"] >= 25]
                topo = max(grandes, default=0)
                capa = _capa(" ".join(p["text"] for p in palavras if p["bottom"] <= topo and p["size"] < 25))
            linhas += linhas_da_pagina([p for p in palavras if p["bottom"] > topo], pg.width, n)
            pg.close()
    if not linhas:
        raise PdfIlegivel("PDF sem texto (documento vazio ou só imagem)")
    return Edicao(linhas, total, **capa)


# -- linhas -> normas ----------------------------------------------------------------------------------------
def corrido(linhas: List[Linha]) -> str:
    """Texto seguido, com a palavra hifenizada no fim da linha emendada."""
    partes: List[str] = []
    for l in linhas:
        if partes and _RE_FIM_DE_PALAVRA.search(partes[-1][-3:]) and l.texto[:1].islower():
            partes[-1] = partes[-1][:-1] + l.texto
        else:
            partes.append(l.texto)
    return " ".join(partes)


def _abertura(tipos: List[str]):
    nomes = "|".join(re.escape(t.upper()) for t in sorted(tipos, key=len, reverse=True))
    return re.compile(rf"^({nomes})(?P<meio>[ /-][^º°]{{0,70}}?)?\s*[-–]?\s*N ?[º°.O]{{1,2}} ?(?P<numero>\d[\d.]*)(?P<resto>.*)$")


def _cabecalho(linhas: List[Linha], i: int, padrao) -> Optional[tuple]:
    """(tipo, meio, número, ano, data do ato, linhas usadas). O título pode ocupar até três linhas."""
    m = padrao.match(linhas[i].texto)
    if not m or (m.group("meio") or "").upper() != (m.group("meio") or ""):
        return None
    texto, usadas = m.group("resto"), 1
    while usadas <= 3:
        d = _RE_DATA.search(texto)
        # citação que caiu no começo da linha ("DECRETO Nº 48.173, de 8/4/2021, ao servidor") não é título
        if d and d.start() <= 60 and texto[:d.end()].upper() == texto[:d.end()]:
            return m.group(1), m.group("meio"), m.group("numero"), d.group(3), _iso(d), usadas
        barra = re.match(r"(?:/[A-Z0-9/-]*?)?/(\d{4})\b", texto)
        if barra and usadas == 1:
            seguinte = linhas[i + 1].texto if i + 1 < len(linhas) else ""
            d = _RE_DATA.match(seguinte)                        # "RESOLUÇÃO SEINFRA N° 78/2026, DE" / "21 DE DEZEMBRO DE 2026"
            if d and texto.rstrip().upper().endswith(" DE"):
                return m.group(1), m.group("meio"), m.group("numero"), barra.group(1), _iso(d), 2
            return m.group(1), m.group("meio"), m.group("numero"), barra.group(1), None, 1
        if usadas == 3 or i + usadas >= len(linhas) or re.search(r"[a-z]{3}", texto):
            return None
        texto, usadas = f"{texto} {linhas[i + usadas].texto}", usadas + 1
    return None


def normas(edicao: Edicao, tipos: List[str]) -> List[Norma]:
    """Uma entrada por norma. A norma vai do título dela até a próxima, ou até o título de seção ou o número da matéria."""
    padrao, saida, atual, orgao, i = _abertura(tipos), [], None, "", 0
    nomes = {t.upper(): t for t in tipos}
    titulo_anterior = False
    linhas = edicao.linhas
    while i < len(linhas):
        l = linhas[i]
        if l.tamanho >= TITULO:
            if not re.match(r"^(SUM[ÁA]RIO|Expediente|Leis e Decretos|Atos do Governador)$", l.texto, re.I):
                orgao = f"{orgao} {l.texto}" if titulo_anterior else l.texto
                titulo_anterior = True
            atual, i = None, i + 1
            continue
        titulo_anterior = False
        c = _cabecalho(linhas, i, padrao)
        if c:
            tipo, meio, numero, ano, data_ato, usadas = c
            atual = Norma(nomes[tipo], re.sub(r"\D", "", numero), ano, data_ato,
                          corrido(linhas[i:i + usadas]).rstrip(". "), "", "Governo do Estado" if tipo.startswith(DO_GOVERNO) else limpar((meio or "").strip(" /-")) or orgao, linhas[i:i + usadas])
            saida.append(atual)
            i += usadas
            ementa = []
            while i < len(linhas) and len(ementa) < 15 and linhas[i].tamanho < TITULO and not _RE_PREAMBULO.match(linhas[i].texto) \
                    and not _RE_MATERIA.match(linhas[i].texto) and not _cabecalho(linhas, i, padrao):
                ementa.append(linhas[i])
                i += 1
            atual.ementa = corrido(ementa)
            atual.linhas += ementa
            continue
        if atual is not None:
            if _RE_MATERIA.match(l.texto):
                atual = None
            else:
                atual.linhas.append(l)
        i += 1
    return saida


# -- causas, contexto e consequências -------------------------------------------------------------------------
def dispositivos(norma: Norma) -> List[tuple]:
    """[(página, texto)]: ementa primeiro, depois cada artigo, parágrafo, inciso ou alínea."""
    blocos: List[List[Linha]] = []
    for l in norma.linhas:
        if not blocos or _RE_DISPOSITIVO.match(l.texto):
            blocos.append([])
        blocos[-1].append(l)
    return [(b[0].pagina, corrido(b)) for b in blocos]


def destacar(norma: Norma, grupos: Dict[str, List[str]], normalizar) -> Dict[str, dict]:
    """{grupo: {"texto": dispositivos literais com a página, "termos": n}} para cada lista de termos da regra.

    Quando há mais dispositivos do que cabe, ficam os que têm mais termos diferentes, na ordem do Diário."""
    itens = [(pagina, texto, normalizar(texto)) for pagina, texto in dispositivos(norma)]
    termos = {g: [normalizar(t) for t in lista] for g, lista in grupos.items()}
    peso = [len({t for lista in termos.values() for t in lista if t in n}) for _, _, n in itens]
    saida = {}
    for g, lista in termos.items():
        com = [i for i, (_, _, n) in enumerate(itens) if any(t in n for t in lista)]
        ficam = sorted(sorted(com, key=lambda i: (-peso[i], i))[:MAX_DISPOSITIVOS])
        saida[g] = {"texto": "\n".join(f"[p. {itens[i][0]}] {itens[i][1][:MAX_DISPOSITIVO]}" for i in ficam),
                    "termos": len({t for t in lista if any(t in itens[i][2] for i in com)})}
    return saida
