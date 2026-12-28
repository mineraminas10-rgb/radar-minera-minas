"""M11 como componente técnico: lê os Diários e devolve um registro por ato, sem regra editorial.

Chamado por comum/adaptadores.py (adaptador "almg-diario"). Duas origens:
  janela_dias   descobre as edições dos últimos N dias na página oficial de listagem, baixa e lê (com as erratas)
  pasta_pdfs    lê PDFs L<AAAAMMDD>.pdf já baixados, sem rede
Os termos que identificam cada tipo de ato vêm da regra (captura.atos); proposição de interesse, filtro, nota e
destino também são da regra, aplicados depois. Não acessa banco.
"""
from __future__ import annotations

import os
from datetime import date, timedelta
from typing import Optional
from urllib.parse import urlparse

import acesso
import descoberta
import diario
import dossie
import reconhecimento
from adaptadores import Captura, ErroAdaptador, Registro

ATOS_OBRIGATORIOS = ("atos_retirada_pauta", "atos_retirada_tramitacao", "termos_retirada_coletiva",
                     "termos_verbo_retirada", "atos_convocacao", "atos_ordem_pauta", "atos_parecer", "atos_leitura")


def _acrescentar(saida: Captura, d: diario.Diario, atos_regra: dict, url: str, errata: bool) -> None:
    atos, _ = reconhecimento.reconhecer(d, atos_regra, None)
    saida.paginas += d.paginas
    for a in atos:
        p = a.proposicao
        saida.registros.append(Registro(
            campos={"chave_ato": dossie.chave(p, d.data, a.tipo, a.pagina, a.trecho), "proposicao": p.id,
                    "rotulo": p.rotulo, "tipo_proposicao": p.tipo, "numero": p.numero, "ano": p.ano,
                    "tipo_ato": a.tipo, "data": d.data, "pagina": a.pagina, "trecho": a.trecho,
                    "vinculo": a.vinculo, "arquivo": d.arquivo, "errata": "sim" if errata else "não", "url_pdf": url},
            url_documento=url, hash_documento=d.sha256, trecho=a.trecho))


def _da_rede(captura: dict, url_lista: str, acessador, hoje: date) -> Captura:
    if acessador is None or not url_lista:
        raise ErroAdaptador("janela_dias precisa do endereço da página de listagem na fonte da regra")
    saida = Captura()
    try:
        edicoes, inteira = descoberta.descobrir(acessador, url_lista, hoje - timedelta(days=captura["janela_dias"]), hoje)
    except descoberta.PaginaMudou as e:
        raise ErroAdaptador(str(e)) from None
    if not inteira:
        saida.completa = False
        saida.avisos.append(f"a listagem foi lida até o limite de {descoberta.MAX_PAGINAS} páginas; faltam edições antigas da janela")
    if not edicoes:
        saida.avisos.append(f"a listagem oficial não tem edição nos últimos {captura['janela_dias']} dias")
    for e in edicoes:
        for url, errata in [(e.url, False)] + [(u, True) for u in e.erratas]:
            nome, r = os.path.basename(urlparse(url).path), None
            try:
                r = acessador.get(url, metodo_acesso="diario_pdf")
                corpo = r.corpo
                if not corpo.startswith(b"%PDF"):
                    raise ValueError("o arquivo recebido não é PDF")
                _acrescentar(saida, diario.ler_bytes(corpo, e.data, nome), captura["atos"], url, errata)
            except acesso.BarreiraDeAcesso:
                raise
            except Exception as erro:  # noqa: BLE001 - uma edição com defeito não apaga as outras, mas fica registrada
                saida.completa = False
                saida.falhas.append((url, erro, r.registro if r is not None else None))
                tipo = "errata" if errata else "edição"
                saida.avisos.append(f"{tipo} de {e.data} não lida ({url}): {type(erro).__name__}: {erro}"[:300])
    if edicoes and not saida.paginas:
        erro = ErroAdaptador("nenhuma edição da janela pôde ser lida: " + " | ".join(saida.avisos)[:400])
        erro.falhas = saida.falhas
        raise erro
    return saida


def _da_pasta(captura: dict) -> Captura:
    pasta = os.environ.get("RADAR_M11_PDFS") or captura["pasta_pdfs"]
    datas = captura.get("diarios") or None
    if not os.path.isdir(pasta):
        raise ErroAdaptador(f"pasta de Diários não encontrada: {pasta}")
    nomes = ([f"L{d.replace('-', '')}.pdf" for d in datas] if datas
             else sorted(n for n in os.listdir(pasta) if diario.data_do_arquivo(n)))
    ausentes = [n for n in nomes if not os.path.exists(os.path.join(pasta, n))]
    if ausentes or not nomes:
        raise ErroAdaptador(f"Diários não encontrados em {pasta}: {ausentes or 'nenhum L<AAAAMMDD>.pdf'}")
    saida = Captura()
    for nome in nomes:
        _acrescentar(saida, diario.ler_pdf(os.path.join(pasta, nome)), captura["atos"], f"diario-almg:{nome}", False)
    return saida


def capturar(captura: dict, url_fonte: str = "", acessador=None, hoje: Optional[date] = None) -> Captura:
    faltam = [a for a in ATOS_OBRIGATORIOS if not captura["atos"].get(a)]
    if faltam:
        raise ErroAdaptador(f"captura.atos sem {faltam}: sem esses termos o tipo do ato não é reconhecido")
    if captura.get("janela_dias") and not os.environ.get("RADAR_M11_PDFS"):
        return _da_rede(captura, url_fonte, acessador, hoje or date.today())
    return _da_pasta(captura)
