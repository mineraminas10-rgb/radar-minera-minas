"""
Módulo 7 — do que foi lido na pauta para o que seria gravado. Não acessa rede nem banco.

Regras aprovadas pela Raphaela (26/12/2026):
  1. antes de criar, o processo é procurado entre os eventos M7 já gravados, ignorando zeros à esquerda;
  2. se o evento já existir, só entram a passagem em pauta, os documentos e as evidências: nenhum campo
     do evento é alterado (diferença encontrada vira pendência para conferência humana);
  3. evento novo usa `copam-cmi-proc-` + número do processo, para não se confundir com o número da reunião.

Não vira evento: item sem versão válida definida, item sem número de processo e processo que já tem mais
de um evento. Todos saem em `pendencias`, com o motivo. Decisão publicada só é guardada como link.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

import discovery  # noqa: F401  (coloca coletores/comum no caminho)
import cartas_config

PREFIXO_ID = "copam-cmi-proc-"
PREFIXO_ID = cartas_config.valor("pautas-copam", "modulos.M7.evento.prefixo_id", PREFIXO_ID)
TIPO_EVENTO = "pauta_copam_cmi"
TIPO_EVENTO = cartas_config.valor("pautas-copam", "modulos.M7.evento.tipo_evento", TIPO_EVENTO)
STATUS_INICIAL = "em_apuracao"
STATUS_INICIAL = cartas_config.valor("pautas-copam", "modulos.M7.encaminhamento.status_inicial", STATUS_INICIAL)
REVISAO_INICIAL = "Pendente"
REVISAO_INICIAL = cartas_config.valor("pautas-copam", "modulos.M7.encaminhamento.revisao_inicial", REVISAO_INICIAL)
# Sem dígito, ponto ou hífen colado: "2100.01.0006383/2025-28" (SEI) não é o processo 6383/2025.
_RE_PROCESSO = re.compile(r"(?<![\d./])\d{1,6}/\d{4}(?:/\d{1,4}/\d{4})?(?![\d/-])")
_RE_ITEM_DOCUMENTO = re.compile(r"^\s*item\s+0*(\d{1,2}\.\d{1,2})\b", re.IGNORECASE)
_CAMPO_EVIDENCIA = {None: "item_pauta", "leia_se": "item_pauta_leia_se", "onde_se_le": "item_pauta_onde_se_le"}


def normalizar_processo(processo: Optional[str]) -> str:
    """"00022/1995/066/2014" e "22/1995/66/2014" são o mesmo processo."""
    return "/".join(p.strip().lstrip("0") or "0" for p in (processo or "").split("/")) if processo else ""


def processos_do_texto(texto: Optional[str]) -> set:
    return {normalizar_processo(m.group(0)) for m in _RE_PROCESSO.finditer(texto or "")}


def id_evento(processo: str) -> str:
    return PREFIXO_ID + normalizar_processo(processo).replace("/", "-")


def indexar_existentes(eventos: List[dict]) -> Dict[str, List[dict]]:
    indice: Dict[str, List[dict]] = {}
    for e in eventos:
        for p in processos_do_texto(e.get("processo")):
            indice.setdefault(p, []).append(e)
    return indice


def _escolher_existente(processo: str, candidatos: List[dict]):
    """Devolve (evento, ambiguo). O evento criado por este coletor tem preferência; senão, só vale se for único."""
    proprios = [e for e in candidatos if e.get("id_evento") == id_evento(processo)]
    if proprios:
        return proprios[0], False
    if len(candidatos) > 1:
        return None, True
    return (candidatos[0] if candidatos else None), False


def _aparicao(reuniao: dict, numero: str, versoes: List[dict], valida: dict) -> dict:
    documentos = [d for d in reuniao.get("documentos") or []
                  if d.get("url") and (m := _RE_ITEM_DOCUMENTO.match(d.get("nome") or "")) and m.group(1) == numero]
    return {
        "id_reuniao": reuniao["id_reuniao"], "titulo_reuniao": reuniao["titulo"], "data": reuniao["data_iso"],
        "url_view": reuniao["url_view"], "numero": numero, "item": valida,
        "evidencias": [{"campo": _CAMPO_EVIDENCIA[v["trecho"]], "trecho_literal": v["texto"],
                        "url_pauta": v["pauta_url"]} for v in versoes],
        "documentos": [{"url": d["url"], "nome": d["nome"]} for d in documentos],
        "decisoes": [{"url": l["url"], "nome": l["nome"]} for l in (reuniao.get("decisao") or {}).get("links") or []],
    }


def _campos_novos(aparicoes: List[dict]) -> dict:
    ultima = max(aparicoes, key=lambda a: (a["data"] or "", int(a["id_reuniao"])))
    item = ultima["item"]
    nome = " - ".join(x for x in (item.get("empresa"), item.get("projeto")) if x) or f"Processo {item['processo']}"
    return {
        "titulo_fato": f"{nome}: em pauta na {ultima['titulo_reuniao']}",
        "empresa": item.get("empresa"), "municipio": item.get("municipio"), "processo": item["processo"],
        "tipo_evento": TIPO_EVENTO, "data_evento": ultima["data"], "url_oficial": ultima["url_view"],
        "status_editorial": STATUS_INICIAL, "revisao_humana": REVISAO_INICIAL,
    }


def _municipios(texto: Optional[str]) -> set:
    return {m.strip().casefold() for m in re.split(r"\s*/\s*|\s+e\s+|,", texto or "") if m.strip()}


def planejar(reunioes: List[dict], existentes: List[dict]) -> dict:
    """{"eventos": [...], "pendencias": [...], "aparicoes": n}. Cada evento traz `acao` criar|reaproveitar."""
    pendencias: List[dict] = []
    por_processo: Dict[str, List[dict]] = {}
    n_aparicoes = 0
    for r in reunioes:
        for p in r.get("pautas") or []:
            if p.get("leitura") != "ok":
                pendencias.append({"motivo": "pauta_nao_lida", "id_reuniao": r["id_reuniao"],
                                   "detalhe": f"{p['nome']}: {p['leitura']} ({p.get('erro')})"})
        por_numero: Dict[str, List[dict]] = {}
        for i in r.get("itens_pauta") or []:
            por_numero.setdefault(i["numero"], []).append(i)
        for numero, versoes in por_numero.items():
            n_aparicoes += 1
            validas = [v for v in versoes if v["vigente"] is True]
            base = {"id_reuniao": r["id_reuniao"], "item": numero, "detalhe": versoes[-1]["texto"][:160]}
            if len(validas) != 1:
                pendencias.append({"motivo": "versao_indefinida", **base})
            elif not validas[0].get("processo"):
                pendencias.append({"motivo": "sem_numero_de_processo", **base})
            else:
                por_processo.setdefault(normalizar_processo(validas[0]["processo"]), []).append(
                    _aparicao(r, numero, versoes, validas[0]))

    indice = indexar_existentes(existentes)
    eventos = []
    for processo, aparicoes in por_processo.items():
        atual, ambiguo = _escolher_existente(processo, indice.get(processo, []))
        if ambiguo:
            pendencias.append({"motivo": "processo_com_mais_de_um_evento", "processo": processo,
                               "detalhe": ", ".join(sorted(e["id_evento"] for e in indice[processo]))})
            continue
        campos = _campos_novos(aparicoes)
        if atual and campos["municipio"] and _municipios(atual.get("municipio")) != _municipios(campos["municipio"]):
            pendencias.append({"motivo": "municipio_diferente_do_gravado", "processo": processo,
                               "detalhe": f"{atual['id_evento']}: gravado {atual.get('municipio')!r}, pauta {campos['municipio']!r}"})
        eventos.append({
            "acao": "reaproveitar" if atual else "criar", "processo": processo,
            "id_evento": atual["id_evento"] if atual else id_evento(processo),
            "event_id": atual.get("id") if atual else None,
            **{c: (atual or {}).get(c) for c in ("data_evento", "status_editorial", "created_at")},
            "campos": None if atual else campos, "aparicoes": aparicoes,
        })
    return {"eventos": eventos, "pendencias": pendencias, "aparicoes": n_aparicoes}


def urls_dos_documentos(plano: dict) -> List[str]:
    """PDFs de item e de decisão citados pelo plano, sem repetir (as pautas já foram abertas na coleta)."""
    return list(dict.fromkeys(d["url"] for e in plano["eventos"] for a in e["aparicoes"]
                              for d in a["documentos"] + a["decisoes"]))
