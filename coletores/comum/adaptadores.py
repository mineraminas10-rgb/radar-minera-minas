"""Componentes técnicos de coleta que uma regra pode usar.

O catálogo está em adaptadores.json (o mesmo arquivo alimenta a tela de regras). Aqui ficam o acesso ao catálogo e
os adaptadores genéricos, que leem um FORMATO (lista em JSON, página HTML, CKAN, CSV, Diário da ALMG, Diário do Executivo) e devolvem registros
normalizados. Nenhum adaptador conhece empresa, carteira, filtro editorial, peso ou destino: isso é da regra.

    capturar(adaptador, captura, url_fonte, acessador) -> Captura(registros, completa, avisos)

Endereço (também o do detalhe), valor de parâmetro ou de corpo aceita data relativa: "{hoje}" e "{hoje-30}" viram AAAAMMDD; outro formato vai depois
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
import zipfile
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, quote, urljoin, urlparse, urlunparse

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

_RE_CAMPO = re.compile(r"\{(\w+)\}")
_RE_ENCHIMENTO = re.compile(r" {8,}")      # colunas de largura fixa: sem isto o recorte da prova seria só espaço
MAX_EXPANDIR = 100
MAX_CSV = 400_000_000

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
    falhas: List[tuple] = field(default_factory=list)   # (endereço, erro, acesso lido ou None): partes que não abriram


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
    for grupo in CATALOGO[adaptador].get("captura_um_de") or []:
        if sum(bool(captura.get(k)) for k in grupo) != 1:
            erros.append(f"captura: informe exatamente um entre {grupo}")
    if any(not isinstance(u, str) or not u.startswith("https://") for u in captura.get("mais_urls") or [] if isinstance(captura["mais_urls"], list)):
        erros.append("captura.mais_urls: endereços começando com https://")
    campos = captura.get("campos")
    if isinstance(campos, dict) and any(not isinstance(c, str) or not c for c in campos.values()):
        erros.append("captura.campos: cada campo precisa do caminho na resposta (texto)")
    exp = captura.get("expandir")
    if isinstance(exp, dict):
        base = set(campos) if isinstance(campos, dict) else set()
        novos = exp.get("campos")
        if set(exp) - {"url", "lista", "campos", "max_itens", "vazio"}:
            erros.append(f"captura.expandir: chaves desconhecidas {sorted(set(exp) - {'url', 'lista', 'campos', 'max_itens', 'vazio'})}")
        if not isinstance(exp.get("url"), str) or not exp["url"].startswith("https://"):
            erros.append("captura.expandir.url: endereço começando com https://")
        elif not _RE_CAMPO.findall(exp["url"]) or set(_RE_CAMPO.findall(exp["url"])) - base:
            erros.append("captura.expandir.url: use {campo} com um campo lido na lista")
        if not isinstance(exp.get("lista"), str) or not exp["lista"]:
            erros.append("captura.expandir.lista: obrigatório")
        if not isinstance(novos, dict) or not novos or any(not isinstance(c, str) or not c for c in novos.values()):
            erros.append("captura.expandir.campos: cada campo precisa do caminho na resposta (texto)")
        elif set(novos) & base:
            erros.append(f"captura.expandir.campos: nomes repetidos da lista {sorted(set(novos) & base)}")
        m = exp.get("max_itens", 1)
        if isinstance(m, bool) or not isinstance(m, int) or m < 1:
            erros.append("captura.expandir.max_itens: inteiro a partir de 1")
        if exp.get("vazio", "manter") not in ("manter", "descartar"):
            erros.append("captura.expandir.vazio: manter ou descartar")
    recortes = captura.get("recortes")
    for nome, padrao in (recortes.items() if isinstance(recortes, dict) else ()):
        if not isinstance(campos, dict) or nome not in campos:
            erros.append(f"captura.recortes.{nome}: não é um campo lido")
        try:
            if re.compile(padrao).groups != 1:
                erros.append(f"captura.recortes.{nome}: a expressão precisa de um grupo")
        except (re.error, TypeError):
            erros.append(f"captura.recortes.{nome}: expressão inválida")
    pagina = captura.get("pagina")
    if isinstance(pagina, dict):
        html = adaptador == "html-lista"
        desconhecidas = set(pagina) - {"onde", "campo", "inicio", "passo", "max_paginas", *(["parar_antes_de"] if html else ["total_paginas", "total_registros"])}
        parar = pagina.get("parar_antes_de")
        if html and parar is not None and not (isinstance(parar, dict) and set(parar) == {"campo", "dias"} and isinstance(campos, dict)
                                               and parar["campo"] in campos and type(parar["dias"]) is int and parar["dias"] > 0):
            erros.append("captura.pagina.parar_antes_de: campo (data lida) e dias (inteiro a partir de 1)")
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
    lidos = {nome: no_caminho(item, caminho) for nome, caminho in mapa.items()}
    return {n: v.strip() if isinstance(v, str) else v for n, v in lidos.items()}   # há fonte que completa o texto com espaços


def _trecho(item: Any) -> str:
    return _RE_ENCHIMENTO.sub(" ", json.dumps(item, ensure_ascii=False, sort_keys=True))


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


def _json(resposta, elemento: Optional[str] = None) -> Any:
    if resposta.status == 204:  # "sem conteúdo": a fonte respondeu e não há registros
        return None
    texto = resposta.texto
    if elemento:
        achado = re.search(rf"<script\b[^>]*\bid=[\"']{re.escape(elemento)}[\"'][^>]*>(.*?)</script>", texto, re.S | re.I)
        if not achado:
            raise ErroAdaptador(f"a página {resposta.url_final} não traz o elemento {elemento!r}: o formato da fonte mudou?")
        texto = achado.group(1)
    try:
        return json.loads(texto)
    except ValueError as e:
        raise ErroAdaptador(f"a resposta de {resposta.url_final} não é JSON: {e}") from None


def _url_e_parametros(url: str) -> tuple:
    p = urlparse(url)
    params = {k: v[-1] for k, v in parse_qs(p.query, keep_blank_values=True).items()}
    return urlunparse(p._replace(query="")), params


_RE_MARCACAO = re.compile(r"</?[a-zA-Z][^>]*>")


def _recortar(campos: Dict[str, Any], recortes: Dict[str, Any]) -> Dict[str, Any]:
    """Fica só a parte do campo que a expressão da regra pede (o dia de uma data, o número de um código)."""
    achados = {n: p.search(str(campos[n])) if campos.get(n) not in (None, "") else None for n, p in recortes.items()}
    return {**campos, **{n: a.group(1).strip() if a and a.group(1) else None for n, a in achados.items()}}


def _recortes(captura: dict) -> Dict[str, Any]:
    return {n: re.compile(p) for n, p in (captura.get("recortes") or {}).items()}


def _json_listagem(captura: dict, url_fonte: str, acessador) -> Captura:
    url, params_url = _url_e_parametros(captura.get("url") or url_fonte)
    params = {**params_url, **(captura.get("parametros") or {})}
    corpo = dict(captura.get("corpo") or {})
    metodo = captura.get("metodo", "GET")
    pag = captura.get("pagina") or {}
    alvo = corpo if pag.get("onde") == "corpo" else params
    numero, passo = pag.get("inicio", 1), pag.get("passo", 1)
    maximo = pag.get("max_paginas", MAX_PAGINAS_PADRAO) if pag else 1
    saida, primeira_anterior, recortes = Captura(), None, _recortes(captura)
    for _ in range(maximo):
        if pag:
            alvo[pag["campo"]] = numero
        r = (acessador.post_json(url, corpo, params=params or None, metodo_acesso="regra_json") if metodo == "POST"
             else acessador.get(url, params=params or None, metodo_acesso="regra_json"))
        dado = _json(r, captura.get("elemento"))
        lista = [] if dado is None else no_caminho(dado, captura["lista"])
        if isinstance(lista, dict):
            lista = [lista]
        if lista is None and captura.get("lista_ausente") == "vazio" and no_caminho(dado, captura["lista"].split(".")[0]) is not None:
            lista = []  # a fonte respondeu no formato conhecido e não há itens: é zero, não falha
        if not isinstance(lista, list):
            raise ErroAdaptador(f"não há lista em {captura['lista']!r} na resposta de {url}: o formato da fonte mudou?")
        saida.paginas += 1
        doc = r.registro.get("url_requisitada") or url
        if lista and pag and lista[0] == primeira_anterior:
            raise ErroAdaptador(f"{url} repetiu a mesma página: a paginação configurada não funciona nesta fonte")
        for i in lista:
            campos = _campos(i, captura["campos"])
            if captura.get("elemento"):   # lista tirada de página: o texto pode vir com a marcação do destaque da busca
                campos = {k: _RE_MARCACAO.sub("", v) if isinstance(v, str) else v for k, v in campos.items()}
            saida.registros.append(Registro(_recortar(campos, recortes), doc, r.registro["hash"], _trecho(i)))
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


def _listagem_expandida(captura: dict, url_fonte: str, acessador) -> Captura:
    """Lista e, para cada item, uma segunda consulta (evento -> pauta, votação -> votos). O registro junta os dois.

    Detalhe que não abre não some: o item sai com os campos do detalhe vazios, `completa` fica False e o motivo vai
    para os avisos. Barreira de acesso interrompe a leitura toda, como sempre."""
    base = Captura()
    for url in dict.fromkeys([captura.get("url") or url_fonte, *(captura.get("mais_urls") or [])]):   # iguais só uma vez
        parte = _json_listagem({**captura, "url": url}, url_fonte, acessador)
        base.registros += parte.registros
        base.avisos += parte.avisos
        base.paginas += parte.paginas
        base.completa = base.completa and parte.completa
    exp = captura.get("expandir")
    if not exp:
        return base
    import acesso
    maximo, vazios = exp.get("max_itens", MAX_EXPANDIR), dict.fromkeys(exp["campos"])
    saida = Captura(completa=base.completa, avisos=list(base.avisos), paginas=base.paginas)
    vistos: Dict[str, Optional[list]] = {}
    for reg in base.registros:
        faltam = [c for c in _RE_CAMPO.findall(exp["url"]) if reg.campos.get(c) in (None, "")]
        url = _RE_CAMPO.sub(lambda m: quote(str(reg.campos.get(m.group(1))), safe=""), exp["url"])
        motivo, linhas, r = None, None, None
        if faltam:
            motivo = f"item sem {faltam}"
        elif url not in vistos and len(vistos) >= maximo:
            motivo = f"limite de {maximo} detalhes por leitura"
        else:
            if url not in vistos:
                vistos[url] = None
                try:
                    r = acessador.get(url, metodo_acesso="regra_json_detalhe")
                    lista = no_caminho(_json(r), exp["lista"])
                    lista = [lista] if isinstance(lista, dict) else [] if lista is None and r.status == 204 else lista
                    if not isinstance(lista, list):
                        raise ErroAdaptador(f"não há lista em {exp['lista']!r}")
                    vistos[url] = [(_campos(i, exp["campos"]), _trecho(i), r.registro.get("url_requisitada") or url, r.registro["hash"])
                                   for i in lista]
                except acesso.BarreiraDeAcesso:
                    raise
                except (acesso.AcessoInterrompido, ErroAdaptador) as e:
                    motivo = str(e)
                    saida.falhas.append((url, e, r.registro if r is not None else None))
            linhas = vistos[url]
            if linhas is None and not motivo:
                motivo = "o detalhe não abriu"
        if motivo:
            saida.completa = False
            saida.avisos.append(f"detalhe não lido ({url if not faltam else 'sem endereço'}): {motivo}"[:300])
            saida.registros.append(Registro({**reg.campos, **vazios}, reg.url_documento, reg.hash_documento, reg.trecho))
        elif linhas:
            saida.registros += [Registro({**reg.campos, **c}, doc, h, t) for c, t, doc, h in linhas]
        elif exp.get("vazio", "manter") == "manter":  # a fonte respondeu e não há detalhe: isso também é informação
            saida.registros.append(Registro({**reg.campos, **vazios}, reg.url_documento, reg.hash_documento, reg.trecho))
    return saida


def _recursos_do_conjunto(url: str, captura: dict, acessador) -> List[str]:
    """Portal que publica um arquivo novo por mês ou ano: os mais recentes do conjunto, pela data do próprio portal."""
    base = url.rsplit("/", 1)[0]
    d = _json(acessador.get(f"{base}/package_show", {"id": captura["conjunto"]}, metodo_acesso="regra_json")) or {}
    recursos = [r for r in no_caminho(d, "result.resources") or [] if r.get("datastore_active") and r.get("id")]
    if not recursos:
        raise ErroAdaptador(f"o conjunto {captura['conjunto']!r} não tem arquivo com leitura por API")
    recursos.sort(key=lambda r: str(r.get("last_modified") or r.get("created") or ""), reverse=True)
    return [r["id"] for r in recursos[:captura.get("ultimos_recursos", 1)]]


def _ckan(captura: dict, url_fonte: str, acessador) -> Captura:
    url, params = _url_e_parametros(captura.get("url") or url_fonte)
    params.update(captura.get("parametros") or {})
    if captura.get("conjunto") and captura.get("resource_id"):
        raise ErroAdaptador("ckan-datastore: informe resource_id ou conjunto, não os dois")
    if captura.get("conjunto"):
        ids = _recursos_do_conjunto(url, captura, acessador)
    else:
        ids = [captura.get("resource_id") or params.get("resource_id")]
    if not ids[0]:
        raise ErroAdaptador("ckan-datastore sem resource_id (nem na regra, nem no endereço da fonte)")
    limite = captura.get("limite", 1000)
    params["limit"] = limite
    params.pop("offset", None)
    saida = Captura()
    for recurso in ids:
        c = _json_listagem({
            "url": url, "parametros": {**params, "resource_id": recurso}, "lista": "result.records", "campos": captura["campos"],
            "pagina": {"campo": "offset", "inicio": 0, "passo": limite, "total_registros": "result.total",
                       "max_paginas": captura.get("max_paginas", MAX_PAGINAS_PADRAO)}}, url, acessador)
        saida.registros += c.registros
        saida.paginas += c.paginas
        saida.avisos += c.avisos
        saida.falhas += c.falhas
        saida.completa = saida.completa and c.completa
    return saida


def _csv(captura: dict, url_fonte: str, acessador) -> Captura:
    r = acessador.get(captura.get("url") or url_fonte, metodo_acesso="regra_csv")
    corpo, dentro = r.corpo, captura.get("arquivo_zip")
    if dentro:
        try:
            with zipfile.ZipFile(io.BytesIO(corpo)) as z:
                nomes = [n for n in z.namelist() if dentro.lower() in n.lower()]
                if len(nomes) != 1:
                    raise ErroAdaptador(f"captura.arquivo_zip {dentro!r} deveria indicar um arquivo só (no pacote há {z.namelist()[:20]})")
                if z.getinfo(nomes[0]).file_size > MAX_CSV:
                    raise ErroAdaptador(f"{nomes[0]} passa de {MAX_CSV} bytes")
                corpo = z.read(nomes[0])
        except zipfile.BadZipFile:
            raise ErroAdaptador(f"a resposta de {r.url_final} não é um pacote zip") from None
    try:
        texto = corpo.decode(captura.get("codificacao", "utf-8-sig"), "strict")
    except (UnicodeDecodeError, LookupError) as e:
        raise ErroAdaptador(f"captura.codificacao não serve para este arquivo: {e}") from None
    leitor = csv.DictReader(io.StringIO(texto), delimiter=captura.get("separador", ";"))
    faltam = sorted(set(captura["campos"].values()) - set(leitor.fieldnames or []))
    if faltam:
        raise ErroAdaptador(f"colunas ausentes no arquivo: {faltam} (há {leitor.fieldnames})")
    doc = r.registro.get("url_requisitada") or r.url_final
    return Captura([Registro({n: (l.get(c) or "").strip() for n, c in captura["campos"].items()}, doc, r.registro["hash"], _trecho(l))
                    for l in leitor], paginas=1)


def _almg_diario(captura: dict, url_fonte: str, acessador, hoje: Optional[date] = None) -> Captura:
    """Diário do Legislativo: usa a leitura e o reconhecimento do M11, uma linha por ato."""
    pasta = os.path.join(os.path.dirname(AQUI), "m11_legislativo_almg")
    if pasta not in sys.path:
        sys.path.append(pasta)
    import captura as m11_captura  # coletores/m11_legislativo_almg/captura.py
    return m11_captura.capturar(captura, url_fonte, acessador, hoje)


def _diario_executivo_mg(captura: dict, url_fonte: str, acessador, hoje: Optional[date] = None) -> Captura:
    """Diário do Executivo de Minas Gerais: descoberta pela data, uma linha por norma (componente M12)."""
    pasta = os.path.join(os.path.dirname(AQUI), "m12_diario_executivo_mg")
    if pasta not in sys.path:
        sys.path.append(pasta)
    import diario_mg_captura  # coletores/m12_diario_executivo_mg/diario_mg_captura.py
    return diario_mg_captura.capturar(captura, url_fonte, acessador, hoje)


def _seguinte(item, caminho: str):
    irmao = item.find_next_sibling()
    return irmao if irmao is not None and irmao.name == caminho[2:].strip() else None


def _campo_html(item, caminho: str, base: str) -> Optional[str]:
    if caminho.startswith("+ "):   # "+ p" -> o elemento logo depois do item (título num bloco, resumo no seguinte)
        irmao = _seguinte(item, caminho)
        return " ".join(irmao.get_text(" ").split()) if irmao else None
    if caminho.endswith(":"):   # "Situação:" -> o que vem depois do rótulo, no menor trecho que começa por ele
        textos = [" ".join(e.get_text(" ").split()) for e in item.find_all(True)]
        com_rotulo = [t for t in textos if t.startswith(caminho) and t != caminho]
        return min(com_rotulo, key=len)[len(caminho):].strip() if com_rotulo else None
    seletor, _, atributo = caminho.partition("@")
    alvo = item.select_one(seletor) if seletor.strip() not in ("", ".") else item
    if alvo is None:
        return None
    if atributo:
        valor = alvo.get(atributo)
        return urljoin(base, valor) if valor and atributo in ("href", "src") else valor
    return " ".join(alvo.get_text(" ").split())


def _texto_do_item(item, campos: Dict[str, str]) -> str:
    """O recorte que prova o registro; inclui o elemento seguinte quando algum campo sai dele."""
    irmaos = [x for x in (_seguinte(item, c) for c in sorted({c for c in campos.values() if c.startswith("+ ")})) if x is not None]
    return " ".join(" ".join(x.get_text(" ").split()) for x in [item, *irmaos])


def _html_lista(captura: dict, url_fonte: str, acessador, hoje: Optional[date] = None) -> Captura:
    """Resultados de uma página HTML. Sem itens, só vale como "não há" se a página disser isso (sem_resultado)."""
    from bs4 import BeautifulSoup
    from motor_regras import data as ler_data
    pag, saida = captura.get("pagina") or {}, Captura()
    parar, formulario = pag.get("parar_antes_de"), captura.get("metodo") == "POST"
    recortes = _recortes(captura)
    for endereco in dict.fromkeys([captura.get("url") or url_fonte, *(captura.get("mais_urls") or [])]):
        url, params_url = _url_e_parametros(endereco)
        params, corpo = {**params_url, **(captura.get("parametros") or {})}, dict(captura.get("corpo") or {})
        alvo = corpo if pag.get("onde") == "corpo" else params
        numero_pagina, anterior, fim = pag.get("inicio", 1), None, False
        for _ in range(pag.get("max_paginas", MAX_PAGINAS_PADRAO) if pag else 1):
            if pag:
                alvo[pag["campo"]] = numero_pagina
            r = (acessador.post_formulario(url, corpo, params=params or None, metodo_acesso="regra_html") if formulario
                 else acessador.get(url, params=params or None, metodo_acesso="regra_html"))
            arvore = BeautifulSoup(r.corpo, "html.parser")
            itens = arvore.select(captura["item"])
            saida.paginas += 1
            if captura["sem_resultado"].casefold() in " ".join(arvore.get_text(" ").split()).casefold():
                fim = True
                break
            if not itens:
                # Página curta é recado do site ("Pesquisa de fonte não autorizada."), não lista com outro formato.
                recado = " ".join(arvore.get_text(" ").split())
                motivo = f"a fonte respondeu: {recado}" if 0 < len(recado) <= 200 else "o formato da fonte mudou?"
                raise ErroAdaptador(f"nenhum item em {captura['item']!r} na página {url}: {motivo}")
            doc, lidos = r.registro.get("url_requisitada") or url, []
            for i in itens:
                campos = _recortar({n: _campo_html(i, c, r.url_final or url) for n, c in captura["campos"].items()}, recortes)
                lidos.append(Registro(campos, doc, r.registro["hash"], _texto_do_item(i, captura["campos"])))
            if all(v in (None, "") for x in lidos for v in x.campos.values()):
                raise ErroAdaptador(f"os itens de {url} vieram sem nenhum dos campos: o formato da fonte mudou?")
            trechos = [str(i) for i in itens]
            if trechos == anterior:   # há busca que, passada a última página, devolve a mesma
                fim = True
                break
            saida.registros += lidos
            anterior = trechos
            if not pag:
                fim = True
                break
            if parar:
                datas = [d for d in (ler_data(x.campos.get(parar["campo"])) for x in lidos) if d]
                if datas and max(datas) < (hoje or date.today()) - timedelta(days=parar["dias"]):   # lista do mais novo para o mais antigo
                    fim = True
                    break
            numero_pagina += pag.get("passo", 1)
        if not fim:
            saida.completa = False
            saida.avisos.append(f"leitura de {url} parou no limite de páginas; pode haver mais registros na fonte")
    return saida


_GENERICOS = {"json-listagem": _listagem_expandida, "html-lista": _html_lista, "ckan-datastore": _ckan, "csv-tabela": _csv, "almg-diario": _almg_diario,
              "diario-executivo-mg": _diario_executivo_mg}


def capturar(adaptador: str, captura: dict, url_fonte: str, acessador: Optional[Any], hoje: Optional[date] = None) -> Captura:
    if adaptador not in _GENERICOS:
        raise ErroAdaptador(f"{adaptador!r} não é um adaptador genérico (aceitos: {sorted(_GENERICOS)})")
    datas = {k: com_datas(captura[k], hoje or date.today()) for k in ("url", "mais_urls", "parametros", "corpo", "expandir") if captura.get(k)}
    if adaptador in ("almg-diario", "html-lista", "diario-executivo-mg"):
        return _GENERICOS[adaptador]({**captura, **datas}, url_fonte, acessador, hoje)
    return _GENERICOS[adaptador]({**captura, **datas}, url_fonte, acessador)
