"""Módulo 8: triagem do vínculo minerário pelo produto do comunicado (M8-PRODUTO).

Acidente sem vínculo minerário não entra na fila editorial, ainda que tenha gravidade ambiental. Vão para a revisão
humana só os casos em que há evidência de operação minerária ou em que o produto é da cadeia mineral ou siderúrgica.

Os termos NÃO ficam aqui: vêm da carteira (carteiras.criterio_regra, chave `triagem_m8_produto`), num texto em JSON que
se edita na tela da carteira. Carteira sem essa chave: a triagem não se aplica. Texto inválido: a coleta para com erro.

A triagem vale para comunicado NOVO. Ela não calcula score e não confirma vínculo: só decide entre revisão e descarte.
"""
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import signals

CHAVE = "triagem_m8_produto"
LISTAS = ("produtos_sem_vinculo", "produtos_genericos", "produtos_cadeia_mineral", "modalidades_minerarias",
          "evidencias_operacao")
# Sem estas listas a regra descartaria casos minerários em silêncio.
# Opcionais: separam a carga do material usado no atendimento. "antes" vem logo antes do produto ("neutralizado com
# calcário"), "depois" vem logo depois ("calcário para conter"). `termos_carga` vence os dois ("carga de calcário para...").
LISTAS_OPCIONAIS = ("termos_carga", "termos_contencao_antes", "termos_contencao_depois")
LISTAS_OBRIGATORIAS = ("produtos_cadeia_mineral", "modalidades_minerarias", "evidencias_operacao")


class ErroTriagem(RuntimeError):
    """Parâmetros da triagem ausentes pela metade ou em formato inválido."""


@dataclass(frozen=True)
class Decisao:
    encaminhar: bool     # True: revisão humana; False: sem vínculo minerário
    motivo: str          # código estável, para auditoria
    termo: Optional[str]  # termo da carteira que decidiu
    versao: str

    @property
    def texto(self) -> str:
        return _TEXTOS[self.motivo] + (f" Termo: {self.termo}." if self.termo else "") + f" Regra {self.versao}."


_TEXTOS = {
    "modalidade_mineraria": "Revisão humana: a modalidade declarada no comunicado é minerária.",
    "evidencia_de_operacao": "Revisão humana: o comunicado cita ligação com operação minerária ou siderúrgica.",
    "produto_da_cadeia_mineral": "Revisão humana: produto da cadeia mineral ou siderúrgica; vínculo operacional a confirmar.",
    "produto_sem_vinculo": "Sem vínculo minerário: produto alheio à mineração.",
    "produto_generico_sem_evidencia": "Sem vínculo minerário: produto de uso geral, sem ligação com operação minerária.",
    "sem_evidencia_de_vinculo": "Sem vínculo minerário: nenhum produto, modalidade ou operação minerária identificado.",
}


def normalizar(valor: Any) -> str:
    """Minúsculas, sem acento; hífen, apóstrofo e quebra de linha viram espaço ("Ferro-gusa" = "ferro gusa")."""
    s = unicodedata.normalize("NFKD", str(valor or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    return re.sub(r"[\s\-‐‑–—'’]+", " ", s).strip()


def carregar(config_carteira: Mapping[str, Any]) -> Optional[dict]:
    """Parâmetros da carteira, conferidos. None se a carteira não configura esta triagem."""
    bruto = (config_carteira.get("criterios") or {}).get(CHAVE)
    if bruto is None:
        return None
    try:
        dados = json.loads(bruto) if isinstance(bruto, str) else bruto
    except ValueError as e:
        raise ErroTriagem(f"{CHAVE} da carteira não é um JSON válido: {e}") from None
    if not isinstance(dados, Mapping):
        raise ErroTriagem(f"{CHAVE} precisa ser um objeto JSON")
    versao = str(dados.get("versao") or "").strip()
    if not versao:
        raise ErroTriagem(f"{CHAVE} sem versao")
    saida = {"versao": versao}
    for nome in LISTAS + LISTAS_OPCIONAIS:
        termos = dados.get(nome, [])
        if not isinstance(termos, list) or any(not isinstance(t, str) or not normalizar(t) for t in termos):
            raise ErroTriagem(f"{CHAVE}.{nome} precisa ser uma lista de textos não vazios")
        if nome in LISTAS_OBRIGATORIAS and not termos:
            raise ErroTriagem(f"{CHAVE}.{nome} está vazia")
        saida[nome] = list(termos)
    return saida


_NEGACOES = tuple(sorted({normalizar(n) for n in signals._NEGACOES}))


def _achar(texto_norm: str, termos: list, ignorar_negados: bool = False) -> Optional[str]:
    """Primeiro termo presente como palavra inteira ("mina" não casa com "Minas")."""
    for termo in termos:
        for m in re.finditer(rf"(?<!\w){re.escape(normalizar(termo))}(?!\w)", texto_norm):
            antes = texto_norm[max(0, m.start() - signals._JANELA_NEGACAO_CHARS):m.start()]
            if ignorar_negados and any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", antes) for n in _NEGACOES):
                continue
            return termo
    return None


_ENTRE = r"[^.;:!?]{0,15}?"   # poucas letras, na mesma frase, entre o termo de contenção ou de carga e o produto


def _colado(termos: list, trecho: str, antes: bool) -> bool:
    for termo in termos:
        t = re.escape(normalizar(termo))
        padrao = rf"(?<!\w){t}(?!\w){_ENTRE}$" if antes else rf"^{_ENTRE}(?<!\w){t}(?!\w)"
        if re.search(padrao, trecho):
            return True
    return False


def _sem_material_de_contencao(texto_norm: str, parametros: Mapping[str, Any], declarado: bool) -> str:
    """Texto sem as menções a produto da cadeia mineral que são material de contenção ou neutralização.

    No campo PRODUTO só vale o termo anterior ("ácido neutralizado com calcário"): ali, "calcário para neutralização de
    solo" é a própria carga.
    """
    retirar = []
    for termo in parametros["produtos_cadeia_mineral"]:
        for m in re.finditer(rf"(?<!\w){re.escape(normalizar(termo))}(?!\w)", texto_norm):
            antes, depois = texto_norm[:m.start()], texto_norm[m.end():]
            if _colado(parametros["termos_carga"], antes, True):
                continue
            if _colado(parametros["termos_contencao_antes"], antes, True) or (
                    not declarado and _colado(parametros["termos_contencao_depois"], depois, False)):
                retirar.append(m.span())
    for ini, fim in retirar:
        texto_norm = texto_norm[:ini] + "#" * (fim - ini) + texto_norm[fim:]
    return texto_norm


def decidir(parametros: Mapping[str, Any], campos: Mapping[str, Any], texto: str) -> Decisao:
    """`campos` é o cabeçalho lido por campos_comunicado; `texto` é o comunicado inteiro.

    O produto vem do campo PRODUTO. A descrição só é usada quando esse campo falta, porque ela cita produtos que não
    são a carga (calcário e cal, por exemplo, são usados para neutralizar vazamento de ácido).
    """
    versao = parametros["versao"]
    modalidade = _achar(normalizar(campos.get("modalidade")), parametros["modalidades_minerarias"], ignorar_negados=True)
    if modalidade:
        return Decisao(True, "modalidade_mineraria", modalidade, versao)
    evidencia = _achar(normalizar(texto), parametros["evidencias_operacao"], ignorar_negados=True)
    if evidencia:
        return Decisao(True, "evidencia_de_operacao", evidencia, versao)
    declarado = campos.get("produto")
    if declarado and not re.search(r"[^\W\d_]", declarado):
        declarado = None   # só número (ex.: o nº ONU no lugar do nome) não diz qual é o produto
    produto = normalizar(declarado or campos.get("descricao_literal") or texto)
    cadeia = _achar(_sem_material_de_contencao(produto, parametros, bool(declarado)), parametros["produtos_cadeia_mineral"], ignorar_negados=not declarado)
    if cadeia:
        return Decisao(True, "produto_da_cadeia_mineral", cadeia, versao)
    for lista, motivo in (("produtos_sem_vinculo", "produto_sem_vinculo"),
                          ("produtos_genericos", "produto_generico_sem_evidencia")):
        termo = _achar(produto, parametros[lista])
        if termo:
            return Decisao(False, motivo, termo, versao)
    return Decisao(False, "sem_evidencia_de_vinculo", None, versao)
