"""O que o coletor único precisa saber de cada módulo para acionar uma carta.

Aqui fica só a parte técnica (pasta, dependências, testes, como passar cada parâmetro na linha de
comando). A parte editorial (se a carta está ativa, em que dias roda, com quais valores) fica na seção
`execucao` da carta. Não acessa rede nem banco.
"""
from __future__ import annotations

from typing import Dict, List

DIAS_SEMANA = ("seg", "ter", "qua", "qui", "sex", "sab", "dom")  # índice = datetime.weekday()

MODULOS: Dict[str, dict] = {
    "M6": {
        "pasta": "m6_outorgas",
        "pacotes_sistema": ["libreoffice-writer"],
        "testes": ["test_signals.py", "test_scoring.py", "test_regressao_m6.py", "test_coleta_m6.py"],
        # parâmetro da carta -> opção do main.py e tipo aceito
        "parametros": {"limite": ("--limite", int)},
        "chaves": {"reverificar": "--reverificar"},
        "preparar": None,
        "preparar_env": {},
        "argumentos_fixos": [],
    },
    "M7": {
        "pasta": "m7_copam",
        "programa": "gravar.py",   # main.py do M7 só lê; quem grava é o gravar.py
        "pacotes_sistema": [],
        "testes": ["test_discovery.py", "test_extractor.py", "test_main.py", "test_gravacao.py"],
        "parametros": {"reuniao": ("--reuniao", str)},
        "chaves": {},
        "preparar": None,
        "preparar_env": {},
        "argumentos_fixos": ["--gravar"],
    },
    "M8": {
        "pasta": "m8_acidentes",
        "pacotes_sistema": ["tesseract-ocr", "tesseract-ocr-por", "poppler-utils"],
        "testes": ["test_scoring.py", "test_signals.py", "test_checklist_editorial.py",
                   "test_identidade_evento.py", "test_main_run.py", "test_criticidade_m8.py",
                   "test_campos_comunicado.py", "test_triagem_produto.py"],
        "parametros": {
            "limite": ("--limite", int),
            "janela_dias": ("--janela-dias", int),
            "max_requisicoes": ("--max-requisicoes", int),
            "somente_protocolos": ("--somente-protocolos", str),
        },
        "chaves": {"reverificar": "--reverificar", "somente_existentes": "--somente-existentes"},
        "preparar": None,
        "preparar_env": {},
        "argumentos_fixos": [],
    },
    "M9A": {
        "pasta": "m9a_movimentacoes",
        "pacotes_sistema": [],
        "testes": ["test_scoring.py", "test_consolidacao.py", "test_classificacao_scm.py", "test_signals.py",
                   "test_checklist_editorial.py", "test_ingestao_blocos.py", "test_baixar_scm.py",
                   "test_main_run.py", "test_regua_carteira.py", "test_coerencia_score.py"],
        "parametros": {
            "limite_casos": ("--limite-casos", int),
            "limite_ineditos": ("--limite-ineditos", int),
            "offset_casos": ("--offset-casos", int),
            "max_linhas_evento": ("--max-linhas-evento", int),
            "janela_dias": ("--janela-dias", int),
            "piso_criticidade": ("--piso-criticidade", str),
        },
        "chaves": {"somente_existentes": "--somente-existentes"},
        # Baixa e valida os microdados do SCM antes da coleta (mesmo passo do coletor_m9a.yml).
        "preparar": ["python", "baixar_scm.py", "--destino", "../../.scm_dump",
                     "--registro-saida", "../../.scm_dump/registro_download.json"],
        # Cadeia TLS da ANM completada pelo passo de certificado do workflow (verificação continua ligada).
        "preparar_env": {"REQUESTS_CA_BUNDLE": "../../.scm_dump/certs/bundle.pem"},
        "argumentos_fixos": ["--microdados", "../../.scm_dump/microdados",
                             "--registro-download", "../../.scm_dump/registro_download.json"],
    },
}


def erros_execucao(tema: str, carta: dict) -> List[str]:
    """Confere a seção `execucao` de uma carta. Lista vazia = ok."""
    ex = carta.get("execucao")
    if not isinstance(ex, dict):
        return [f"{tema}: falta a seção execucao"]
    erros = []
    mod = ex.get("modulo")
    if mod not in MODULOS:
        return [f"{tema}.execucao.modulo: {mod!r} (aceitos: {sorted(MODULOS)})"]
    if mod not in (carta.get("alimenta_modulos") or []):
        erros.append(f"{tema}.execucao.modulo: {mod} não está em alimenta_modulos")
    if not isinstance(ex.get("ativa"), bool):
        erros.append(f"{tema}.execucao.ativa: precisa ser true ou false")
    dias = ex.get("dias_semana")
    if not isinstance(dias, list) or not dias or any(d not in DIAS_SEMANA for d in dias) or len(set(dias)) != len(dias):
        erros.append(f"{tema}.execucao.dias_semana: lista sem repetição de {list(DIAS_SEMANA)} (está {dias!r})")
    t = ex.get("timeout_minutos")
    if isinstance(t, bool) or not isinstance(t, int) or not 5 <= t <= 360:
        erros.append(f"{tema}.execucao.timeout_minutos: inteiro entre 5 e 360 (está {t!r})")
    params = ex.get("parametros", {})
    if not isinstance(params, dict):
        erros.append(f"{tema}.execucao.parametros: precisa ser um objeto")
        params = {}
    aceitos = MODULOS[mod]["parametros"]
    for k, v in params.items():
        if k not in aceitos:
            erros.append(f"{tema}.execucao.parametros.{k}: {mod} não aceita (aceitos: {sorted(aceitos)})")
            continue
        tipo = aceitos[k][1]
        if isinstance(v, bool) or not isinstance(v, tipo):
            erros.append(f"{tema}.execucao.parametros.{k}: precisa ser {tipo.__name__} (está {v!r})")
        elif tipo is int and v < 0:
            erros.append(f"{tema}.execucao.parametros.{k}: não pode ser negativo (está {v})")
    return erros
