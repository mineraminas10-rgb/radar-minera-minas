"""M11 como componente técnico: lê os Diários baixados e devolve um registro por ato, sem regra editorial.

Chamado por comum/adaptadores.py (adaptador "almg-diario"). Os termos que identificam cada tipo de ato vêm da
regra (captura.atos); proposição de interesse, filtro, nota e destino também são da regra, aplicados depois.
Não acessa rede nem banco.
"""
from __future__ import annotations

import os

import diario
import dossie
import reconhecimento
from adaptadores import Captura, ErroAdaptador, Registro

ATOS_OBRIGATORIOS = ("atos_retirada_pauta", "atos_retirada_tramitacao", "termos_retirada_coletiva",
                     "termos_verbo_retirada", "atos_convocacao", "atos_ordem_pauta", "atos_parecer", "atos_leitura")


def capturar(captura: dict) -> Captura:
    atos_regra = captura["atos"]
    faltam = [a for a in ATOS_OBRIGATORIOS if not atos_regra.get(a)]
    if faltam:
        raise ErroAdaptador(f"captura.atos sem {faltam}: sem esses termos o tipo do ato não é reconhecido")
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
        d = diario.ler_pdf(os.path.join(pasta, nome))
        atos, vinculos = reconhecimento.reconhecer(d, atos_regra, None)
        saida.paginas += d.paginas
        for a in atos:
            p = a.proposicao
            saida.registros.append(Registro(
                campos={"chave_ato": dossie.chave(p, d.data, a.tipo, a.pagina, a.trecho), "proposicao": p.id,
                        "rotulo": p.rotulo, "tipo_proposicao": p.tipo, "numero": p.numero, "ano": p.ano,
                        "tipo_ato": a.tipo, "data": d.data, "pagina": a.pagina, "trecho": a.trecho,
                        "vinculo": a.vinculo, "arquivo": d.arquivo},
                url_documento=f"diario-almg:{d.arquivo}", hash_documento=d.sha256, trecho=a.trecho))
    return saida
