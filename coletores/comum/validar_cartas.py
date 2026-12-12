"""Validação BLOQUEANTE das cartas antes da coleta.

Roda antes de qualquer coletor (workflow agendado). Se encontrar UM problema, sai com código 1 e a rodada
não coleta nada. Não acessa rede, banco nem Supabase; não chama IA.

O que confere:
  1. Estrutura: as cartas obrigatórias existem, são JSON válido, têm os metadados e o tema certo.
  2. Execução: a seção `execucao` de cada carta de tema (módulo, ativa, dias, tempo, parâmetros aceitos).
  2b. Conteúdo: listas de termos não vazias e sem repetição, pesos/limiares com tipo e faixa coerentes,
     faixas de pontos sem buraco nem sobreposição.
  3. Paridade: enquanto os coletores ainda leem as constantes do código (etapa 1 das cartas), a carta
     precisa dizer exatamente o mesmo que o código (reusa coletores/comum/test_carta_paridade.py).

Cartas editoriais (cartas/mineraminas, 7 cartas): validadas só com --editoriais. A validação padrão,
que roda antes da coleta, não olha essa pasta; por isso uma carta editorial com erro nunca bloqueia a rodada.

Uso (a partir da raiz do repositório):
    python coletores/comum/validar_cartas.py              # valida cartas/base
    python coletores/comum/validar_cartas.py --dir OUTRA   # valida outra pasta (testes)
    python coletores/comum/validar_cartas.py --editoriais  # valida cartas/mineraminas
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import unicodedata
import unittest
from typing import List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from registro_modulos import erros_execucao  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
DIR_PADRAO = os.path.join(RAIZ, "cartas", "base")

SCHEMA = "radar-carta/1"
MODULOS_CONHECIDOS = {"M6", "M8", "M9A"}
CARTAS_OBRIGATORIAS = {
    "acidentes-ambientais": {"M8"},
    "direitos-minerarios": {"M9A"},
    "outorgas-agua": {"M6"},
    "descoberta": {"M6", "M8", "M9A"},
}
STATUS_VALIDOS = {"rascunho", "vigente"}
_RE_VERSAO = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")
# Chaves cujo valor é lista de termos (strings) — precisam ser não vazias e sem repetição.
_PREFIXOS_TERMOS = ("termos_", "municipios_", "negacoes", "empresas_", "minerais_", "sufixos_", "cnaes_",
                    "vinculos_", "alegacoes", "riscos", "pedidos", "decisoes_", "atos_")


def _norm(s: str) -> str:
    # Só caixa e espaços: as variantes com e sem acento ("minério"/"minerio") são intencionais no código.
    return unicodedata.normalize("NFC", s.strip().lower())


def _lista_de_termos(caminho: str, valor, erros: List[str]) -> None:
    if not isinstance(valor, list) or not valor:
        erros.append(f"{caminho}: precisa ser uma lista com pelo menos um termo")
        return
    vistos = {}
    for i, t in enumerate(valor):
        if not isinstance(t, str) or not t.strip():
            erros.append(f"{caminho}[{i}]: termo vazio ou que não é texto ({t!r})")
            continue
        n = _norm(t)
        if n in vistos:
            erros.append(f"{caminho}: termo repetido {t!r} (igual a {vistos[n]!r})")
        vistos[n] = t


def _conteudo(caminho: str, valor, erros: List[str]) -> None:
    """Regras de conteúdo, aplicadas recursivamente pelo nome da chave."""
    chave = caminho.rsplit(".", 1)[-1]
    if isinstance(valor, dict):
        if chave in ("portas_texto", "portas_estruturadas", "semantica") or chave.startswith("pesos") or chave.startswith("redutores") or chave == "maximos_pontos":
            if not valor:
                erros.append(f"{caminho}: bloco vazio")
        for k, v in valor.items():
            sub = f"{caminho}.{k}"
            if chave.startswith("pesos") or chave == "maximos_pontos":
                if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                    erros.append(f"{sub}: peso precisa ser inteiro positivo (está {v!r})")
            elif chave.startswith("redutores"):
                if isinstance(v, bool) or not isinstance(v, int) or v >= 0:
                    erros.append(f"{sub}: redutor precisa ser inteiro negativo (está {v!r})")
            elif chave in ("portas_texto", "portas_estruturadas", "semantica") and isinstance(v, list):
                _lista_de_termos(sub, v, erros)
            else:
                _conteudo(sub, v, erros)
        return
    if chave.startswith(_PREFIXOS_TERMOS) and isinstance(valor, list) and all(isinstance(x, str) for x in valor):
        _lista_de_termos(caminho, valor, erros)
    elif chave.startswith("limiar_"):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not 0 < valor <= 1:
            erros.append(f"{caminho}: limiar precisa estar entre 0 e 1 (está {valor!r})")
    elif chave.startswith(("janela_", "max_", "teto_")):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)) or valor <= 0:
            erros.append(f"{caminho}: precisa ser número positivo (está {valor!r})")
    elif chave == "faixas_pontos":
        _faixas(caminho, valor, erros)


def _faixas(caminho: str, faixas, erros: List[str]) -> None:
    """[[min, max, 'A'], ...] de cima para baixo, cobrindo 0..100 sem buraco nem sobreposição."""
    try:
        ordenadas = sorted(((int(a), int(b), str(f)) for a, b, f in faixas), key=lambda x: x[0])
    except (TypeError, ValueError):
        erros.append(f"{caminho}: cada faixa precisa ser [mínimo, máximo, letra]")
        return
    esperado = 0
    for a, b, f in ordenadas:
        if a != esperado or b < a:
            erros.append(f"{caminho}: faixa {f} ({a}-{b}) deixa buraco ou sobrepõe a anterior")
        esperado = b + 1
    if ordenadas and ordenadas[-1][1] != 100:
        erros.append(f"{caminho}: as faixas precisam terminar em 100")


def validar_estrutura(diretorio: str) -> List[str]:
    erros: List[str] = []
    if not os.path.isdir(diretorio):
        return [f"pasta de cartas não encontrada: {diretorio}"]
    for tema, modulos in sorted(CARTAS_OBRIGATORIAS.items()):
        arq = os.path.join(diretorio, f"{tema}.json")
        if not os.path.isfile(arq):
            erros.append(f"{tema}: carta obrigatória ausente ({arq})")
            continue
        try:
            with open(arq, encoding="utf-8") as f:
                carta = json.load(f)
        except (ValueError, UnicodeDecodeError) as e:
            erros.append(f"{tema}: JSON inválido ({e})")
            continue
        if not isinstance(carta, dict):
            erros.append(f"{tema}: a carta precisa ser um objeto JSON")
            continue
        for campo in ("schema", "tipo", "tema", "versao", "status", "alimenta_modulos"):
            if campo not in carta:
                erros.append(f"{tema}: falta o campo {campo}")
        if carta.get("schema") != SCHEMA:
            erros.append(f"{tema}: schema {carta.get('schema')!r} (esperado {SCHEMA!r})")
        if carta.get("tema") != tema:
            erros.append(f"{tema}: campo tema {carta.get('tema')!r} não bate com o nome do arquivo")
        if carta.get("status") not in STATUS_VALIDOS:
            erros.append(f"{tema}: status {carta.get('status')!r} (aceitos: {sorted(STATUS_VALIDOS)})")
        if not isinstance(carta.get("versao"), str) or not _RE_VERSAO.match(carta.get("versao") or ""):
            erros.append(f"{tema}: versao {carta.get('versao')!r} inválida")
        alimenta = set(carta.get("alimenta_modulos") or [])
        if alimenta != modulos:
            erros.append(f"{tema}: alimenta_modulos {sorted(alimenta)} (esperado {sorted(modulos)})")
        if "modulos" in carta:
            blocos = set(carta["modulos"]) if isinstance(carta["modulos"], dict) else set()
            if blocos != alimenta or not blocos <= MODULOS_CONHECIDOS:
                erros.append(f"{tema}: blocos de módulo {sorted(blocos)} não batem com alimenta_modulos")
            for mod, bloco in (carta["modulos"] or {}).items():
                _conteudo(f"{tema}.modulos.{mod}", bloco, erros)
        elif "filtro" in carta:
            _conteudo(f"{tema}.filtro", carta["filtro"], erros)
        else:
            erros.append(f"{tema}: carta sem 'modulos' nem 'filtro'")
        # Seção `execucao`: cartas de um módulo só acionam o coletor único; o filtro de descoberta não roda sozinho.
        if len(modulos) == 1:
            erros.extend(erros_execucao(tema, carta))
        elif "execucao" in carta:
            erros.append(f"{tema}: carta de vários módulos não aciona coleta (remova execucao)")
        checklist = [b.get("checklist", {}) for b in (carta.get("modulos") or {}).values() if isinstance(b, dict)]
        for c in checklist:
            alta, media = c.get("limiar_grau_alta"), c.get("limiar_grau_media")
            if isinstance(alta, (int, float)) and isinstance(media, (int, float)) and not alta > media:
                erros.append(f"{tema}: limiar_grau_alta ({alta}) precisa ser maior que limiar_grau_media ({media})")
    return erros


def validar_paridade(diretorio: str) -> List[str]:
    """Carta == código, reusando os testes de paridade da etapa 1 apontados para `diretorio`."""
    sys.path.insert(0, AQUI)
    try:
        import test_carta_paridade as tcp
    finally:
        sys.path.remove(AQUI)
    original = tcp.DIR_CARTAS
    tcp.DIR_CARTAS = diretorio
    try:
        suite = unittest.defaultTestLoader.loadTestsFromModule(tcp)
        saida = io.StringIO()
        resultado = unittest.TextTestRunner(stream=saida, verbosity=0).run(suite)
    finally:
        tcp.DIR_CARTAS = original
    erros = []
    for teste, tb in resultado.failures + resultado.errors:
        ultima = [l for l in tb.strip().splitlines() if l.strip()][-1]
        erros.append(f"paridade ({teste._testMethodName}): {ultima}")
    return erros


def validar(diretorio: str = DIR_PADRAO) -> List[str]:
    erros = validar_estrutura(diretorio)
    if erros:  # sem estrutura válida a paridade só repetiria os mesmos erros
        return erros
    return validar_paridade(diretorio)


# ---------------------------------------------------------------------------------------------------------
# Cartas editoriais da Mineraminas (etapa 1 das 7 cartas). Não são lidas por nenhum coletor.
# ---------------------------------------------------------------------------------------------------------
DIR_EDITORIAIS = os.path.join(RAIZ, "cartas", "mineraminas")
SCHEMA_EDITORIAL = "radar-carta-editorial/1"
CARTAS_EDITORIAIS = {
    1: "descoberta",
    2: "emergencias-geotecnia",
    3: "direitos-regulacao",
    4: "licenciamento-agua",
    5: "fiscalizacao-justica",
    6: "mercado-arrecadacao",
    7: "territorio-patrimonio",
}
# Módulos que já coletam ou estão planejados (rota cadastrada ou previstos nas cartas). "-" = fonte sem módulo.
MODULOS_EDITORIAIS = {"M3", "M6", "M7", "M8", "M9A", "M9B", "-"}
_DESTINOS = set(range(2, 8))


def _carta_destino(caminho: str, valor, propria: int, erros: List[str]) -> None:
    if isinstance(valor, bool) or not isinstance(valor, int) or valor not in _DESTINOS:
        erros.append(f"{caminho}: destino precisa ser uma carta de 2 a 7 (está {valor!r})")
    elif valor == propria:
        erros.append(f"{caminho}: não pode mandar para a própria carta {propria}")


def validar_editoriais(diretorio: str = DIR_EDITORIAIS) -> List[str]:
    """Estrutura, destinos de roteamento e fontes aprovadas dentro dos hosts oficiais (rotas.py)."""
    sys.path.insert(0, AQUI)
    try:
        import rotas
    finally:
        sys.path.remove(AQUI)
    erros: List[str] = []
    if not os.path.isdir(diretorio):
        return [f"pasta de cartas editoriais não encontrada: {diretorio}"]
    esperados = {f"carta-{n}-{t}.json" for n, t in CARTAS_EDITORIAIS.items()}
    for extra in sorted(set(f for f in os.listdir(diretorio) if f.endswith(".json")) - esperados):
        erros.append(f"{extra}: arquivo fora das 7 cartas previstas")
    for n, tema in sorted(CARTAS_EDITORIAIS.items()):
        nome = f"carta-{n}-{tema}"
        arq = os.path.join(diretorio, f"{nome}.json")
        if not os.path.isfile(arq):
            erros.append(f"{nome}: carta editorial ausente")
            continue
        try:
            with open(arq, encoding="utf-8") as f:
                carta = json.load(f)
        except (ValueError, UnicodeDecodeError) as e:
            erros.append(f"{nome}: JSON inválido ({e})")
            continue
        if not isinstance(carta, dict):
            erros.append(f"{nome}: a carta precisa ser um objeto JSON")
            continue
        for campo in ("schema", "tipo", "empresa", "numero", "tema", "titulo", "versao", "status",
                      "alimentada_por", "fontes_aprovadas", "fontes_pendentes"):
            if campo not in carta:
                erros.append(f"{nome}: falta o campo {campo}")
        if carta.get("schema") != SCHEMA_EDITORIAL:
            erros.append(f"{nome}: schema {carta.get('schema')!r} (esperado {SCHEMA_EDITORIAL!r})")
        if carta.get("numero") != n or carta.get("tema") != tema:
            erros.append(f"{nome}: numero/tema ({carta.get('numero')!r}, {carta.get('tema')!r}) não batem com o nome do arquivo")
        if carta.get("status") not in STATUS_VALIDOS:
            erros.append(f"{nome}: status {carta.get('status')!r} (aceitos: {sorted(STATUS_VALIDOS)})")
        if not isinstance(carta.get("versao"), str) or not _RE_VERSAO.match(carta.get("versao") or ""):
            erros.append(f"{nome}: versao {carta.get('versao')!r} inválida")
        alim = carta.get("alimentada_por") or {}
        for grupo in ("coletando", "planejados"):
            mods = alim.get(grupo) if isinstance(alim, dict) else None
            if not isinstance(mods, list) or not set(mods) <= MODULOS_EDITORIAIS - {"-"}:
                erros.append(f"{nome}: alimentada_por.{grupo} precisa listar módulos conhecidos (está {mods!r})")
        for i, fonte in enumerate(carta.get("fontes_aprovadas") or []):
            url = fonte.get("url") if isinstance(fonte, dict) else None
            ok, motivo = rotas.url_permitida(url or "")
            if not ok:
                erros.append(f"{nome}: fontes_aprovadas[{i}] fora dos hosts oficiais ({motivo})")
            if not isinstance(fonte, dict) or fonte.get("modulo") not in MODULOS_EDITORIAIS:
                erros.append(f"{nome}: fontes_aprovadas[{i}] com módulo desconhecido")
        for i, fonte in enumerate(carta.get("fontes_pendentes") or []):
            if not isinstance(fonte, dict) or not fonte.get("nome") or not fonte.get("motivo"):
                erros.append(f"{nome}: fontes_pendentes[{i}] precisa de nome e motivo")
        for i, item in enumerate(carta.get("nao_entra") or []):
            _carta_destino(f"{nome}.nao_entra[{i}].vai_para", (item or {}).get("vai_para"), n, erros)
        if n == 1:
            rot = carta.get("roteamento") or {}
            regras = rot.get("regras") or []
            if not regras:
                erros.append(f"{nome}: carta de descoberta sem regras de roteamento")
            ordens = [r.get("ordem") for r in regras]
            if ordens != list(range(1, len(regras) + 1)):
                erros.append(f"{nome}: ordens do roteamento precisam ser 1, 2, 3... (estão {ordens})")
            for i, r in enumerate(regras):
                _carta_destino(f"{nome}.roteamento.regras[{i}].carta", r.get("carta"), 1, erros)
            faltam = _DESTINOS - {r.get("carta") for r in regras}
            if faltam:
                erros.append(f"{nome}: nenhuma regra leva às cartas {sorted(faltam)}")
            casos = rot.get("casos_referencia") or []
            if not casos:
                erros.append(f"{nome}: roteamento sem casos de referência")
            for i, caso in enumerate(casos):
                _carta_destino(f"{nome}.roteamento.casos_referencia[{i}].carta_esperada",
                               caso.get("carta_esperada"), 1, erros)
    return erros


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Valida as cartas antes da coleta (bloqueante).")
    ap.add_argument("--dir", default=None, help="pasta das cartas (padrão: cartas/base ou cartas/mineraminas)")
    ap.add_argument("--editoriais", action="store_true",
                    help="valida as 7 cartas editoriais da Mineraminas (não roda antes da coleta)")
    args = ap.parse_args(argv)
    if args.editoriais:
        pasta = args.dir or DIR_EDITORIAIS
        erros = validar_editoriais(pasta)
        if erros:
            print(f"[cartas editoriais] COM PROBLEMAS: {len(erros)}. A coleta não é afetada.")
            for e in erros:
                print(f"  - {e}")
            return 1
        print(f"[cartas editoriais] OK: {len(CARTAS_EDITORIAIS)} cartas válidas ({pasta}).")
        return 0
    args.dir = args.dir or DIR_PADRAO
    erros = validar(args.dir)
    if erros:
        print(f"[cartas] BLOQUEADO: {len(erros)} problema(s). Nenhum coletor vai rodar.")
        for e in erros:
            print(f"  - {e}")
        return 1
    print(f"[cartas] OK: {len(CARTAS_OBRIGATORIAS)} cartas válidas e iguais ao código ({args.dir}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
