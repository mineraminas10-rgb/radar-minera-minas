"""Diário do Executivo de Minas Gerais como componente técnico: um registro por norma, sem regra editorial.

Chamado por comum/adaptadores.py (adaptador "diario-executivo-mg"). A descoberta é pela data: o calendário público do
Jornal Minas Gerais diz em que dias da janela houve edição, e cada edição é pedida pela data. Nenhum número de norma entra
aqui. Tipos de ato e termos (contexto, causas, consequências) vêm da regra da carteira; filtro, nota e destino também.

O que é falha de disponibilidade, e nunca "nenhuma norma":
  - resposta HTTP 200 com `dados` nulo para um dia em que houve edição (ou em que o calendário não diz que não houve);
  - resposta sem o caderno do Executivo, com arquivo vazio, com arquivo que não é PDF ou com páginas faltando;
  - edição de outra data no lugar da pedida (os números de caderno do sistema novo repetem os de edições antigas).
Uma falha dessas fica pendente e volta a ser tentada; as outras edições da janela são aproveitadas.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from datetime import date, timedelta
from typing import Dict, List, Optional

import acesso
import diario_mg_leitura as leitura
import motor_regras
from adaptadores import Captura, ErroAdaptador, Registro

API = "https://www.jornalminasgerais.mg.gov.br/api/v1/Jornal/"
CALENDARIO, POR_DATA, POR_ID = API + "ObterUltimaEdicaoECalendarioParaHome", API + "ObterEdicaoPorDataPublicacao", API + "ObterEdicaoPorId/"
CADERNOS = ("Diário do Executivo", "Edição Extra")
SEM_EDICAO_ORDINARIA = (6, 0)   # domingo e segunda: a edição ordinária sai de terça a sábado (Resolução Segov 49, de 23/12/2026)
GRUPOS = ("contexto", "causas", "consequencias")
CAMPOS = ("chave_norma", "tipo", "numero", "ano", "titulo", "ementa", "orgao", "data_ato", "data_publicacao", "edicao", "extra", "pagina",
          *GRUPOS, *(f"{g}_termos" for g in GRUPOS))
MAX_TRECHO = 3500


class EdicaoIndisponivel(ErroAdaptador):
    """A fonte respondeu, mas não entregou a edição. Vale tentar de novo: o documento oficial existe ou pode existir."""
    etapa = "original_obtido"
    retomavel = True


def _json(r, o_que: str = "a consulta") -> dict:
    try:
        d = json.loads(r.corpo.decode("utf-8", "replace"))
    except ValueError:
        raise EdicaoIndisponivel(f"{o_que}: a resposta não é JSON") from None
    if not isinstance(d, dict):
        raise EdicaoIndisponivel(f"{o_que}: a resposta não traz o envelope esperado")
    if not d.get("dados"):
        erros = "; ".join(str(e) for e in d.get("erros") or [])
        raise EdicaoIndisponivel(f"{o_que}: HTTP {r.status} com dados vazios" + (f" ({erros[:150]})" if erros else ""))
    return d["dados"]


def _calendario(acessador) -> Dict[str, List[dict]]:
    """{dia: edições publicadas}, só dos meses que o calendário traz."""
    dias: Dict[str, List[dict]] = {}
    r = acessador.get(CALENDARIO, metodo_acesso="diario_mg_calendario")
    try:
        for e in _json(r, "calendário").get("edicoesCalendario") or []:
            dias.setdefault(str(e.get("dataPublicacao"))[:10], []).append(e)
        if not dias:
            raise EdicaoIndisponivel("calendário sem nenhuma edição")
    except EdicaoIndisponivel:
        acessador.descartar(r.registro)       # a próxima tentativa pede de novo, em vez de reler a resposta vazia
        raise
    return dias


def _conferir(dados: dict, dia: str) -> bytes:
    """O PDF da edição pedida, ou EdicaoIndisponivel dizendo o que faltou."""
    if str(dados.get("dataPublicacao"))[:10] != dia:
        raise EdicaoIndisponivel(f"a fonte devolveu a edição de {str(dados.get('dataPublicacao'))[:10]} no lugar da de {dia}")
    arq = dados.get("arquivoCadernoPrincipal") or {}
    if arq.get("descricaoCaderno") not in CADERNOS:
        raise EdicaoIndisponivel(f"a edição de {dia} veio sem o caderno do Executivo (veio {arq.get('descricaoCaderno')!r})")
    try:
        corpo = base64.b64decode(arq.get("arquivo") or "", validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise EdicaoIndisponivel(f"o arquivo da edição de {dia} veio corrompido") from None
    if not corpo:
        raise EdicaoIndisponivel(f"o arquivo da edição de {dia} veio vazio")
    if not corpo.startswith(b"%PDF"):
        raise EdicaoIndisponivel(f"o arquivo da edição de {dia} não é PDF")
    return corpo


def _ler(dados: dict, dia: str) -> tuple:
    corpo = _conferir(dados, dia)
    try:
        ed = leitura.ler_bytes(corpo)
    except leitura.PdfIlegivel as e:
        raise EdicaoIndisponivel(f"edição de {dia}: {e}") from None
    if ed.data and ed.data != dia:
        raise EdicaoIndisponivel(f"a capa do arquivo traz {ed.data}, e a edição pedida é a de {dia}")
    esperadas = max(ed.paginas_na_capa or 0, dados["arquivoCadernoPrincipal"].get("totalPaginas") or 0)
    if ed.paginas < esperadas:
        raise EdicaoIndisponivel(f"a edição de {dia} tem {esperadas} páginas e só vieram {ed.paginas}")
    return ed, hashlib.sha256(corpo).hexdigest()


def registros(ed: leitura.Edicao, dia: str, captura: dict, url: str, hash_: str, extra: bool) -> List[Registro]:
    saida = []
    for n in leitura.normas(ed, captura["tipos"]):
        achados = leitura.destacar(n, {g: captura.get(g) or [] for g in GRUPOS}, motor_regras.normalizar)
        primeira = n.linhas[0]
        saida.append(Registro(
            campos={"chave_norma": n.chave, "tipo": n.tipo, "numero": n.numero, "ano": n.ano, "titulo": n.titulo, "ementa": n.ementa, "orgao": n.orgao,
                    "data_ato": n.data_ato, "data_publicacao": dia, "edicao": ed.numero, "extra": "sim" if extra else "não", "pagina": primeira.pagina,
                    **{g: achados[g]["texto"] for g in GRUPOS}, **{f"{g}_termos": achados[g]["termos"] for g in GRUPOS}},
            url_documento=url, hash_documento=hash_,
            trecho=f"[Diário do Executivo de {dia}, p. {primeira.pagina}, coluna {primeira.coluna}] {n.texto}"[:MAX_TRECHO]))
    return saida


def capturar(captura: dict, url_fonte: str = "", acessador=None, hoje: Optional[date] = None) -> Captura:
    if acessador is None:
        raise ErroAdaptador("o Diário do Executivo é lido pela rede: falta o acesso")
    hoje, saida, lidas, esperadas = hoje or date.today(), Captura(), 0, 0

    def falhou(dia: str, url: str, erro: Exception, r) -> None:
        saida.completa = False
        saida.falhas.append((url, erro, r.registro if r is not None else None))
        saida.avisos.append(f"{dia} não lido: {erro}"[:300])

    calendario = {}
    try:
        calendario = _calendario(acessador)
    except acesso.BarreiraDeAcesso:
        raise
    except (acesso.AcessoInterrompido, EdicaoIndisponivel) as e:     # sem calendário a leitura segue pela data
        saida.avisos.append(f"calendário não lido: {type(e).__name__}: {e}"[:300])
    meses = {d[:7] for d in calendario}
    for n in range(captura["janela_dias"] + 1):                       # da mais nova para a mais antiga: a republicação vale
        d = hoje - timedelta(days=n)
        dia, no_calendario = d.isoformat(), calendario.get(d.isoformat()) or []
        if dia[:7] in meses and not no_calendario:
            continue                                                  # o calendário cobre o mês e diz que não houve edição
        pedidos = [(POR_DATA, {"dataPublicacao": dia}, bool(no_calendario) and not any(e.get("edicaoOrdinaria") for e in no_calendario))]
        if len(no_calendario) > 1:                                    # ordinária e extra no mesmo dia
            pedidos = [(f"{POR_ID}{e.get('idCadernoPrincipal')}", None, bool(e.get("edicaoExtra"))) for e in no_calendario]
        for url, params, extra in pedidos:
            r = None
            try:
                r = acessador.get(url, params=params, metodo_acesso="diario_mg_edicao")
                ed, hash_ = _ler(_json(r, f"edição de {dia}" + (", que o calendário oficial lista," if no_calendario else "")), dia)
                da_edicao = registros(ed, dia, captura, r.registro.get("url_requisitada") or url, hash_, extra)
                if not da_edicao and not extra:
                    raise ErroAdaptador(f"nenhum ato reconhecido nas {ed.paginas} páginas da edição de {dia}: o formato do Diário mudou?")
            except acesso.BarreiraDeAcesso:
                raise
            except (acesso.AcessoInterrompido, ErroAdaptador) as e:
                if not no_calendario and d.weekday() in SEM_EDICAO_ORDINARIA and isinstance(e, EdicaoIndisponivel):
                    saida.avisos.append(f"sem edição em {dia} (domingo ou segunda, fora do calendário lido)")
                    continue
                esperadas += 1
                falhou(dia, r.registro.get("url_requisitada") or url if r is not None else url, e, r)
                continue
            esperadas, lidas = esperadas + 1, lidas + 1
            saida.paginas += ed.paginas
            saida.registros += da_edicao
    if esperadas and not lidas:
        erro = ErroAdaptador("nenhuma edição da janela foi entregue: " + " | ".join(saida.avisos)[:400])
        erro.falhas = saida.falhas
        raise erro
    if not esperadas:
        saida.avisos.append(f"o calendário oficial não tem edição entre {(hoje - timedelta(days=captura['janela_dias'])).isoformat()} e {hoje.isoformat()}")
    return saida
