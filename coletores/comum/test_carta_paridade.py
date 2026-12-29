"""Paridade entre as cartas-base (cartas/base/*.json) e as constantes dos coletores.

Etapa 1 da migração "configuração por carta": as cartas-base reproduzem EXATAMENTE
os valores que hoje estão no código. Nenhum coletor lê as cartas ainda; este teste
só garante que carta e código dizem a mesma coisa. Qualquer diferença falha o teste.

Rodar (a partir de coletores/comum):  python -m unittest -v test_carta_paridade.py
Não acessa rede, banco nem Supabase.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
COLETORES = os.path.dirname(AQUI)
RAIZ = os.path.dirname(COLETORES)
DIR_CARTAS = os.path.join(RAIZ, "cartas", "base")

# Nomes de módulo que se repetem entre os coletores (signals.py, scoring.py...):
# precisam sair de sys.modules antes de importar o mesmo nome de outro diretório.
_NOMES_LOCAIS = ("signals", "scoring", "checklist_editorial", "extractor", "classificacao_scm",
                 "ingestao_scm", "consolidacao", "db_writer", "discovery", "portas_editoriais", "main", "gravar", "planejamento", "campos_comunicado", "baixar_scm")

# caminho dentro da carta  ->  (diretório do coletor, módulo, constante)
MAPA = {
    "direitos-minerarios": {
        ("modulos", "M9A", "watchlist", "empresas_relevantes"): ("m9a_movimentacoes", "signals", "EMPRESAS_RELEVANTES"),
        ("modulos", "M9A", "watchlist", "minerais_estrategicos"): ("m9a_movimentacoes", "signals", "MINERAIS_ESTRATEGICOS"),
        ("modulos", "M9A", "familias_eventos", "mudanca_material"): ("m9a_movimentacoes", "signals", "EVENTOS_MUDANCA_MATERIAL"),
        ("modulos", "M9A", "familias_eventos", "decaimento_caducidade_interdicao_lavra"): ("m9a_movimentacoes", "signals", "EVENTOS_DECAIMENTO_CADUCIDADE_INTERDICAO_LAVRA"),
        ("modulos", "M9A", "familias_eventos", "autorizacao_extracao"): ("m9a_movimentacoes", "signals", "EVENTOS_AUTORIZACAO_EXTRACAO"),
        ("modulos", "M9A", "familias_eventos", "avanco_pesquisa_aprovado"): ("m9a_movimentacoes", "signals", "EVENTOS_AVANCO_PESQUISA_APROVADO"),
        ("modulos", "M9A", "familias_eventos", "alvara_comum"): ("m9a_movimentacoes", "signals", "EVENTOS_ALVARA_COMUM"),
        ("modulos", "M9A", "familias_eventos", "reserva_substancia"): ("m9a_movimentacoes", "signals", "EVENTOS_RESERVA_SUBSTANCIA"),
        ("modulos", "M9A", "familias_eventos", "rotina"): ("m9a_movimentacoes", "signals", "EVENTOS_ROTINA"),
        ("modulos", "M9A", "familias_eventos", "exigencia_generica"): ("m9a_movimentacoes", "signals", "EVENTOS_EXIGENCIA_GENERICA"),
        ("modulos", "M9A", "familias_eventos", "retificacao"): ("m9a_movimentacoes", "signals", "EVENTOS_RETIFICACAO"),
        ("modulos", "M9A", "familias_eventos", "fora_do_escopo"): ("m9a_movimentacoes", "ingestao_scm", "FAMILIAS_FORA_DO_ESCOPO"),
        ("modulos", "M9A", "familias_eventos", "complementares"): ("m9a_movimentacoes", "consolidacao", "FAMILIAS_COMPLEMENTARES"),
        ("modulos", "M9A", "classificacao_situacao", "sufixos_concluido"): ("m9a_movimentacoes", "classificacao_scm", "_SUFIXOS_CONCLUIDO"),
        ("modulos", "M9A", "classificacao_situacao", "sufixos_em_tramite"): ("m9a_movimentacoes", "classificacao_scm", "_SUFIXOS_EM_TRAMITE"),
        ("modulos", "M9A", "classificacao_situacao", "sufixos_negativo"): ("m9a_movimentacoes", "classificacao_scm", "_SUFIXOS_NEGATIVO"),
        ("modulos", "M9A", "score", "versao_regra"): ("m9a_movimentacoes", "scoring", "VERSAO_REGRA_SCORE"),
        ("modulos", "M9A", "score", "pesos"): ("m9a_movimentacoes", "scoring", "PESOS_M9A"),
        ("modulos", "M9A", "score", "redutores"): ("m9a_movimentacoes", "scoring", "REDUTORES_M9A"),
        ("modulos", "M9A", "score", "teto_normalizacao_pontos"): ("m9a_movimentacoes", "scoring", "TETO_NORMALIZACAO_M9A"),
        ("modulos", "M9A", "score", "pisos_semanticos"): ("m9a_movimentacoes", "scoring", "_PISO_FRAGMENTOS_M9A"),
        ("modulos", "M9A", "score", "tetos_semanticos"): ("m9a_movimentacoes", "scoring", "_TETO_FRAGMENTOS_M9A"),
        ("modulos", "M9A", "checklist", "limiar_grau_alta"): ("m9a_movimentacoes", "checklist_editorial", "LIMIAR_GRAU_ALTA"),
        ("modulos", "M9A", "checklist", "limiar_grau_media"): ("m9a_movimentacoes", "checklist_editorial", "LIMIAR_GRAU_MEDIA"),
        ("modulos", "M9A", "novidade", "campos_materiais"): ("m9a_movimentacoes", "consolidacao", "CAMPOS_MATERIAIS"),
        ("modulos", "M9A", "encaminhamento", "preserva_revisao_humana"): ("m9a_movimentacoes", "db_writer", "PRESERVA_REVISAO_HUMANA"),
        ("modulos", "M9A", "linha_do_tempo", "tipo_marco_por_ato"): ("m9a_movimentacoes", "db_writer", "_MAPEAMENTO_TIPO_MARCO"),
        ("modulos", "M9A", "score", "teto_acumulado_pontos"): ("m9a_movimentacoes", "scoring", "TETO_ACUMULADO"),
        ("modulos", "M9A", "score", "teto_rotina_pontos"): ("m9a_movimentacoes", "scoring", "TETO_ROTINA"),
        ("modulos", "M9A", "score", "teto_exigencia_generica_pontos"): ("m9a_movimentacoes", "scoring", "TETO_EXIGENCIA_GENERICA"),
        ("modulos", "M9A", "score", "teto_avanco_sem_reforco_pontos"): ("m9a_movimentacoes", "scoring", "TETO_AVANCO_SEM_REFORCO"),
        ("modulos", "M9A", "score", "teto_alvara_isolado_pontos"): ("m9a_movimentacoes", "scoring", "TETO_ALVARA_ISOLADO"),
        ("modulos", "M9A", "score", "teto_reserva_sem_dimensao_pontos"): ("m9a_movimentacoes", "scoring", "TETO_RESERVA_SEM_DIMENSAO"),
        ("modulos", "M9A", "score", "piso_decaimento_lavra_pontos"): ("m9a_movimentacoes", "scoring", "PISO_DECAIMENTO_LAVRA"),
        ("modulos", "M9A", "score", "limites_faixa"): ("m9a_movimentacoes", "scoring", "LIMITES_FAIXA"),
        ("modulos", "M9A", "encaminhamento", "prioridades_fila"): ("m9a_movimentacoes", "scoring", "PRIORIDADES_FILA"),
        ("modulos", "M9A", "sinais", "min_municipios"): ("m9a_movimentacoes", "signals", "MIN_MUNICIPIOS"),
        ("modulos", "M9A", "encaminhamento", "termos_titularidade"): ("m9a_movimentacoes", "signals", "TERMOS_TITULARIDADE"),
        ("modulos", "M9A", "encaminhamento", "termos_impacto_publico"): ("m9a_movimentacoes", "signals", "TERMOS_IMPACTO_PUBLICO"),
    },
    "acidentes-ambientais": {
        ("modulos", "M8", "vinculo", "termos_modalidade_mineracao"): ("m8_acidentes", "signals", "_KW_MODALIDADE_MINERACAO"),
        ("modulos", "M8", "vinculo", "termos_material_mineral"): ("m8_acidentes", "signals", "_KW_MATERIAL_MINERAL"),
        ("modulos", "M8", "vinculo", "termos_insumo_estrutura"): ("m8_acidentes", "signals", "_KW_INSUMO_ESTRUTURA"),
        ("modulos", "M8", "vinculo", "termos_acidente_rodoviario"): ("m8_acidentes", "signals", "_KW_ACIDENTE_RODOVIARIO"),
        ("modulos", "M8", "vinculo", "termos_produto_nao_minerario"): ("m8_acidentes", "signals", "_KW_PRODUTO_NAO_MINERARIO"),
        ("modulos", "M8", "vinculo", "municipios_mineradores"): ("m8_acidentes", "signals", "_KW_MUNICIPIOS_MINERADORES"),
        ("modulos", "M8", "gravidade", "termos_curso_dagua"): ("m8_acidentes", "signals", "_KW_CURSO_DAGUA"),
        ("modulos", "M8", "gravidade", "termos_risco_estrutural"): ("m8_acidentes", "signals", "_KW_RISCO_ESTRUTURAL"),
        ("modulos", "M8", "gravidade", "termos_vitimas_evacuacao"): ("m8_acidentes", "signals", "_KW_VITIMAS_EVACUACAO"),
        ("modulos", "M8", "leitura_texto", "negacoes"): ("m8_acidentes", "signals", "_NEGACOES"),
        ("modulos", "M8", "leitura_texto", "janela_negacao_caracteres"): ("m8_acidentes", "signals", "_JANELA_NEGACAO_CHARS"),
        ("modulos", "M8", "leitura_texto", "janela_trecho_caracteres"): ("m8_acidentes", "signals", "_JANELA_TRECHO_CHARS"),
        ("modulos", "M8", "score", "versao_regra"): ("m8_acidentes", "scoring", "VERSAO_REGRA_SCORE"),
        ("modulos", "M8", "score", "pesos_vinculo"): ("m8_acidentes", "scoring", "PESOS_VINCULO"),
        ("modulos", "M8", "score", "redutores_vinculo"): ("m8_acidentes", "scoring", "REDUTORES_VINCULO"),
        ("modulos", "M8", "score", "pesos_gravidade"): ("m8_acidentes", "scoring", "PESOS_GRAVIDADE"),
        ("modulos", "M8", "score", "teto_normalizacao_gravidade_pontos"): ("m8_acidentes", "scoring", "TETO_NORMALIZACAO_GRAVIDADE"),
        ("modulos", "M8", "execucao", "max_documentos_por_comunicado"): ("m8_acidentes", "extractor", "MAX_DOCUMENTOS_POR_COMUNICADO"),
        ("modulos", "M8", "checklist", "limiar_grau_alta"): ("m8_acidentes", "checklist_editorial", "LIMIAR_GRAU_ALTA"),
        ("modulos", "M8", "checklist", "limiar_grau_media"): ("m8_acidentes", "checklist_editorial", "LIMIAR_GRAU_MEDIA"),
        ("modulos", "M8", "execucao", "max_falhas_extracao_toleradas"): ("m8_acidentes", "main", "MAX_FALHAS_EXTRACAO_TOLERADAS"),
        ("modulos", "M8", "score", "teto_vinculo_pontos"): ("m8_acidentes", "scoring", "TETO_VINCULO"),
        ("modulos", "M8", "score", "piso_cadeia_mineral_pontos"): ("m8_acidentes", "scoring", "PISO_CADEIA_MINERAL"),
        ("modulos", "M8", "score", "limites_vinculo"): ("m8_acidentes", "scoring", "LIMITES_VINCULO"),
        ("modulos", "M8", "score", "limites_gravidade"): ("m8_acidentes", "scoring", "LIMITES_GRAVIDADE"),
        ("modulos", "M8", "encaminhamento", "faixas_com_gravidade"): ("m8_acidentes", "scoring", "FAIXAS_COM_GRAVIDADE"),
        ("modulos", "M8", "encaminhamento", "prioridades_fila"): ("m8_acidentes", "scoring", "PRIORIDADES_FILA"),
        ("modulos", "M8", "gravidade", "termos_contexto_risco_barragem"): ("m8_acidentes", "signals", "_KW_CONTEXTO_RISCO_BARRAGEM"),
        ("modulos", "M8", "gravidade", "janela_contexto_barragem_caracteres"): ("m8_acidentes", "signals", "_JANELA_CONTEXTO_BARRAGEM_CHARS"),
        ("modulos", "M8", "gravidade", "termo_barragem"): ("m8_acidentes", "signals", "_KW_BARRAGEM"),
        ("modulos", "M8", "gravidade", "termo_rompimento"): ("m8_acidentes", "signals", "_KW_ROMPIMENTO"),
        ("modulos", "M8", "leitura_texto", "indicios_da_descricao"): ("m8_acidentes", "campos_comunicado", "_TEMAS"),
        ("modulos", "M8", "gravidade", "termos_suspeita"): ("m8_acidentes", "signals", "_KW_SUSPEITA"),
        ("modulos", "M8", "gravidade", "janela_suspeita_caracteres"): ("m8_acidentes", "signals", "_JANELA_SUSPEITA_CHARS"),
        ("modulos", "M8", "gravidade", "termos_fora_da_operacao"): ("m8_acidentes", "signals", "_KW_FORA_DA_OPERACAO"),
        ("modulos", "M8", "gravidade", "termos_rejeito_produto_volume"): ("m8_acidentes", "signals", "_KW_REJEITO_PRODUTO_VOLUME"),
        ("modulos", "M8", "gravidade", "limite_comunicacao_minutos"): ("m8_acidentes", "signals", "LIMITE_COMUNICACAO_MINUTOS"),
    },
    "outorgas-agua": {
        ("modulos", "M6", "vinculo", "termos_mineral"): ("m6_outorgas", "signals", "_TERMOS_MINERAL"),
        ("modulos", "M6", "vinculo", "termos_nao_mineral_explicito"): ("m6_outorgas", "signals", "_TERMOS_NAO_MINERAL_EXPLICITO"),
        ("modulos", "M6", "score", "maximos_pontos"): ("m6_outorgas", "scoring", "MAXIMOS"),
        ("modulos", "M6", "score", "faixas_pontos"): ("m6_outorgas", "scoring", "FAIXA_POR_PONTOS"),
        ("modulos", "M6", "checklist", "limiar_grau_alta"): ("m6_outorgas", "checklist_editorial", "LIMIAR_GRAU_ALTA"),
        ("modulos", "M6", "checklist", "limiar_grau_media"): ("m6_outorgas", "checklist_editorial", "LIMIAR_GRAU_MEDIA"),
        ("modulos", "M6", "score", "versao_regra"): ("m6_outorgas", "scoring", "VERSAO_REGRA_SCORE"),
        ("modulos", "M6", "encaminhamento", "preserva_revisao_humana"): ("m6_outorgas", "db_writer", "PRESERVA_REVISAO_HUMANA"),
        ("modulos", "M6", "execucao", "max_documentos_sem_atos_tolerados"): ("m6_outorgas", "main", "MAX_DOCUMENTOS_SEM_ATOS_TOLERADOS"),
        ("modulos", "M6", "score", "teto_sem_decisao_pontos"): ("m6_outorgas", "scoring", "TETO_SEM_DECISAO"),
        ("modulos", "M6", "score", "teto_vinculo_presumido_pontos"): ("m6_outorgas", "scoring", "TETO_VINCULO_PRESUMIDO"),
        ("modulos", "M6", "score", "redutor_limites_pontos"): ("m6_outorgas", "scoring", "REDUTOR_LIMITES"),
        ("modulos", "M6", "classificacao", "regras_verbo"): ("m6_outorgas", "signals", "_REGRAS_VERBO"),
        ("modulos", "M6", "vinculo", "termos_palavra_inteira"): ("m6_outorgas", "signals", "_TERMOS_PALAVRA_INTEIRA"),
        ("modulos", "M6", "encaminhamento", "status_por_vinculo"): ("m6_outorgas", "signals", "STATUS_POR_VINCULO"),
    },
    "pautas-copam": {
        ("modulos", "M7", "descoberta", "tipo_id_colegiado"): ("m7_copam", "discovery", "TIPO_ID_CMI"),
        ("modulos", "M7", "descoberta", "termos_unidade"): ("m7_copam", "discovery", "TERMOS_UNIDADE"),
        ("modulos", "M7", "descoberta", "siglas_unidade"): ("m7_copam", "discovery", "SIGLAS_UNIDADE"),
        ("modulos", "M7", "descoberta", "termos_unidade_com_sigla_no_titulo"): ("m7_copam", "discovery", "TERMOS_UNIDADE_COM_SIGLA_NO_TITULO"),
        ("modulos", "M7", "descoberta", "janela_dias_atras"): ("m7_copam", "discovery", "DIAS_ATRAS"),
        ("modulos", "M7", "descoberta", "incluir_futuro"): ("m7_copam", "discovery", "INCLUIR_FUTURO"),
        ("modulos", "M7", "execucao", "max_requisicoes"): ("m7_copam", "gravar", "MAX_REQUISICOES"),
        ("modulos", "M7", "evento", "prefixo_id"): ("m7_copam", "planejamento", "PREFIXO_ID"),
        ("modulos", "M7", "evento", "tipo_evento"): ("m7_copam", "planejamento", "TIPO_EVENTO"),
        ("modulos", "M7", "encaminhamento", "status_inicial"): ("m7_copam", "planejamento", "STATUS_INICIAL"),
        ("modulos", "M7", "encaminhamento", "revisao_inicial"): ("m7_copam", "planejamento", "REVISAO_INICIAL"),
    },
    "descoberta": {
        ("filtro", "versao_regra"): ("comum", "portas_editoriais", "VERSAO_REGRA"),
        ("filtro", "modo"): ("comum", "portas_editoriais", "MODO_PADRAO"),
        ("filtro", "termos_atividade"): ("comum", "portas_editoriais", "ATIVIDADE"),
        ("filtro", "cnaes_alvo"): ("comum", "portas_editoriais", "CNAES"),
        ("filtro", "portas_texto"): ("comum", "portas_editoriais", "PORTAS_TEXTO"),
        ("filtro", "portas_estruturadas"): ("comum", "portas_editoriais", "PORTAS_ESTRUTURADAS"),
        ("filtro", "vinculos_oficiais"): ("comum", "portas_editoriais", "VINCULOS_OFICIAIS"),
        ("filtro", "semantica", "negacoes"): ("comum", "portas_editoriais", "NEGACOES"),
        ("filtro", "semantica", "alegacoes"): ("comum", "portas_editoriais", "ALEGACOES"),
        ("filtro", "semantica", "riscos"): ("comum", "portas_editoriais", "RISCOS"),
        ("filtro", "semantica", "pedidos"): ("comum", "portas_editoriais", "PEDIDOS"),
        ("filtro", "semantica", "decisoes_negativas"): ("comum", "portas_editoriais", "DECISOES_NEGATIVAS"),
        ("filtro", "semantica", "atos_efetivados"): ("comum", "portas_editoriais", "ATOS_EFETIVADOS"),
    },
}

# Valor do código no formato em que a carta o guarda: conjuntos viram listas ordenadas,
# tuplas viram listas. Em conjuntos a ordem não importa; em listas e tuplas importa.
def para_carta(v):
    if isinstance(v, (set, frozenset)):
        return sorted(para_carta(x) for x in v)
    if isinstance(v, (list, tuple)):
        return [para_carta(x) for x in v]
    if isinstance(v, dict):
        return {str(k): para_carta(x) for k, x in v.items()}
    return v


def importar(diretorio: str, modulo: str):
    caminho = os.path.join(COLETORES, diretorio)
    for nome in _NOMES_LOCAIS:
        sys.modules.pop(nome, None)
    # Compara a carta com o padrão escrito no código: com a origem "carta" o módulo
    # já carregaria o valor da própria carta e a comparação seria sempre verdadeira.
    anterior = os.environ.get("RADAR_CARTAS_ORIGEM")
    os.environ["RADAR_CARTAS_ORIGEM"] = "codigo"
    sys.path[:0] = [caminho, AQUI]
    try:
        return importlib.import_module(modulo)
    finally:
        del sys.path[:2]
        if anterior is None:
            os.environ.pop("RADAR_CARTAS_ORIGEM", None)
        else:
            os.environ["RADAR_CARTAS_ORIGEM"] = anterior


def carregar_carta(tema: str) -> dict:
    with open(os.path.join(DIR_CARTAS, f"{tema}.json"), encoding="utf-8") as f:
        return json.load(f)


def valor_no_caminho(carta: dict, caminho: tuple):
    v = carta
    for chave in caminho:
        v = v[chave]
    return v


def folhas(d: dict, prefixo=()):
    """Todos os caminhos de valores de configuração da carta (ignora metadados)."""
    for k, v in d.items():
        if isinstance(v, dict) and k not in _DICTS_FOLHA:
            yield from folhas(v, prefixo + (k,))
        else:
            yield prefixo + (k,)


# Blocos que são um único valor (dicionário de pesos/portas), não uma seção.
_DICTS_FOLHA = {"pesos", "redutores", "pesos_vinculo", "redutores_vinculo", "pesos_gravidade",
                "maximos_pontos", "portas_texto", "portas_estruturadas", "criticidade", "limites_vinculo",
                "limites_gravidade", "limites_faixa", "status_por_vinculo", "tipo_marco_por_ato", "indicios_da_descricao"}
_SECOES_COM_VALORES = ("modulos", "filtro")


class TestParidadeCartaCodigo(unittest.TestCase):
    def test_valores_identicos(self):
        divergencias = []
        for tema, mapa in MAPA.items():
            carta = carregar_carta(tema)
            for caminho, (diretorio, modulo, constante) in mapa.items():
                codigo = para_carta(getattr(importar(diretorio, modulo), constante))
                try:
                    na_carta = valor_no_caminho(carta, caminho)
                except KeyError:
                    divergencias.append(f"{tema}: {'.'.join(caminho)} ausente na carta")
                    continue
                original = getattr(importar(diretorio, modulo), constante)
                if isinstance(original, (set, frozenset)):
                    na_carta = sorted(na_carta)
                if na_carta != codigo:
                    divergencias.append(f"{tema}: {'.'.join(caminho)} difere de {diretorio}/{modulo}.py {constante}")
        self.assertEqual(divergencias, [], "\n".join(divergencias))

    def test_carta_nao_tem_valor_sem_origem_no_codigo(self):
        """Todo valor de configuração da carta-base precisa estar no MAPA (nada inventado)."""
        sobrando = []
        for tema, mapa in MAPA.items():
            carta = carregar_carta(tema)
            for secao in _SECOES_COM_VALORES:
                if secao not in carta:
                    continue
                for caminho in folhas(carta[secao], (secao,)):
                    if "rotas" in caminho or "criticidade" in caminho:
                        continue  # conferidos pelos testes de rotas e de criticidade
                    if caminho not in mapa:
                        sobrando.append(f"{tema}: {'.'.join(caminho)}")
        self.assertEqual(sobrando, [], "\n".join(sobrando))

    def test_rotas_existem(self):
        rotas = importar("comum", "rotas")
        for tema in MAPA:
            carta = carregar_carta(tema)
            for modulo, bloco in carta.get("modulos", {}).items():
                self.assertEqual(bloco["rotas"]["versao"], rotas.VERSAO_ROTAS, f"{tema}/{modulo}")
                # A carta-base usa todas as rotas preenchidas hoje em rotas.py para o módulo.
                preenchidas = {k for k, v in rotas.rota_do_modulo(modulo).items() if k != "regras" and v}
                self.assertEqual(set(bloco["rotas"]["usar"]), preenchidas, f"{tema}/{modulo}")

    def test_criticidade_aponta_para_o_arquivo_vigente(self):
        crit = importar("comum", "criticidade")
        caminho = crit._CAMINHO_PARAMETROS_V1
        with open(caminho, "rb") as f:
            conteudo = f.read()
        parametros = json.loads(conteudo)
        for tema in ("direitos-minerarios", "acidentes-ambientais"):
            for modulo, bloco in carregar_carta(tema)["modulos"].items():
                ref = bloco["criticidade"]
                self.assertEqual(ref["arquivo"], "coletores/comum/" + os.path.basename(caminho), f"{tema}/{modulo}")
                self.assertEqual(ref["versao_regra"], crit.VERSAO_REGRA, f"{tema}/{modulo}")
                self.assertEqual(ref["versao_parametros"], parametros["versao_parametros"], f"{tema}/{modulo}")
                self.assertEqual(ref["sha256"], hashlib.sha256(conteudo).hexdigest(), f"{tema}/{modulo}")

    def test_metadados_obrigatorios(self):
        for tema in MAPA:
            carta = carregar_carta(tema)
            for campo in ("schema", "tipo", "tema", "versao", "status", "fonte_dos_valores", "cartas_em_texto"):
                self.assertIn(campo, carta, f"{tema}: falta {campo}")
            self.assertEqual(carta["schema"], "radar-carta/1")
            self.assertEqual(carta["tipo"], "carta-base")
            self.assertEqual(carta["tema"], tema)
            self.assertEqual(carta["status"], "rascunho", "carta-base não pode estar vigente na etapa 1")


if __name__ == "__main__":
    unittest.main()
