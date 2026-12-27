"""
Módulo 7 — gravação da pauta da CMI no Radar. Sem `--gravar`, só SIMULA: mostra o que entraria e termina.

  python gravar.py --eventos-existentes eventos.json     simula sem tocar no banco
  python gravar.py                                       simula lendo do banco os eventos já existentes
  python gravar.py --reuniao 2096 --gravar               grava só a reunião 2096

Ordem da rodada com `--gravar`: confere empresa e carteira, lê a fonte inteira, abre os PDFs e só então
escreve. Se a fonte bloquear o acesso, nenhum evento é gravado e a execução fica registrada como falha.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timezone
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "comum"))

import acesso
import cartas_config
import log_busca
import novidades
import regra_execucao
import rotas

import db_writer
import discovery
import main as coletor
import planejamento

MAX_REQUISICOES = 150
MAX_REQUISICOES = cartas_config.valor("pautas-copam", "modulos.M7.execucao.max_requisicoes", MAX_REQUISICOES)


def ler_fonte(acessador, hoje: Optional[date] = None, dias_atras: int = discovery.DIAS_ATRAS,
              reunioes: Optional[List[str]] = None) -> List[dict]:
    saida = coletor.coletar(hoje=hoje, dias_atras=dias_atras, acessador=acessador)
    if not reunioes:
        return saida
    faltam = set(reunioes) - {r["id_reuniao"] for r in saida}
    if faltam:
        raise RuntimeError(f"Reunião fora da janela lida: {', '.join(sorted(faltam))}")
    return [r for r in saida if r["id_reuniao"] in reunioes]


def _hashes(acessador) -> dict:
    return {r["url_original"]: r["hash"] for r in acessador.registros if r["resultado"] == "ok"}


def abrir_documentos(acessador, plano: dict) -> dict:
    """{url: hash} de pautas, documentos de item e decisões. O que não abrir vira pendência; bloqueio sobe."""
    for url in planejamento.urls_dos_documentos(plano):
        try:
            corpo = acessador.get(url).corpo
            motivo = None if corpo.startswith(b"%PDF") else "conteúdo recebido não é PDF"
        except acesso.BarreiraDeAcesso:
            raise
        except acesso.AcessoInterrompido as e:
            motivo = e.motivo
        if motivo:
            plano["pendencias"].append({"motivo": "documento_nao_aberto", "detalhe": f"{url}: {motivo}"})
    ruins = {p["detalhe"].split(": ", 1)[0] for p in plano["pendencias"] if p["motivo"] == "documento_nao_aberto"}
    return {url: h for url, h in _hashes(acessador).items() if url not in ruins}


def separar_novidades(sb, evento: dict) -> List[dict]:
    """Processo que já tem evento: deixa no plano só o que pode ser fato novo e devolve o que ficou de fora.

    Reunião já registrada no evento continua no plano (a gravação não repete nada e pega decisão ou documento que saiu
    depois). Reunião posterior ao último fato conhecido, ou à criação do evento, entra inteira. De reunião anterior que o evento não registra,
    só a decisão publicada interessa: a pauta antiga é histórico e não se refaz."""
    sabidas, ultima = db_writer.reunioes_do_evento(sb, evento["event_id"])
    ultima = max([d for d in (ultima, str(evento.get("data_evento") or "")[:10]) if d], default=None)
    criado = str(evento.get("created_at") or "")[:10]
    ficam, fora = [], []
    for a in evento["aparicoes"]:
        data = a["data"] or ""
        if (a["numero"], a["id_reuniao"]) in sabidas or ultima is None or data > ultima or (criado and data >= criado):
            ficam.append(a)
            continue
        fora.append({"id_evento": evento["id_evento"], "id_reuniao": a["id_reuniao"], "item": a["numero"], "data": a["data"]})
        if a["decisoes"]:
            ficam.append({**a, "evidencias": [], "documentos": [], "so_decisao": True})
    evento["aparicoes"] = ficam
    return fora


def gravar_evento(sb, evento: dict, hashes: dict, execucao_id: str, fonte: dict, acrescimos: Optional[list] = None) -> str:
    """Grava um evento do plano. Devolve novo | atualizado | identico. `acrescimos` recebe o que entrou de novo."""
    emp = fonte["empresa_id"]
    event_id, acrescentou = evento["event_id"], False
    acrescimos = [] if acrescimos is None else acrescimos

    def anotar(tipo: str, a: dict, trecho: str, evidencia_id: Optional[str] = None) -> None:
        acrescimos.append(novidades.resumo({"id": event_id, "id_evento": evento["id_evento"],
                                            "status_editorial": evento.get("status_editorial")},
                                           tipo, a["data"], trecho, evidencia_id))

    if event_id is None:
        event_id = db_writer.criar_evento(sb, evento["id_evento"], evento["campos"], execucao_id, emp,
                                          fonte["carteira_id"], fonte["id"])
    for a in evento["aparicoes"]:
        evidencia_do_item = None
        for ev in a["evidencias"]:
            doc_id, _ = db_writer.garantir_documento(sb, ev["url_pauta"], hashes[ev["url_pauta"]], "pauta_copam", emp,
                                                      event_id)
            ev_id, criada = db_writer.garantir_evidencia(sb, event_id, doc_id, ev["campo"], ev["trecho_literal"], emp)
            acrescentou |= criada
            if ev["trecho_literal"] == a["item"]["texto"]:
                evidencia_do_item = ev_id
        for d in a["documentos"]:
            if d["url"] in hashes:
                if db_writer.garantir_documento(sb, d["url"], hashes[d["url"]], "documento_item_pauta", emp, event_id)[1]:
                    acrescentou = True
                    anotar("documento_do_item", a, d["nome"] or d["url"])
        for d in a["decisoes"]:
            if d["url"] in hashes:
                # O trecho é o nome do link publicado; o conteúdo da decisão não é interpretado.
                doc_id, _ = db_writer.garantir_documento(sb, d["url"], hashes[d["url"]], "decisao_copam", emp,
                                                          event_id)
                ev_id, criada = db_writer.garantir_evidencia(sb, event_id, doc_id, "decisao_da_reuniao_publicada",
                                                             d["nome"] or d["url"], emp)
                if criada:
                    acrescentou = True
                    anotar("decisao_publicada", a, d["nome"] or d["url"], ev_id)
        if a.get("so_decisao"):
            continue
        if db_writer.garantir_marco_pauta(sb, event_id, a["data"], a["numero"], a["titulo_reuniao"], a["url_view"],
                                          evidencia_do_item, emp):
            acrescentou = True
            anotar("nova_passagem_em_pauta", a, a["item"]["texto"], evidencia_do_item)
    if evento["event_id"] is None:
        return "novo"
    return "atualizado" if acrescentou else "identico"


def executar(sb, acessador, ambiente: str = "piloto", hoje: Optional[date] = None, dias_atras: int = discovery.DIAS_ATRAS,
             reunioes: Optional[List[str]] = None) -> dict:
    fonte = db_writer.buscar_fonte(sb)
    id_execucao = f"M7-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    execucao_id = db_writer.criar_execucao(sb, id_execucao, ambiente, fonte["empresa_id"], fonte["carteira_id"])

    def registrar(reg):
        reg["versao_rotas"] = rotas.VERSAO_ROTAS
        try:
            log_busca.gravar(sb, reg, execucao_id, fonte["id"], fonte["empresa_id"])
        except Exception as e:  # noqa: BLE001 - o log não pode derrubar a leitura
            print(f"[M7] aviso: log_busca não gravado ({e})", file=sys.stderr)

    acessador.sink = registrar
    totais = {"novo": 0, "atualizado": 0, "identico": 0, "erros": [], "pendencias": [],
              "chamadas_ia": 0, "custo_estimado_reais": 0.0}
    try:
        lidas = ler_fonte(acessador, hoje, dias_atras, reunioes)
        plano = planejamento.planejar(lidas, db_writer.listar_eventos(sb, fonte["empresa_id"]))
        preservar = regra_execucao.preservar_existentes()
        if preservar:  # nada do evento é alterado; só entra o que a fonte trouxe de novo sobre ele
            totais["novidades"], totais["anteriores"] = [], []
            for e in plano["eventos"]:
                if e["event_id"] is not None:
                    totais["anteriores"] += separar_novidades(sb, e)
        hashes = abrir_documentos(acessador, plano)
        totais["pendencias"] = plano["pendencias"]
        for evento in plano["eventos"]:
            try:
                acrescimos: List[dict] = []
                totais[gravar_evento(sb, evento, hashes, execucao_id, fonte, acrescimos)] += 1
                if preservar and evento["event_id"] is not None:
                    totais["novidades"] += acrescimos
            except Exception as e:  # noqa: BLE001 - um evento com erro não impede os demais
                totais["erros"].append({"id_evento": evento["id_evento"], "erro": f"{type(e).__name__}: {e}"[:300]})
        # O banco exige analisados = identicos + atualizados + novos + duplicatas + descartados.
        db_writer.registrar_log_coleta(sb, execucao_id, fonte["id"], {
            "brutos": plano["aparicoes"], "filtrados": len(plano["eventos"]),
            "analisados": totais["novo"] + totais["atualizado"] + totais["identico"],
            "novos": totais["novo"], "atualizados": totais["atualizado"], "identicos": totais["identico"],
            "descartados": 0, "erros": len(totais["erros"])}, fonte["empresa_id"])
    except Exception as e:
        totais["falha"] = f"{type(e).__name__}: {e}"[:300]
        db_writer.finalizar_execucao(sb, execucao_id, totais, "falha")
        raise
    db_writer.finalizar_execucao(sb, execucao_id, totais, "parcial" if totais["erros"] else "concluída")
    return {"id_execucao": id_execucao, **totais}


def imprimir_plano(plano: dict) -> None:
    n = {a: sum(e["acao"] == a for e in plano["eventos"]) for a in ("criar", "reaproveitar")}
    print(f"SIMULAÇÃO: nada foi gravado. {plano['aparicoes']} aparições em pauta, {n['criar']} eventos a criar, "
          f"{n['reaproveitar']} já existentes a complementar, {len(plano['pendencias'])} pendência(s).")
    for e in plano["eventos"]:
        titulo = e["campos"]["titulo_fato"] if e["campos"] else "evento mantido como está"
        onde = ", ".join(f"{a['id_reuniao']} item {a['numero']}" for a in e["aparicoes"])
        print(f"  {e['acao']:<12} {e['id_evento']} | {titulo} | reuniões: {onde}")
    for p in plano["pendencias"]:
        print("  PENDÊNCIA   ", json.dumps(p, ensure_ascii=False))


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="M7 CMI: simula (padrão) ou grava a pauta no Radar")
    p.add_argument("--gravar", action="store_true", help="grava no banco; sem esta opção, só simula")
    p.add_argument("--reuniao", action="append", help="id da reunião (view-externo?id=); pode repetir")
    p.add_argument("--hoje", help="YYYY-MM-DD (padrão: hoje local)")
    p.add_argument("--dias-atras", type=int, default=discovery.DIAS_ATRAS)
    p.add_argument("--ambiente", default="piloto", choices=["piloto", "homologacao", "producao"])
    p.add_argument("--eventos-existentes", metavar="ARQUIVO",
                   help="JSON com id_evento, processo e municipio dos eventos M7; simula sem tocar no banco")
    p.add_argument("--json", action="store_true", help="simulação em JSON")
    args = p.parse_args(argv)
    if args.gravar and args.eventos_existentes:
        p.error("--eventos-existentes é só para simulação")
    hoje = date.fromisoformat(args.hoje) if args.hoje else None
    acessador = acesso.Acessador(modulo="M7", source_id="copam-cmi", max_requisicoes=MAX_REQUISICOES, timeout=45)
    try:
        if args.gravar:
            r = executar(db_writer.get_client(), acessador, args.ambiente, hoje, args.dias_atras, args.reuniao)
            print(json.dumps(r, ensure_ascii=False, indent=2))
            return 1 if r["erros"] else 0
        if args.eventos_existentes:
            with open(args.eventos_existentes, encoding="utf-8") as f:
                existentes = json.load(f)
        else:
            sb = db_writer.get_client()
            existentes = db_writer.listar_eventos(sb, db_writer.buscar_fonte(sb)["empresa_id"])
        plano = planejamento.planejar(ler_fonte(acessador, hoje, args.dias_atras, args.reuniao), existentes)
    except acesso.BarreiraDeAcesso as e:
        print(f"PARADA: a fonte bloqueou o acesso ({e.motivo}); nada foi contornado.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(plano, ensure_ascii=False, indent=2))
    else:
        imprimir_plano(plano)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
