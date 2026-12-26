"""
Módulo 7 — orquestrador do coletor CMI (COPAM).

GET da lista pública (filtro tipo_id=15) + GET de cada view-externo na janela
(30 dias atrás + datas futuras). Opcionalmente GET de todos os PDFs de pauta
(inclusive retificações) para segmentar itens. SEM INSERT: esta fatia não grava banco.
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

import acesso
import discovery
import extractor

ObterHtml = Callable[..., str]
ObterBytes = Callable[..., bytes]


def _hoje(valor: Optional[date] = None) -> date:
    return valor or date.today()


def descobrir_cmi(
    obter_html: ObterHtml,
    hoje: Optional[date] = None,
    dias_atras: int = discovery.DIAS_ATRAS,
    incluir_futuro: bool = discovery.INCLUIR_FUTURO,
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


def _ler_pauta(pauta: extractor.Anexo, obter_bytes: ObterBytes):
    """Lê um PDF de pauta. Devolve (itens, leitura, erro); falha nunca vira lista vazia sem motivo."""
    try:
        pdf = obter_bytes(pauta.url)
    except acesso.BarreiraDeAcesso:
        raise  # 401/403/429/CAPTCHA: para a rodada inteira, não insiste nas demais pautas
    except Exception as e:
        return [], "falha_download", _descricao_erro(e)
    if not pdf or not pdf.startswith(b"%PDF"):
        return [], "nao_e_pdf", "conteúdo recebido não é PDF"
    try:
        texto = extractor.texto_pdf(pdf)
    except Exception as e:
        return [], "falha_leitura", _descricao_erro(e)
    if not texto:
        return [], "sem_texto", "PDF sem camada de texto"
    itens = extractor.extrair_itens_pauta(texto)
    if not itens:
        return [], "sem_itens", "nenhum item numerado reconhecido no texto"
    return itens, "ok", None


def _descricao_erro(erro: Exception) -> str:
    detalhe = " ".join(str(erro).split())[:240]
    return f"{type(erro).__name__}: {detalhe}" if detalhe else type(erro).__name__


def _pautas_com_falha(reuniao: dict) -> List[dict]:
    return [p for p in reuniao.get("pautas") or [] if p.get("leitura") not in ("ok", "nao_lida")]


def _marcar_vigencia(itens: List[dict], pautas: List[dict]) -> None:
    """Preenche `vigente` em cada item, sem descartar versão nenhuma.
      True  = versão que vale: única, ou o "Leia-se" da retificação;
      False = histórico: "Onde se lê", ou versão substituída por um "Leia-se";
      None  = indefinido, exige conferência humana: versões repetidas sem "Leia-se" único, ou algum PDF
              de pauta da reunião não foi lido (poderia ser justamente a retificação)."""
    leitura_completa = all(p["leitura"] == "ok" for p in pautas)
    por_numero: dict = {}
    for i in itens:
        por_numero.setdefault(i["numero"], []).append(i)
    for versoes in por_numero.values():
        leia_se = [v for v in versoes if v["trecho"] == "leia_se"]
        for v in versoes:
            if v["trecho"] == "onde_se_le" or (leia_se and v["trecho"] != "leia_se"):
                v["vigente"] = False
            elif leitura_completa and (len(versoes) == 1 or len(leia_se) == 1):
                v["vigente"] = True
            else:
                v["vigente"] = None


def _detalhe_para_dict(item: discovery.ItemReuniao, det: extractor.DetalheReuniao, leituras) -> dict:
    """`leituras`: uma tupla (pauta, itens, leitura, erro) por PDF. Pauta e retificação podem repetir o
    número do item: as versões ficam todas, com a origem; não se decide aqui qual vale."""
    reuniao = {
        "id_reuniao": det.id_reuniao or item.id_reuniao,
        "titulo": det.titulo or item.titulo,
        "data_iso": det.data_iso or item.data_iso,
        "data_listada": det.data_listada or item.data_listada,
        "url_view": item.url_view,
        "unidade": item.unidade,
        "pautas": [
            {"nome": p.nome, "url": p.url, "leitura": leitura, "erro": erro, "n_itens": len(itens)}
            for p, itens, leitura, erro in leituras
        ],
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
                "empresa": i.empresa,
                "projeto": i.projeto,
                "texto": i.texto,
                "pauta_nome": p.nome,
                "pauta_url": p.url,
                "trecho": i.trecho,
            }
            for p, itens, _, _ in leituras
            for i in itens
        ],
    }
    _marcar_vigencia(reuniao["itens_pauta"], reuniao["pautas"])
    return reuniao


def coletar(
    hoje: Optional[date] = None,
    obter_html: Optional[ObterHtml] = None,
    obter_bytes: Optional[ObterBytes] = None,
    dias_atras: int = discovery.DIAS_ATRAS,
    incluir_futuro: bool = discovery.INCLUIR_FUTURO,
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
        leituras = []
        for pauta in det.pautas:
            if baixar_pauta and obter_bytes is not None:
                leituras.append((pauta, *_ler_pauta(pauta, obter_bytes)))
            else:
                leituras.append((pauta, [], "nao_lida", None))
        saida.append(_detalhe_para_dict(item, det, leituras))
    return saida


def _acessador_padrao():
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
            (i for i in fonte_pauta.get("itens_pauta") or [] if i.get("numero") == "11.2" and i.get("vigente") is not False),
            None,
        )
        if item_pauta is None and r2096 and fonte_pauta is not r2096:
            item_pauta = next(
                (i for i in r2096.get("itens_pauta") or [] if i.get("numero") == "11.2" and i.get("vigente") is not False),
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
        "pautas_com_falha": [
            {"id_reuniao": r["id_reuniao"], "nome": p["nome"], "leitura": p["leitura"], "erro": p["erro"]}
            for r in saida
            for p in _pautas_com_falha(r)
        ],
        "itens_sem_versao_definida": [
            {"id_reuniao": r["id_reuniao"], "numero": n}
            for r in saida
            for n in dict.fromkeys(i["numero"] for i in r["itens_pauta"] if i["vigente"] is None)
        ],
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
    p.add_argument("--dias-atras", type=int, default=discovery.DIAS_ATRAS)
    p.add_argument("--sem-pauta", action="store_true", help="Não baixa PDF da pauta")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    try:
        saida = coletar(
            hoje=_parse_hoje(args.hoje),
            dias_atras=args.dias_atras,
            baixar_pauta=not args.sem_pauta,
        )
    except acesso.BarreiraDeAcesso as e:
        print(f"PARADA: a fonte bloqueou o acesso ({e.motivo}); nada foi contornado.", file=sys.stderr)
        return 2
    aceite = _resumo_aceite(saida)
    for f in aceite["pautas_com_falha"]:
        print(f"AVISO: pauta não lida — reunião {f['id_reuniao']}, {f['nome']}: {f['leitura']} ({f['erro']})",
              file=sys.stderr)
    for i in aceite["itens_sem_versao_definida"]:
        print(f"AVISO: versão válida indefinida — reunião {i['id_reuniao']}, item {i['numero']}: conferir na fonte",
              file=sys.stderr)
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
