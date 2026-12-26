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

Uso (a partir da raiz do repositório):
    python coletores/comum/validar_cartas.py              # valida cartas/base
    python coletores/comum/validar_cartas.py --dir OUTRA   # valida outra pasta (testes)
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
MODULOS_CONHECIDOS = {"M6", "M7", "M8", "M9A"}
CARTAS_OBRIGATORIAS = {
    "acidentes-ambientais": {"M8"},
    "direitos-minerarios": {"M9A"},
    "outorgas-agua": {"M6"},
    "pautas-copam": {"M7"},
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


def validar_estrutura(diretorio: str, temas=None) -> List[str]:
    """`temas`: confere só essas cartas (rodada por regra); padrão = todas as obrigatórias."""
    erros: List[str] = []
    if not os.path.isdir(diretorio):
        return [f"pasta de cartas não encontrada: {diretorio}"]
    for tema, modulos in sorted(CARTAS_OBRIGATORIAS.items()):
        if temas is not None and tema not in temas:
            continue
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Valida as cartas antes da coleta (bloqueante).")
    ap.add_argument("--dir", default=DIR_PADRAO, help="pasta das cartas (padrão: cartas/base)")
    args = ap.parse_args(argv)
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
