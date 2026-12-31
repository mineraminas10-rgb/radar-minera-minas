"""Módulo 8: triagem do vínculo minerário pelo produto do comunicado (M8-PRODUTO).

Acidente sem vínculo minerário não entra na fila editorial, ainda que tenha gravidade ambiental. Vão para a revisão
humana só os casos em que há evidência de operação minerária ou em que o produto é da cadeia mineral ou siderúrgica.

Os termos NÃO ficam aqui: vêm da carteira (carteiras.criterio_regra, chave `triagem_m8_produto`), num texto em JSON que
se edita na tela da carteira. Carteira sem essa chave: a triagem não se aplica. Texto inválido: a coleta para com erro.

Bloco opcional `causa_desconhecida`: comunicado que informa impacto ambiental, sem causa esclarecida, e traz
indício de interesse para o setor segue para apuração, SEM ponto e sem vínculo. Nasce ausente; `previa` só anota no motivo do
descarte o que faria. Indício não é prova de vínculo.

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
    indicios: tuple = ()       # só em causa_desconhecida: o que pesou para apurar
    previa: tuple = ()         # indícios que levariam à apuração se o bloco estivesse ligado

    @property
    def sem_pontos(self) -> bool:
        """Causa e vínculo desconhecidos: nada é pontuado até uma pessoa confirmar."""
        return self.motivo == "impacto_com_causa_desconhecida"

    @property
    def texto(self) -> str:
        if self.sem_pontos:
            return (f"A apurar: o comunicado informa impacto ({self.termo}), mas a causa e o vínculo minerário são desconhecidos. "
                    f"Indícios: {'; '.join(self.indicios)}. Sem ponto até confirmação. Regra {self.versao}.")
        previa = f" Prévia: com a regra de causa desconhecida ligada, iria para apuração ({'; '.join(self.previa)})." if self.previa else ""
        return self._base + previa

    @property
    def _base(self) -> str:
        return _TEXTOS[self.motivo] + (f" Termo: {self.termo}." if self.termo else "") + f" Regra {self.versao}."


_TEXTOS = {
    "modalidade_mineraria": "Revisão humana: a modalidade declarada no comunicado é minerária.",
    "evidencia_de_operacao": "Revisão humana: o comunicado cita ligação com operação minerária ou siderúrgica.",
    "produto_da_cadeia_mineral": "Revisão humana: produto da cadeia mineral ou siderúrgica; vínculo operacional a confirmar.",
    "produto_sem_vinculo": "Sem vínculo minerário: produto alheio à mineração.",
    "produto_generico_sem_evidencia": "Sem vínculo minerário: produto de uso geral, sem ligação com operação minerária.",
    "sem_evidencia_de_vinculo": "Sem vínculo minerário: nenhum produto, modalidade ou operação minerária identificado.",
}


MODOS_CAUSA = ("desligada", "previa", "ligada")
SIMNAO_CAUSA = ("consultar_processos_anm", "aceita_causa_nao_informada")
QUALIDADES = ("forte", "medio", "fraco")          # aparece no aviso para a homologação; não decide sozinha e não dá ponto
INDICIOS_CAUSA = ("termo", "municipio", "anm", "efeito")
LISTAS_CAUSA = ("impactos", "palavras_causa", "causas_conhecidas", "modalidades_fora", "efeitos_de_interesse", "termos_de_interesse", "municipios_de_interesse")


def _carregar_causa(dados: Any) -> Optional[dict]:
    if dados is None:
        return None
    nome = f"{CHAVE}.causa_desconhecida"
    if not isinstance(dados, Mapping) or set(dados) != {"modo", "indicios_minimos", "qualidade", *SIMNAO_CAUSA, *LISTAS_CAUSA}:
        raise ErroTriagem(f"{nome}: precisa ter exatamente modo, indicios_minimos, qualidade, {', '.join(SIMNAO_CAUSA + LISTAS_CAUSA)}")
    if dados["modo"] not in MODOS_CAUSA:
        raise ErroTriagem(f"{nome}.modo: só {', '.join(MODOS_CAUSA)}")
    if isinstance(dados["indicios_minimos"], bool) or not isinstance(dados["indicios_minimos"], int) or not 1 <= dados["indicios_minimos"] <= 4:
        raise ErroTriagem(f"{nome}.indicios_minimos: inteiro de 1 a 4")   # zero mandaria todo acidente para a fila
    q = dados["qualidade"]
    if not isinstance(q, Mapping) or set(q) != set(INDICIOS_CAUSA) or any(v not in QUALIDADES for v in q.values()):
        raise ErroTriagem(f"{nome}.qualidade: {', '.join(INDICIOS_CAUSA)}, cada um com {', '.join(QUALIDADES)}")
    for k in SIMNAO_CAUSA:
        if not isinstance(dados[k], bool):
            raise ErroTriagem(f"{nome}.{k}: verdadeiro ou falso")
    for k in LISTAS_CAUSA:
        if not isinstance(dados[k], list) or any(not isinstance(t, str) or not normalizar(t) for t in dados[k]):
            raise ErroTriagem(f"{nome}.{k} precisa ser uma lista de textos não vazios")
        if k in ("impactos", "palavras_causa") and not dados[k]:
            raise ErroTriagem(f"{nome}.{k} está vazia")
    return dict(dados)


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
    saida["causa_desconhecida"] = _carregar_causa(dados.get("causa_desconhecida"))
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


_NAO_SABE = re.compile(r"(?<!\w)(?:nao|sem|nenhuma?)(?!\w).{0,40}?(?<!\w)(?:identific|esclarec|determin|conhec|apur)\w*"
                       r"|(?<!\w)(?:desconhecid|ignorad)[oa]s?(?!\w)|(?<!\w)(?:a|em) (?:apurar|apuracao|esclarecer|investigacao)(?!\w)")
_PRODUTO_IGNORADO = re.compile(r"nao identificad|desconhecid|nao informad")


def _causa_ignorada(texto_norm: str, palavras: list) -> bool:
    """A mesma frase fala da causa ou da origem e diz que não é conhecida."""
    return any(_achar(f, palavras) and _NAO_SABE.search(f) for f in re.split(r"[.;!?]", texto_norm))


def _indicios_causa(cfg: Mapping[str, Any], campos: Mapping[str, Any], municipio: Optional[str], processos_anm) -> tuple:
    """(termo do impacto, indícios) quando o comunicado informa impacto sem causa esclarecida; senão (None, ())."""
    descricao, produto = normalizar(campos.get("descricao_literal")), normalizar(campos.get("produto"))
    modalidade = normalizar(campos.get("modalidade"))
    if _achar(modalidade, cfg["modalidades_fora"]):
        return None, ()
    if produto and not _PRODUTO_IGNORADO.search(produto) and not _achar(produto, cfg["impactos"]):
        return None, ()    # há um produto declarado: a origem é conhecida e a triagem por produto já decidiu
    impacto = _achar(" . ".join((modalidade, produto, descricao)), cfg["impactos"], ignorar_negados=True)
    if not impacto or not descricao:
        return None, ()
    if not _causa_ignorada(descricao, cfg["palavras_causa"]) and (
            not cfg["aceita_causa_nao_informada"] or _achar(descricao, cfg["causas_conhecidas"], ignorar_negados=True)):
        return None, ()    # o comunicado aponta uma causa, ou a carteira só aceita quando ele diz que ela é desconhecida
    local = " . ".join((descricao, normalizar(campos.get("local_descrito"))))
    achados = []
    efeito = _achar(" . ".join((modalidade, produto, local)), cfg["efeitos_de_interesse"], ignorar_negados=True)
    if efeito:
        achados.append(("efeito", f"efeito: {efeito}"))
    termo = _achar(local, cfg["termos_de_interesse"], ignorar_negados=True)
    if termo:
        achados.append(("termo", f"termo do setor no comunicado: {termo}"))
    if municipio and normalizar(municipio) in {normalizar(m) for m in cfg["municipios_de_interesse"]}:
        achados.append(("municipio", f"município da lista da carteira: {municipio}"))
    if municipio and cfg["consultar_processos_anm"] and processos_anm:
        n = processos_anm(municipio)
        if n:
            achados.append(("anm", f"{n} processo(s) da ANM no município já guardado(s) no Radar"))
    if len(achados) < cfg["indicios_minimos"]:
        return impacto, ()
    achados.sort(key=lambda a: QUALIDADES.index(cfg["qualidade"][a[0]]))      # o mais consistente primeiro
    return impacto, tuple(f"{texto} (indício {cfg['qualidade'][tipo].replace('medio', 'médio')})" for tipo, texto in achados)


def decidir(parametros: Mapping[str, Any], campos: Mapping[str, Any], texto: str, municipio: Optional[str] = None,
            processos_anm=None) -> Decisao:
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
    causa = parametros.get("causa_desconhecida")
    if causa and causa["modo"] != "desligada":
        impacto, indicios = _indicios_causa(causa, campos, municipio, processos_anm)
        if indicios and causa["modo"] == "ligada":
            return Decisao(True, "impacto_com_causa_desconhecida", impacto, versao, indicios=indicios)
        return Decisao(False, "sem_evidencia_de_vinculo", None, versao, previa=indicios)
    return Decisao(False, "sem_evidencia_de_vinculo", None, versao)
