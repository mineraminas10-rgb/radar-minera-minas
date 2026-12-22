"""
Módulo 7 — orquestrador do coletor CMI (COPAM).

GET da lista pública (filtro tipo_id=15) + GET de cada view-externo na janela
(30 dias atrás + datas futuras). Opcionalmente GET do PDF da pauta para
segmentar itens. SEM INSERT: esta fatia não grava banco.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from typing import Callable, List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))

import discovery
import extractor

ObterHtml = Callable[..., str]
ObterBytes = Callable[..., bytes]


def _hoje(valor: Optional[date] = None) -> date:
    return valor or date.today()


def descobrir_cmi(
    obter_html: ObterHtml,
    hoje: Optional[date] = None,
    dias_atras: int = 30,
    incluir_futuro: bool = True,
) -> List[discovery.ItemReuniao]:
    hoje = _hoje(hoje)
    html = obter_html(discovery.url_indice_cmi())
    itens = discovery.parse_indice(html)
    acumulados: List[discovery.ItemReuniao] = list(itens)
    if not discovery.pagina_esgotou_janela(itens, hoje=hoje, dias_atras=dias_atras):
        for url in discovery.urls_outras_paginas(html):
            html_p = obter_html(url)
            itens_p = discovery.parse_indice(html_p)
            acumulados.extend(itens_p)
            if discovery.pagina_esgotou_janela(itens_p, hoje=hoje, dias_atras=dias_atras):
                break
    return discovery.filtrar_janela(
        acumulados, hoje=hoje, dias_atras=dias_atras, incluir_futuro=incluir_futuro
    )


def _detalhe_para_dict(item: discovery.ItemReuniao, det: extractor.DetalheReuniao, itens_pauta) -> dict:
    return {
        "id_reuniao": det.id_reuniao or item.id_reuniao,
        "titulo": det.titulo or item.titulo,
        "data_iso": det.data_iso or item.data_iso,
        "data_listada": det.data_listada or item.data_listada,
        "url_view": item.url_view,
        "unidade": item.unidade,
        "pautas": [{"nome": p.nome, "url": p.url} for p in det.pautas],
        "documentos": [
            {"nome": d.nome, "municipio": d.municipio, "url": d.url} for d in det.documentos
        ],
        "decisao": {
            "presente": det.decisao.presente,
            "links": [{"nome": l.nome, "url": l.url} for l in det.decisao.links],
        },
        "itens_pauta": [
            {
                "numero": i.numero,
                "processo": i.processo,
                "municipio": i.municipio,
                "texto": i.texto,
            }
            for i in itens_pauta
        ],
    }


def coletar(
    hoje: Optional[date] = None,
    obter_html: Optional[ObterHtml] = None,
    obter_bytes: Optional[ObterBytes] = None,
    dias_atras: int = 30,
    incluir_futuro: bool = True,
    baixar_pauta: bool = True,
    acessador=None,
) -> List[dict]:
    """Lê a fonte. Não grava banco. `acessador` só é usado se obter_html não vier."""
    hoje = _hoje(hoje)
    if obter_html is None:
        if acessador is None:
            acessador = _acessador_padrao()
        obter_html = lambda url, params=None, _a=acessador: _a.get(url, params=params).texto
        if obter_bytes is None:
            obter_bytes = lambda url, _a=acessador: _a.get(url).corpo

    reunioes = descobrir_cmi(
        obter_html, hoje=hoje, dias_atras=dias_atras, incluir_futuro=incluir_futuro
    )
    saida = []
    for item in reunioes:
        html = obter_html(item.url_view)
        det = extractor.parse_view(html, id_reuniao=item.id_reuniao)
        itens_pauta = []
        if baixar_pauta and det.pautas and obter_bytes is not None:
            try:
                pdf = obter_bytes(det.pautas[0].url)
                texto = extractor.texto_pdf(pdf)
                itens_pauta = extractor.extrair_itens_pauta(texto)
            except Exception:
                itens_pauta = []
        saida.append(_detalhe_para_dict(item, det, itens_pauta))
    return saida


def _acessador_padrao():
    import acesso

    return acesso.Acessador(modulo="M7", source_id="copam-cmi", max_requisicoes=80, timeout=45)


def _resumo_aceite(saida: List[dict]) -> dict:
    """Prova local do aceite: 143ª 18/12 + id 2096 item 11.2 Vale/Timbopeba/Doutor/1317/2023."""
    por_id = {r["id_reuniao"]: r for r in saida}
    r2090 = por_id.get("2090")
    r2096 = por_id.get("2096")
    item_doc = None
    if r2096:
        item_doc = next(
            (d for d in r2096.get("documentos") or [] if "11.2" in (d.get("nome") or "")),
            None,
        )
    item_pauta = None
    fonte_pauta = r2090 or r2096
    if fonte_pauta:
        item_pauta = next(
            (i for i in fonte_pauta.get("itens_pauta") or [] if i.get("numero") == "11.2"),
            None,
        )
        if item_pauta is None and r2096 and fonte_pauta is not r2096:
            item_pauta = next(
                (i for i in r2096.get("itens_pauta") or [] if i.get("numero") == "11.2"),
                None,
            )
    texto = " ".join(
        [
            (item_pauta or {}).get("texto") or "",
            (item_doc or {}).get("nome") or "",
        ]
    )
    return {
        "n_reunioes": len(saida),
        "ids": [r["id_reuniao"] for r in saida],
        "tem_2090_18_12": bool(
            r2090
            and r2090.get("data_iso") == "2026-12-18"
            and "143" in (r2090.get("titulo") or "")
        ),
        "tem_2096": bool(r2096),
        "titulo_2096": (r2096 or {}).get("titulo"),
        "data_2096": (r2096 or {}).get("data_iso"),
        "item_11_2_documento": item_doc,
        "item_11_2_pauta": {
            "numero": (item_pauta or {}).get("numero"),
            "processo": (item_pauta or {}).get("processo"),
            "municipio": (item_pauta or {}).get("municipio"),
            "tem_vale": "Vale" in texto,
            "tem_timbopeba": "Timbopeba" in texto,
            "tem_doutor": "Doutor" in texto,
            "processo_1317": (item_pauta or {}).get("processo") == "1317/2023",
        }
        if item_pauta or item_doc
        else None,
        "decisao_2096": (r2096 or {}).get("decisao"),
        "decisao_2090": (r2090 or {}).get("decisao"),
    }


def _parse_hoje(texto: Optional[str]) -> Optional[date]:
    if not texto:
        return None
    return datetime.strptime(texto, "%Y-%m-%d").date()


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Coletor M7 CMI — GET only, sem INSERT")
    p.add_argument("--hoje", help="YYYY-MM-DD (padrão: hoje local)")
    p.add_argument("--dias-atras", type=int, default=30)
    p.add_argument("--sem-pauta", action="store_true", help="Não baixa PDF da pauta")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    saida = coletar(
        hoje=_parse_hoje(args.hoje),
        dias_atras=args.dias_atras,
        baixar_pauta=not args.sem_pauta,
    )
    aceite = _resumo_aceite(saida)
    if args.json:
        print(json.dumps({"reunioes": saida, "aceite": aceite}, ensure_ascii=False, indent=2))
    else:
        print(f"M7 CMI GET janela {args.dias_atras}d+futuro — {len(saida)} reunião(ões)")
        for r in saida:
            n_doc = len(r.get("documentos") or [])
            n_item = len(r.get("itens_pauta") or [])
            dec = "com decisão" if (r.get("decisao") or {}).get("presente") else "sem decisão"
            print(f"  {r['id_reuniao']} {r.get('data_iso')} {r.get('titulo')} docs={n_doc} itens={n_item} {dec}")
        print("aceite:", json.dumps(aceite, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
