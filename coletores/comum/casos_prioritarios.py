"""Casos que a editora pediu para acompanhar de perto: qualquer novidade oficial vira um fato em apuração, no topo da fila.

O que acompanhar está em cartas/ajustes/casos-prioritarios.json (`ativo` liga e desliga). Lê quatro consultas públicas: último
ato de cada processo na ANM (SIGMINE), audiências públicas e decisões de licença na Semad, e pautas e decisões da CMI/Copam.
Compara com `ja_conhecido` (retrato do dia do preparo) e com o que o próprio acompanhamento já gravou. Só insere: não toca em
fato, nota ou status existente, não dá nota, não usa IA e não publica.
Além dos casos, `vigias` procura os próximos: licenciamento minerário grande, item do Copam com barragem e decisão do Tribunal de
Contas. O que vigia acha entra como "A apurar", na ordem normal da fila. Tribunal e assessoria técnica são leitura complementar: se
o site recusar o acesso, a rodada para ali, avisa e segue; barreira não é contornada.
O SIGMINE mostra só o último ato do processo: dois atos entre uma leitura e outra aparecem como um. A coleta diária da ANM lê todos.

    python casos_prioritarios.py --simular    lê as fontes e diz o que entraria, sem banco (vale mesmo desligado)
    python casos_prioritarios.py --retrato    imprime o `ja_conhecido` de hoje
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Dict, List, Optional
from urllib.parse import urlencode, urljoin
from xml.etree import ElementTree

from bs4 import BeautifulSoup

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import acesso  # noqa: E402
import cartas_config  # noqa: E402
import novidades  # noqa: E402
from dados_pessoais import sem_cpf  # noqa: E402

ARQUIVO = os.path.join(cartas_config.DIR_AJUSTES, "casos-prioritarios.json")
MODULO, CAMPO = "ACOMPANHAMENTO_casos_prioritarios", "novidade_caso_prioritario"
MARCA = "Caso prioritário"      # o painel reconhece "Caso prioritário N:" e põe o fato no topo da fila
SIGMINE = "https://geo.anm.gov.br/arcgis/rest/services/SIGMINE/dados_anm/MapServer/0/query"
SEMAD = "https://sistemas.meioambiente.mg.gov.br/licenciamento/site/"
ORGAO = {"anm": "ANM", "audiencia": "Semad", "licenca": "Semad", "copam": "Copam", "tce": "TCE-MG", "assessoria": "Nacab"}
RETRATO = os.path.join(cartas_config.DIR_AJUSTES, "casos-prioritarios-retrato.json")
TCE, NACAB = "https://tce.mg.gov.br/Noticia/", "https://nacab.org.br/feed/"
HOSTS_COMPLEMENTARES = ("tce.mg.gov.br", "nacab.org.br")


class FonteMudou(RuntimeError):
    """A consulta respondeu, mas sem o que sempre traz: falhar é melhor que dizer que não há novidade."""


@dataclass(frozen=True)
class Achado:
    caso: str
    fonte: str
    processo: str
    fato: str                      # frase com o dado literal da fonte; é o que se compara
    url: str
    data: Optional[str] = None
    quem: Optional[str] = None     # só nos vigias: nos casos, empresa e município vêm da configuração
    onde: Optional[str] = None
    grupo: str = ""                # o mesmo ato em vários processos no mesmo dia vira um fato só

    @property
    def chave(self) -> str:
        return f"{self.fonte}|{self.processo}|{self.fato}"


def _proc(p: str) -> str:
    """02335/2024/___/____, 2335/2024 e 832.301/2007 em formas comparáveis."""
    m = re.match(r"\s*([\d.]+)/(\d{4})", p or "")
    return f"{m[1].replace('.', '').lstrip('0')}/{m[2]}" if m else (p or "").strip()


def _iso(br: str) -> Optional[str]:
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", br or "")
    return f"{m[3]}-{m[2]}-{m[1]}" if m else None


def carregar(caminho: str = ARQUIVO, retrato: str = RETRATO) -> dict:
    with open(caminho, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(retrato, encoding="utf-8") as f:
        return {**cfg, "ja_conhecido": json.load(f)["ja_conhecido"]}


def acompanhados(cfg: dict) -> List[dict]:
    """Casos e vigias ligados, casos primeiro: o que é de um caso nunca cai no vigia."""
    return sorted((c for c in cfg["casos"] if c["ativo"]), key=lambda c: c["ordem"]) + [v for v in cfg.get("vigias", []) if v["ativo"]]


def _tabela(html: str) -> List[tuple]:
    return [([re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tr.find_all("td")],
             next((a["href"] for a in tr.find_all("a", href=True) if "view-" in a["href"]), None))
            for tr in BeautifulSoup(html, "html.parser").select("tr[data-key]")]


def ler_anm(casos: List[dict], ler: Callable) -> List[Achado]:
    saida = []
    for c in casos:
        pedidos = {_proc(p): p for p in (c.get("anm") or {}).get("processos", [])}
        if not pedidos:
            continue
        lista = ",".join(f"'{p}'" for p in sorted(pedidos))
        consulta = {"where": f"PROCESSO IN ({lista})", "outFields": "PROCESSO,FASE,NOME,ULT_EVENTO", "returnGeometry": "false"}
        dados = json.loads(ler(SIGMINE, {**consulta, "f": "json"}))
        vistos = {}
        for x in dados.get("features") or []:
            a = x["attributes"]
            vistos[_proc(a["PROCESSO"])] = a       # um processo pode ter mais de um polígono
        faltam = sorted(set(pedidos) - set(vistos))
        if faltam:
            raise FonteMudou(f"ANM não devolveu {len(faltam)} processo(s) acompanhado(s): {', '.join(faltam)}")
        for p, a in sorted(vistos.items()):
            ato = re.sub(r"^\d+ - ", "", a["ULT_EVENTO"] or "")
            fato = f"{ato}. Fase: {a['FASE']}. Titular: {a['NOME']}"
            saida.append(Achado(c["id"], "anm", pedidos[p], fato, SIGMINE + "?" + urlencode({**consulta, "f": "html"}), _iso(ato), grupo=fato))
    return saida


def _caso_semad(casos: List[dict], processo: str, classe: str) -> Optional[str]:
    for c in casos:
        if processo in [_proc(p) for p in (c.get("semad") or {}).get("processos", [])]:
            return c["id"]
    return next((c["id"] for c in casos if (c.get("semad") or {}).get("demais") and classe in c["semad"]["classes"]), None)


def ler_semad(casos: List[dict], ler: Callable, qual: str) -> List[Achado]:
    pagina, busca, n = {"audiencia": ("consulta-audiencia", "AudienciaSearch[cnpj_cpf]", 9), "licenca": ("consulta-licenca", "LicencaSearch[cnpj]", 13)}[qual]
    saida = []
    for cnpj in sorted({c["semad"]["cnpj"] for c in casos if c.get("semad")}):
        linhas = _tabela(ler(SEMAD + pagina, {busca: cnpj, "sort": "-data" if qual == "licenca" else "-data_publicacao"}))
        if not linhas or any(len(t) < n for t, _ in linhas):
            raise FonteMudou(f"a consulta da Semad ({pagina}) veio vazia ou em outro formato")
        for t, link in linhas:
            if not (t[2].startswith(cnpj) or re.match(re.escape(cnpj[:2]) + r"\.\*", t[2]) or t[3].startswith(cnpj[:2] + ".*")):
                raise FonteMudou(f"a consulta da Semad ({pagina}) não filtrou pelo CNPJ")
            if qual == "audiencia":
                proc, classe, data = _proc(t[3]), t[6], None
                fato = f"Audiência pública do licenciamento: {t[7]}. Prazo para pedir audiência: {t[8]}. Atividade {t[4]}, {t[6]}"
            else:
                proc, classe, data = _proc(t[4] if "/" in t[4] else t[5]), t[7], _iso(t[11])
                fato = f"Decisão da licença: {t[12]}, publicada em {t[11]}. {t[6]}, {t[7]}. {t[8]}"
            caso, vigia = _caso_semad(casos, proc, classe), {}
            if caso:
                saida.append(Achado(caso, qual, proc, fato, urljoin(SEMAD, link) if link else SEMAD + pagina, data, grupo=proc + fato, **vigia))
    return saida


def _termo(termos: List[str], texto: str) -> bool:
    """Termo no começo de palavra: "minera" acha mineração e não acha "conglomerado"."""
    return any(re.search(r"(?<!\w)" + re.escape(x), texto.casefold()) for x in termos)


def ler_vigia_semad(v: dict, casos: List[dict], ler: Callable, qual: str, hoje: date) -> List[Achado]:
    """Audiências e decisões de licença da mineração nas classes do vigia, de qualquer empresa."""
    pagina, prefixo, n = {"audiencia": ("consulta-audiencia", "AudienciaSearch", 9), "licenca": ("consulta-licenca", "LicencaSearch", 13)}[qual]
    saida: Dict[str, Achado] = {}
    for classe in v["semad_grandes"]["classes"]:
        filtros = [{"AudienciaSearch[atividades]": "A-0"}] if qual == "audiencia" else [
            {"LicencaSearch[atividade_id]": "A-0", "LicencaSearch[ano]": str(a)} for a in {hoje.year, (hoje - timedelta(days=45)).year}]
        for filtro in filtros:
            for p in range(1, 31):
                html = ler(SEMAD + pagina, {f"{prefixo}[classe]": classe, **filtro, "sort": "-data" if qual == "licenca" else "-data_publicacao", "page": p})
                m = re.search(r"A exibir\s*\D*([\d.,]+)-([\d.,]+)\D+([\d.,]+)\s*it", BeautifulSoup(html, "html.parser").get_text(" ", strip=True))
                linhas = _tabela(html)
                if not linhas and "Não foram encontrados resultados" in html and qual == "licenca":
                    break                       # em janeiro ainda não há decisão do ano
                if not m or not linhas or any(len(t) < n or t[6 if qual == "audiencia" else 7] != classe for t, _ in linhas):
                    raise FonteMudou(f"a consulta da Semad ({pagina}, {classe}) veio vazia, sem filtro ou em outro formato")
                for t, link in linhas:
                    if qual == "audiencia":
                        proc, quando = _proc(t[3]), _iso(t[5])
                        if (quando or "") < v["semad_grandes"]["publicadas_desde"]:
                            continue
                        fato, quem, onde, data = f"Audiência pública do licenciamento: {t[7]}. Prazo para pedir audiência: {t[8]}. Atividade {t[4]}, {t[6]}", t[1], None, None
                    else:
                        proc, quem, onde, data = _proc(t[4] if "/" in t[4] else t[5]), None, t[1], _iso(t[11])
                        fato = f"Decisão da licença: {t[12]}, publicada em {t[11]}. {t[6]}, {t[7]}. {t[8]}"
                    if _caso_semad(casos, proc, ""):
                        continue
                    a = Achado(v["id"], qual, proc, fato, urljoin(SEMAD, link) if link else SEMAD + pagina, data, quem, onde, proc + fato)
                    saida[a.chave] = a
                num = lambda x: int(re.sub(r"\D", "", x))
                if p * 20 >= num(m[3]):
                    break
    return list(saida.values())


def completar_audiencia(a: Achado, ler: Callable) -> Achado:
    """A lista de audiências não traz o município; a página do pedido traz."""
    if a.fonte != "audiencia" or a.onde:
        return a
    texto = BeautifulSoup(ler(a.url, None), "html.parser").get_text("|", strip=True)
    m = re.search(r"Município\(s\) do Empreendimento\|+([^|]+)", texto)
    return replace(a, onde=m[1].strip()) if m else a


def _de_quem(texto: str, casos: List[dict], v: dict, chave: str) -> Optional[str]:
    """Caso prioritário citado no texto; senão o vigia, se os termos dele aparecem."""
    for c in casos:
        if (t := (c.get(chave) or {}).get("todos_os_termos")) and all(x in texto.casefold() for x in t):
            return c["id"]
    return v["id"] if v.get(chave) and _termo(v[chave]["termos"], texto) else None


def ler_tce(v: dict, casos: List[dict], ler: Callable) -> List[Achado]:
    pagina = BeautifulSoup(ler(TCE, {"cod_secao": "1IQX", "tipo": "1", "cod_secao_menu": "5K", "paginacao": 1}), "html.parser")
    datas = pagina.select("span.data-noticia-internas")
    if not datas:
        raise FonteMudou("a página de notícias do TCE-MG veio sem notícias")
    saida = []
    for sp in datas:
        link = sp.parent.find("a", href=True)
        quando = _iso(sp.get_text())
        if not link or not quando or quando < v["tce"]["desde"]:
            continue
        titulo = link.get_text(" ", strip=True)
        texto = " ".join(x.get_text(" ", strip=True) for x in pagina.find_all("a", href=link["href"]))
        caso = _de_quem(texto, casos, v, "tce")
        if caso:
            saida.append(Achado(caso, "tce", "", f"TCE-MG: {titulo}", urljoin(TCE, link["href"]), quando, grupo=link["href"]))
    return saida


def ler_assessoria(casos: List[dict], ler: Callable) -> List[Achado]:
    """Notícias da assessoria técnica dos atingidos: aponta decisão da Justiça ou do Incra; a prova é o documento oficial."""
    raiz = ElementTree.fromstring(ler(NACAB, None).strip().encode())
    itens = raiz.findall("./channel/item")
    if not itens:
        raise FonteMudou("o canal de notícias do Nacab veio vazio")
    saida = []
    for i in itens:
        texto = " ".join(BeautifulSoup(x.text or "", "html.parser").get_text(" ", strip=True) for x in i if x.tag.endswith(("title", "encoded", "description")))
        quando = parsedate_to_datetime(i.findtext("pubDate")).date().isoformat()
        for c in casos:
            r = c.get("assessoria")
            if r and quando >= r["desde"] and all(x in texto.casefold() for x in r["todos_os_termos"]) and _termo(r["e_um_destes"], texto):
                saida.append(Achado(c["id"], "assessoria", "", f"Assessoria dos atingidos noticia: {i.findtext('title')}. Conferir no documento oficial", i.findtext("link"), quando, grupo=i.findtext("link")))
                break
    return saida


def _coletar_copam(acessador):
    sys.path.insert(0, os.path.join(AQUI, "..", "m7_copam"))
    import main as m7
    return m7.coletar(acessador=acessador)


def ler_copam(casos: List[dict], reunioes: List[dict]) -> List[Achado]:
    if not reunioes:
        raise FonteMudou("nenhuma reunião da CMI/Copam na janela de leitura")
    ruins = [r["titulo"] for r in reunioes for p in r.get("pautas") or [] if p.get("leitura") != "ok"]
    if ruins:
        raise FonteMudou(f"pauta que não pôde ser lida: {'; '.join(sorted(set(ruins)))}")
    saida = []
    for r in reunioes:
        for i in r.get("itens_pauta") or []:
            if i.get("vigente") is False:
                continue
            baixo, proc = i["texto"].casefold(), _proc(i.get("processo") or "")
            caso = next((c["id"] for c in casos if proc and proc in [_proc(p) for p in (c.get("copam") or {}).get("processos", [])]), None) \
                or next((c["id"] for c in casos if (t := (c.get("copam") or {}).get("todos_os_termos")) and all(x in baixo for x in t)), None)
            vigia = {}
            if not caso:
                caso = next((c["id"] for c in casos if "copam_termos" in c and _termo(c["copam_termos"], baixo)), None)
                vigia = {"quem": i.get("empresa"), "onde": i.get("municipio")}
            if not caso:
                continue
            base = f"{r['titulo']}, item {i['numero']}"
            saida.append(Achado(caso, "copam", proc, f"Em pauta no Copam: {base}. {i['texto'][:600]}", r["url_view"], r["data_iso"], grupo=f"{r['id_reuniao']}|{i['numero']}|pauta", **vigia))
            if (r.get("decisao") or {}).get("links"):
                saida.append(Achado(caso, "copam", proc, f"Decisão do Copam publicada: {base}. Ler o resultado no documento da reunião", r["url_view"], r["data_iso"], grupo=f"{r['id_reuniao']}|{i['numero']}|decisao", **vigia))
    return saida


def ler_tudo(cfg: dict, acessador, hoje: Optional[date] = None) -> tuple:
    """(achados, falhas, avisos). Uma fonte fora do ar não impede as outras; aviso é falha de leitura complementar."""
    hoje, todos = hoje or date.today(), acompanhados(cfg)
    casos = [c for c in todos if "ordem" in c]
    ler = lambda url, params=None: acessador.get(url, params=params).texto
    leituras = []
    if casos:
        leituras += [("ANM", lambda: ler_anm(casos, ler), True), ("Semad, audiências", lambda: ler_semad(casos, ler, "audiencia"), True),
                     ("Semad, licenças", lambda: ler_semad(casos, ler, "licenca"), True), ("Nacab", lambda: ler_assessoria(casos, ler), False)]
    leituras.append(("Copam", lambda: ler_copam(todos, _coletar_copam(acessador)), True))
    for v in todos:
        if "semad_grandes" in v:
            leituras += [(f"Semad, {q} de classe alta", lambda v=v, q=q: ler_vigia_semad(v, cfg["casos"], ler, q, hoje), True) for q in ("audiencia", "licenca")]
        if "tce" in v and "ordem" not in v:
            leituras.append(("TCE-MG", lambda v=v: ler_tce(v, casos, ler), False))
    achados, falhas, avisos = [], [], []
    for nome, f, essencial in leituras:
        try:
            achados += f()
        except Exception as e:  # noqa: BLE001 - cada fonte falha sozinha
            (falhas if essencial else avisos).append(f"{nome}: {type(e).__name__}: {str(e)[:200]}")
    return achados, falhas, avisos


def agrupar(achados: List[Achado]) -> List[List[Achado]]:
    g: Dict[tuple, List[Achado]] = defaultdict(list)
    for a in achados:
        g[(a.caso, a.fonte, a.grupo)].append(a)
    return [sorted(v, key=lambda a: a.processo) for v in g.values()]


def _impressao(a: Achado) -> str:
    return hashlib.sha256(f"{a.caso}|{a.chave}".encode()).hexdigest()


def ja_gravados(sb, empresa_id: str) -> set:
    vistos: set = set()
    while True:
        lote = (sb.table("evidencias").select("hash_evidencia").eq("empresa_id", empresa_id).eq("campo_sustentado", CAMPO)
                .order("id").range(len(vistos), len(vistos) + 999).execute().data) or []
        vistos |= {x["hash_evidencia"] for x in lote}
        if len(lote) < 1000:
            return vistos


def titulo(caso: dict, grupo: List[Achado]) -> str:
    if "ordem" not in caso:
        a = grupo[0]
        nome = " em ".join(x for x in (a.quem or ("Mineração" if a.onde else None), a.onde) if x)
        return (f"{nome}: " if nome else "")[:200] + re.split(r"\. (?:Prazo|LA[CST]|LP|LO|LI|REV|LOC|Ler)", a.fato)[0][:300]
    curto = re.split(r"\. (?:Fase|Prazo|LA[CST]|Ler)|(?<=\d{4})\. ", grupo[0].fato)[0]
    if grupo[0].fonte == "anm":
        curto = "ANM registra " + curto + (f" em {len(grupo)} processos" if len(grupo) > 1 else f" no processo {grupo[0].processo}")
    return f"{caso['nome']}: {curto}"[:300]


def gravar(sb, caso: dict, grupo: List[Achado], execucao_id: str, empresa_id: str, carteira_id: str) -> str:
    a = grupo[0]
    ident = "caso-" + caso["id"] + "-" + hashlib.sha256("|".join(sorted(_impressao(x) for x in grupo)).encode()).hexdigest()[:16]
    processo = "; ".join(x.processo for x in grupo if x.processo) or caso.get("processo")
    existe = sb.table("events").select("id").eq("empresa_id", empresa_id).eq("id_evento", ident).limit(1).execute().data
    if existe:                      # rodada anterior parou no meio: só completa as provas
        event_id = existe[0]["id"]
    else:
        event_id = sb.table("events").insert({
            "id_evento": ident, "modulo": MODULO, "execucao_criacao_id": execucao_id, "empresa_id": empresa_id, "carteira_id": carteira_id,
            "titulo_fato": titulo(caso, grupo), "empresa": a.quem or caso.get("empresa"), "municipio": a.onde or caso.get("municipio"), "processo": processo,
            "tipo_evento": "novidade_caso_prioritario", "data_evento": a.data, "url_oficial": a.url, "status_editorial": "em_apuracao",
            "revisao_humana": "Pendente", "status_enriquecimento": f"{MARCA} {caso['ordem']}: {caso['contexto']}" if "ordem" in caso else f"A apurar: {caso['contexto']}"}).execute().data[0]["id"]
    texto = "\n".join(sorted({x.fato for x in grupo}))
    marca = hashlib.sha256((ident + texto).encode()).hexdigest()
    doc = sb.table("documentos").select("id").eq("empresa_id", empresa_id).eq("url", a.url).eq("hash_documento", marca).limit(1).execute().data
    doc_id = doc[0]["id"] if doc else sb.table("documentos").insert({
        "event_id": event_id, "url": a.url, "hash_documento": marca, "tipo": "registro_da_fonte", "orgao": ORGAO[a.fonte],
        "status": "processado", "empresa_id": empresa_id}).execute().data[0]["id"]
    tem = {x["hash_evidencia"] for x in sb.table("evidencias").select("hash_evidencia").eq("event_id", event_id).execute().data or []}
    ev_id = None
    for x in grupo:
        if _impressao(x) in tem:
            continue
        ev_id = sb.table("evidencias").insert({
            "event_id": event_id, "documento_id": doc_id, "trecho_literal": sem_cpf(f"Processo {x.processo}: {x.fato}" if x.processo else x.fato)[:2000],
            "campo_sustentado": CAMPO, "hash_evidencia": _impressao(x), "tipo_afirmacao": "fato", "metodo_extracao": "nativo",
            "confianca": None, "empresa_id": empresa_id}).execute().data[0]["id"]
    if a.data and not existe:
        sb.table("timeline_processual").insert({"event_id": event_id, "tipo_marco": "documento", "data_marco": a.data, "trecho_literal": sem_cpf(a.fato)[:2000],
                                                "url_documento": a.url, "evidencia_id": ev_id, "confianca": None, "empresa_id": empresa_id}).execute()
    if not existe:
        for x in grupo:
            novidades.vincular_mesmo_processo(sb, empresa_id, event_id, x.processo, so_o_primeiro=True)
    return event_id


def _carteiras(sb, empresa_id: str, casos: List[dict]) -> Dict[str, str]:
    linhas = sb.table("carteiras").select("id, nome").eq("empresa_id", empresa_id).eq("ativa", True).execute().data or []
    saida = {}
    for c in casos:
        ids = [x["id"] for x in linhas if x["nome"].endswith(c["carteira"])]
        if len(ids) != 1:
            raise RuntimeError(f"{len(ids)} carteiras ativas chamadas {c['carteira']!r}")
        saida[c["id"]] = ids[0]
    return saida


def executar(sb, cfg: dict, empresa_id: str, ambiente: str, achados: List[Achado], falhas: List[str], avisos: List[str] = (),
             completar: Callable = lambda a: a) -> dict:
    casos = {c["id"]: c for c in acompanhados(cfg)}
    carteiras = _carteiras(sb, empresa_id, list(casos.values()))
    agora = datetime.now(timezone.utc)
    execucao = sb.table("execucoes").insert({
        "id_execucao": f"casos-prioritarios-{agora:%Y%m%dT%H%M%S}", "inicio": agora.isoformat(), "ambiente": ambiente, "versao_coletor": "casos-prioritarios-v1",
        "versao_score": {}, "status_final": "parcial", "empresa_id": empresa_id, "carteira_id": next(iter(carteiras.values()))}).execute().data[0]["id"]
    vistos, conhecidos = ja_gravados(sb, empresa_id), set(cfg["ja_conhecido"])
    novos = [a for a in achados if a.chave not in conhecidos and _impressao(a) not in vistos]
    criados = []
    for g in agrupar(novos):
        try:
            criados.append(gravar(sb, casos[g[0].caso], [completar(x) for x in g], execucao, empresa_id, carteiras[g[0].caso]))
        except Exception as e:  # noqa: BLE001 - um fato com erro não segura os outros
            falhas.append(f"gravação em {g[0].caso}: {type(e).__name__}: {str(e)[:200]}")
    totais = {"lidos": len(achados), "novos": len(criados), "erros": len(falhas), "falhas": falhas, "avisos": list(avisos)}
    sb.table("execucoes").update({"fim": datetime.now(timezone.utc).isoformat(), "totais": totais,
                                  "status_final": "concluída" if not falhas else "parcial" if achados else "falha"}).eq("id", execucao).execute()
    return totais


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--simular", action="store_true")
    p.add_argument("--tudo", action="store_true", help="inclui o que está desligado; nunca grava")
    p.add_argument("--retrato", action="store_true")
    a = p.parse_args(argv)
    cfg = carregar()
    if not (cfg["ativo"] and acompanhados(cfg)) and not (a.simular or a.retrato):
        print("Acompanhamento de casos prioritários: desligado.")
        return 0
    if a.tudo:      # só para ver: liga tudo nesta leitura, sem gravar
        a.simular = a.simular or not a.retrato
        cfg = {**cfg, "casos": [{**c, "ativo": True} for c in cfg["casos"]], "vigias": [{**v, "ativo": True} for v in cfg.get("vigias", [])]}
    acessador = acesso.Acessador("M7", hosts_autorizados=HOSTS_COMPLEMENTARES)
    achados, falhas, avisos = ler_tudo(cfg, acessador)
    if a.retrato:
        print(json.dumps(sorted({x.chave for x in achados}), ensure_ascii=False, indent=2))
    elif a.simular:
        nomes = {c["id"]: c for c in acompanhados(cfg)}
        novos = [x for x in achados if x.chave not in set(cfg["ja_conhecido"])]
        print(f"{len(achados)} registros lidos; {len(agrupar(novos))} fato(s) novo(s) entrariam.")
        for g in agrupar(novos):
            print("-", titulo(nomes[g[0].caso], g))
    else:
        from supabase import create_client
        sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
        t = executar(sb, cfg, os.environ["RADAR_EMPRESA_ID"], os.environ.get("AMBIENTE") or "piloto", achados, falhas, avisos,
                     lambda x: completar_audiencia(x, lambda u, _: acessador.get(u).texto))
        print(f"Casos prioritários: {t['lidos']} registros lidos, {t['novos']} fato(s) novo(s), {t['erros']} erro(s).")
    for f in avisos:
        print(f"::warning::{f}")
    for f in falhas:
        print(f"::error::{f}")
    return 1 if falhas else 0


if __name__ == "__main__":
    raise SystemExit(main())
