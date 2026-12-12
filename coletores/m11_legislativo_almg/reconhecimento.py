"""Reconhecimento, por regras, das proposições citadas no Diário e do tipo de ato de cada citação.

Sem IA e sem rede. Os termos de cada tipo de ato vêm da carta `cartas/base/legislativo-almg.json`.
Regras técnicas da fonte (expressões regulares do número, divisão em frases) ficam aqui, fora da carta.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

from diario import Diario

# "Projeto de Lei nº 6.309/2026", "Projetos de Lei nºs 6.309, 6.027 e 5.616/2026",
# "PROJETO DE LEI Nº 6.309/2026", "Projeto de Lei Complementar nº 96/2026".
_NUM = r"\d{1,3}(?:\.\d{3})*(?:/\d{4})?"
_RE_PROPOSICAO = re.compile(
    r"\b(Projetos?\s+de\s+Lei(?:\s+Complementar)?)\s+n\s*[ºo°]\s*s?\.?\s*"
    r"(" + _NUM + r"(?:\s*(?:,|\be\b)\s*" + _NUM + r")*)",
    re.IGNORECASE)
_RE_TOKEN = re.compile(r"(\d{1,3}(?:\.\d{3})*)(?:/(\d{4}))?")
_RE_MENSAGEM_PL = re.compile(
    r"Mensagem\s+n\s*[ºo°]\s*(\d{1,4}/\d{4})\s*\(\s*encaminhando\s+o\s+(Projeto\s+de\s+Lei(?:\s+Complementar)?)"
    r"\s+n\s*[ºo°]\s*(\d{1,3}(?:\.\d{3})*/\d{4})\s*\)",
    re.IGNORECASE)
_RE_INICIO_BLOCO = re.compile(r"\bATA\s+DA\b|\bMENSAGEM\s+N\s*[ºO°]|\bSala\s+das\s+Comiss", re.IGNORECASE)
# Frase termina em ";" ou em "." seguido de espaço e maiúscula/travessão. "nº 6.309" não quebra (dígito).
_RE_FIM_FRASE = re.compile(r";\s+|\.\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ–\-])")


def sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


@dataclass(frozen=True)
class Proposicao:
    tipo: str   # PL | PLC
    numero: int
    ano: int

    @property
    def id(self) -> str:
        return f"{self.tipo}-{self.numero}-{self.ano}"

    @property
    def rotulo(self) -> str:
        n = f"{self.numero:,}".replace(",", ".")
        return f"{self.tipo} {n}/{self.ano}"


@dataclass
class Frase:
    inicio: int
    fim: int
    texto: str
    bloco: int


@dataclass
class Ato:
    proposicao: Proposicao
    tipo: str
    pagina: int
    trecho: str
    vinculo: str = "citacao_direta"   # ou "contexto_da_reuniao"


def _tipo_de(rotulo: str) -> str:
    return "PLC" if "complementar" in rotulo.lower() else "PL"


def proposicoes_em(texto: str) -> List[Proposicao]:
    """Todas as proposições citadas no trecho. Número sem ano herda o próximo ano da mesma lista."""
    achadas: List[Proposicao] = []
    for m in _RE_PROPOSICAO.finditer(texto):
        tipo = _tipo_de(m.group(1))
        pendentes: List[int] = []
        for t in _RE_TOKEN.finditer(m.group(2)):
            numero = int(t.group(1).replace(".", ""))
            if t.group(2):
                ano = int(t.group(2))
                for n in pendentes + [numero]:
                    p = Proposicao(tipo, n, ano)
                    if p not in achadas:
                        achadas.append(p)
                pendentes = []
            else:
                pendentes.append(numero)
        # números sem ano no fim da lista ficam de fora: ano desconhecido não vira dossiê.
    return achadas


def vinculos_mensagem(texto: str) -> List[Tuple[str, Proposicao, int]]:
    """(mensagem, proposição, posição) para 'Mensagem nº 305/2026 (encaminhando o Projeto de Lei nº 6.309/2026)'."""
    out = []
    for m in _RE_MENSAGEM_PL.finditer(texto):
        num, ano = m.group(3).split("/")
        out.append((m.group(1), Proposicao(_tipo_de(m.group(2)), int(num.replace(".", "")), int(ano)), m.start()))
    return out


def frases(texto: str) -> List[Frase]:
    """Divide em frases e numera os blocos (cada ata, mensagem ou fecho de comissão abre um bloco novo)."""
    # Troca 1:1 de quebra de linha por espaço: as posições continuam batendo com `texto` (e com a página).
    plano = texto.replace("\n", " ")
    saida, pos, bloco = [], 0, 0
    inicios_bloco = [m.start() for m in _RE_INICIO_BLOCO.finditer(plano)]
    for m in list(_RE_FIM_FRASE.finditer(plano)) + [None]:
        fim = m.start() + 1 if m else len(plano)
        trecho = plano[pos:fim]
        if trecho.strip():
            while inicios_bloco and inicios_bloco[0] <= pos + (len(trecho) - len(trecho.lstrip())):
                inicios_bloco.pop(0)
                bloco += 1
            saida.append(Frase(pos, fim, re.sub(r"\s+", " ", trecho).strip(), bloco))
        pos = m.end() if m else len(plano)
    return saida


def _tem(texto_norm: str, termos: Iterable[str]) -> bool:
    return any(t in texto_norm for t in termos)


def classificar(frase_norm: str, atos: Dict[str, List[str]]) -> str:
    """Tipo de ato de uma frase. A ordem importa: retirada vale mais que convocação, que vale mais que parecer."""
    if _tem(frase_norm, atos["atos_retirada_tramitacao"]):
        return "retirada_tramitacao"
    if _tem(frase_norm, atos["atos_retirada_pauta"]):
        return "retirada_pauta"
    if _tem(frase_norm, atos["atos_convocacao"]):
        return "convocacao"
    if _tem(frase_norm, atos["atos_ordem_pauta"]):
        return "requerimento_ordem_pauta"
    if _tem(frase_norm, atos["atos_parecer"]):
        return "parecer"
    if _tem(frase_norm, atos["atos_leitura"]):
        return "leitura_correspondencia"
    return "mencao"


def _retirada_coletiva(frase_norm: str, atos: Dict[str, List[str]]) -> bool:
    return _tem(frase_norm, atos["termos_retirada_coletiva"]) and any(
        re.search(rf"\b{re.escape(v)}\b", frase_norm) for v in atos["termos_verbo_retirada"])


def _titulo_proposicao(frase: str) -> bool:
    # "PROJETO DE LEI Nº 6.309/2026" em caixa alta = publicação do texto do projeto.
    return bool(re.search(r"PROJETO\s+DE\s+LEI(\s+COMPLEMENTAR)?\s+N\s*[ºO°]", frase))


MAX_TRECHO = 480


def recortar(frase: str, p: Proposicao, max_len: int = MAX_TRECHO) -> str:
    """Frase inteira quando curta; senão, a janela em volta da citação (sumários não têm ponto final)."""
    if len(frase) <= max_len:
        return frase
    n = f"{p.numero:,}".replace(",", ".")
    i = frase.find(n)
    if i < 0:
        i = frase.find(str(p.numero))
    i = max(i, 0)
    ini = max(0, i - max_len // 2)
    fim = min(len(frase), ini + max_len)
    return ("…" if ini > 0 else "") + frase[ini:fim].strip() + ("…" if fim < len(frase) else "")


def reconhecer(diario: Diario, atos: Dict[str, List[str]],
               filtro: Optional[set] = None) -> Tuple[List[Ato], List[Tuple[str, Proposicao, int]]]:
    """Atos do Diário. `filtro` = ids de proposição (ex.: {'PL-6309-2026'}); None = todas."""
    resultado: List[Ato] = []
    contexto: Dict[int, List[Proposicao]] = {}  # bloco -> proposições já citadas nele
    for fr in frases(diario.texto):
        norm = sem_acento(fr.texto)
        props = proposicoes_em(fr.texto)
        pagina = diario.pagina_de(fr.inicio)
        if props:
            if _titulo_proposicao(fr.texto):
                tipo = "publicacao_texto"
            elif re.search(r"\bsumario\b", norm):
                tipo = "sumario"
            else:
                tipo = classificar(norm, atos)
            for p in props:
                if filtro is None or p.id in filtro:
                    resultado.append(Ato(p, tipo, pagina, recortar(fr.texto, p)))
            lista = contexto.setdefault(fr.bloco, [])
            lista.extend(p for p in props if p not in lista)
        elif _retirada_coletiva(norm, atos):
            # "a presidência retira [...] todos os projetos constantes na pauta": vale para as proposições
            # citadas antes, na mesma ata.
            for p in contexto.get(fr.bloco, []):
                if filtro is None or p.id in filtro:
                    resultado.append(Ato(p, "retirada_pauta", pagina, fr.texto, vinculo="contexto_da_reuniao"))
    vinc = [(msg, p, diario.pagina_de(pos)) for msg, p, pos in vinculos_mensagem(diario.texto.replace("\n", " "))]
    if filtro is not None:
        vinc = [v for v in vinc if v[1].id in filtro]
    return resultado, vinc
