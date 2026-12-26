"""Componentes técnicos de coleta que uma regra pode usar.

O catálogo está em adaptadores.json (o mesmo arquivo alimenta a tela de regras). Aqui ficam o acesso ao catálogo e
os adaptadores genéricos, que leem um FORMATO (lista em JSON, CKAN, CSV, Diário da ALMG) e devolvem registros
normalizados. Nenhum adaptador conhece empresa, carteira, filtro editorial, peso ou destino: isso é da regra.

    capturar(adaptador, captura, url_fonte, acessador) -> Captura(registros, completa, avisos)

Valor de parâmetro ou de corpo aceita data relativa: "{hoje}" e "{hoje-30}" viram AAAAMMDD; outro formato vai depois
de dois-pontos ("{hoje-30:%Y-%m-%d}").

`completa` é False quando a leitura parou antes do fim (limite de páginas): a ausência de um registro não pode ser
lida como "não existe". Falha de acesso sobe como exceção e nunca vira lista vazia.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlparse, urlunparse

AQUI = os.path.dirname(os.path.abspath(__file__))
CAMINHO_CATALOGO = os.path.join(AQUI, "adaptadores.json")
SCHEMA = "radar-adaptadores/1"
MAX_PAGINAS_PADRAO = 20


class ErroAdaptador(RuntimeError):
    """Configuração de captura incompatível ou resposta fora do formato combinado."""


def _carregar() -> Dict[str, dict]:
    with open(CAMINHO_CATALOGO, encoding="utf-8") as f:
        dados = json.load(f)
    if dados.get("schema") != SCHEMA:
        raise ErroAdaptador(f"adaptadores.json sem schema {SCHEMA}")
    return dados["adaptadores"]


CATALOGO: Dict[str, dict] = _carregar()

_TIPOS = {"texto": str, "objeto": dict, "lista": list, "inteiro": int, "opcao": str}


@dataclass
class Registro:
    """Um item lido da fonte, antes de qualquer regra."""
    campos: Dict[str, Any]
    url_documento: str            # de onde veio (página da API, PDF, arquivo)
    hash_documento: str
    trecho: str                   # recorte literal que prova o registro


@dataclass
class Captura:
    registros: List[Registro] = field(default_factory=list)
    completa: bool = True
    avisos: List[str] = field(default_factory=list)
    paginas: int = 0


def erros_captura(adaptador: str, captura: dict) -> List[str]:
    """Confere a seção `captura` de uma regra contra o que o adaptador aceita."""
    aceitos = CATALOGO[adaptador].get("captura") or {}
    erros = []
    if not isinstance(captura, dict):
        return ["captura: precisa ser um objeto"]
    for k, v in captura.items():
        if k not in aceitos:
            erros.append(f"captura.{k}: {adaptador} não aceita (aceitos: {sorted(aceitos)})")
            continue
        tipo = aceitos[k]["tipo"]
        if not isinstance(v, _TIPOS[tipo]) or (tipo == "inteiro" and (isinstance(v, bool) or v <= 0)):
            erros.append(f"captura.{k}: precisa ser {tipo} (está {v!r})")
        elif tipo == "opcao" and v not in aceitos[k]["opcoes"]:
            erros.append(f"captura.{k}: {v!r} (aceitos: {aceitos[k]['opcoes']})")
    for k, d in aceitos.items():
        if d.get("obrigatorio") and not captura.get(k):
            erros.append(f"captura.{k}: obrigatório para {adaptador}")
    campos = captura.get("campos")
    if isinstance(campos, dict) and any(not isinstance(c, str) or not c for c in campos.values()):
        erros.append("captura.campos: cada campo precisa do caminho na resposta (texto)")
    pagina = captura.get("pagina")
    if isinstance(pagina, dict):
        desconhecidas = set(pagina) - {"onde", "campo", "inicio", "passo", "max_paginas", "total_paginas", "total_registros"}
        if desconhecidas:
            erros.append(f"captura.pagina: chaves desconhecidas {sorted(desconhecidas)}")
        if not pagina.get("campo"):
            erros.append("captura.pagina.campo: obrigatório")
        if pagina.get("onde", "parametros") not in ("parametros", "corpo"):
            erros.append("captura.pagina.onde: use 'parametros' ou 'corpo'")
    return erros


def no_caminho(dado: Any, caminho: str) -> Any:
    """Valor em `a.b.0.c`; '.' é o próprio dado; ausente = None (nunca erro)."""
    if caminho in ("", "."):
        return dado
    for parte in caminho.split("."):
        if isinstance(dado, dict):
            dado = dado.get(parte)
        elif isinstance(dado, list) and parte.isdigit() and int(parte) < len(dado):
            dado = dado[int(parte)]
        else:
            return None
    return dado


def _campos(item: Any, mapa: Dict[str, str]) -> Dict[str, Any]:
    return {nome: no_caminho(item, caminho) for nome, caminho in mapa.items()}


def _trecho(item: Any) -> str:
    return json.dumps(item, ensure_ascii=False, sort_keys=True)


_RE_HOJE = re.compile(r"\{hoje(?:([+-])(\d{1,4}))?(?::([^}]+))?\}")


def com_datas(valor: Any, hoje: date) -> Any:
    if isinstance(valor, dict):
        return {k: com_datas(v, hoje) for k, v in valor.items()}
    if isinstance(valor, list):
        return [com_datas(v, hoje) for v in valor]
    if not isinstance(valor, str):
        return valor

    def trocar(m) -> str:
        dias = int(m.group(2) or 0) * (-1 if m.group(1) == "-" else 1)
        return (hoje + timedelta(days=dias)).strftime(m.group(3) or "%Y%m%d")
    return _RE_HOJE.sub(trocar, valor)


def _json(resposta) -> Any:
    if resposta.status == 204:  # "sem conteúdo": a fonte respondeu e não há registros
        return None
    try:
        return json.loads(resposta.texto)
    except ValueError as e:
        raise ErroAdaptador(f"a resposta de {resposta.url_final} não é JSON: {e}") from None


def _url_e_parametros(url: str) -> tuple:
    p = urlparse(url)
    params = {k: v[-1] for k, v in parse_qs(p.query, keep_blank_values=True).items()}
    return urlunparse(p._replace(query="")), params


def _json_listagem(captura: dict, url_fonte: str, acessador) -> Captura:
    url, params_url = _url_e_parametros(captura.get("url") or url_fonte)
    params = {**params_url, **(captura.get("parametros") or {})}
    corpo = dict(captura.get("corpo") or {})
    metodo = captura.get("metodo", "GET")
    pag = captura.get("pagina") or {}
    alvo = corpo if pag.get("onde") == "corpo" else params
    numero, passo = pag.get("inicio", 1), pag.get("passo", 1)
    maximo = pag.get("max_paginas", MAX_PAGINAS_PADRAO) if pag else 1
    saida, primeira_anterior = Captura(), None
    for _ in range(maximo):
        if pag:
            alvo[pag["campo"]] = numero
        r = (acessador.post_json(url, corpo, params=params or None, metodo_acesso="regra_json") if metodo == "POST"
             else acessador.get(url, params=params or None, metodo_acesso="regra_json"))
        dado = _json(r)
        lista = [] if dado is None else no_caminho(dado, captura["lista"])
        if isinstance(lista, dict):
            lista = [lista]
        if not isinstance(lista, list):
            raise ErroAdaptador(f"não há lista em {captura['lista']!r} na resposta de {url}: o formato da fonte mudou?")
        saida.paginas += 1
        doc = r.registro.get("url_requisitada") or url
        if lista and pag and lista[0] == primeira_anterior:
            raise ErroAdaptador(f"{url} repetiu a mesma página: a paginação configurada não funciona nesta fonte")
        saida.registros += [Registro(_campos(i, captura["campos"]), doc, r.registro["hash"], _trecho(i)) for i in lista]
        if not pag:
            return saida
        if not lista:
            return saida
        primeira_anterior = lista[0]
        total_p, total_r = (no_caminho(dado, pag[k]) if pag.get(k) else None for k in ("total_paginas", "total_registros"))
        if total_p is not None and saida.paginas >= int(total_p):
            return saida
        if total_r is not None and len(saida.registros) >= int(total_r):
            return saida
        numero += passo
    saida.completa = False
    saida.avisos.append(f"leitura parou no limite de {maximo} páginas; pode haver mais registros na fonte")
    return saida


def _ckan(captura: dict, url_fonte: str, acessador) -> Captura:
    url, params = _url_e_parametros(captura.get("url") or url_fonte)
    params.update(captura.get("parametros") or {})
    if captura.get("resource_id"):
        params["resource_id"] = captura["resource_id"]
    if not params.get("resource_id"):
        raise ErroAdaptador("ckan-datastore sem resource_id (nem na regra, nem no endereço da fonte)")
    limite = captura.get("limite", 1000)
    params["limit"] = limite
    params.pop("offset", None)
    return _json_listagem({
        "url": url, "parametros": params, "lista": "result.records", "campos": captura["campos"],
        "pagina": {"campo": "offset", "inicio": 0, "passo": limite, "total_registros": "result.total",
                   "max_paginas": captura.get("max_paginas", MAX_PAGINAS_PADRAO)}}, url, acessador)


def _csv(captura: dict, url_fonte: str, acessador) -> Captura:
    r = acessador.get(captura.get("url") or url_fonte, metodo_acesso="regra_csv")
    texto = r.corpo.decode(captura.get("codificacao", "utf-8-sig"), "strict")
    leitor = csv.DictReader(io.StringIO(texto), delimiter=captura.get("separador", ";"))
    faltam = sorted(set(captura["campos"].values()) - set(leitor.fieldnames or []))
    if faltam:
        raise ErroAdaptador(f"colunas ausentes no arquivo: {faltam} (há {leitor.fieldnames})")
    doc = r.registro.get("url_requisitada") or r.url_final
    return Captura([Registro({n: l.get(c) for n, c in captura["campos"].items()}, doc, r.registro["hash"], _trecho(l))
                    for l in leitor], paginas=1)


def _almg_diario(captura: dict, url_fonte: str, acessador) -> Captura:
    """Diário do Legislativo: usa a leitura e o reconhecimento do M11, uma linha por ato."""
    pasta = os.path.join(os.path.dirname(AQUI), "m11_legislativo_almg")
    if pasta not in sys.path:
        sys.path.append(pasta)
    import captura as m11_captura  # coletores/m11_legislativo_almg/captura.py
    return m11_captura.capturar(captura)


_GENERICOS = {"json-listagem": _json_listagem, "ckan-datastore": _ckan, "csv-tabela": _csv, "almg-diario": _almg_diario}


def capturar(adaptador: str, captura: dict, url_fonte: str, acessador: Optional[Any], hoje: Optional[date] = None) -> Captura:
    if adaptador not in _GENERICOS:
        raise ErroAdaptador(f"{adaptador!r} não é um adaptador genérico (aceitos: {sorted(_GENERICOS)})")
    datas = {k: com_datas(captura[k], hoje or date.today()) for k in ("parametros", "corpo") if captura.get(k)}
    return _GENERICOS[adaptador]({**captura, **datas}, url_fonte, acessador)
