"""Livro de etapas da emenda parlamentar: cada valor na sua etapa, uma vez só. Sem rede, sem banco e sem IA.

Autorizar, indicar, empenhar, liquidar e pagar são momentos do mesmo dinheiro: o livro nunca soma uma etapa com outra.
A única conta entre etapas é o desembolso (pago no exercício + restos a pagar pagos), devolvida com a memória.

Regras:
- exercício da emenda (o ano da LOA) faz parte da identidade: a ata da LOA 2027 não se mistura com a da LOA 2026;
- total publicado por emenda e documentos individuais são níveis diferentes: ficam lado a lado e são comparados,
  nunca somados;
- o mesmo lançamento lido de novo não conta de novo; duas linhas iguais no MESMO documento viram alerta para uma
  pessoa conferir, porque podem ser duas indicações legítimas;
- indicação de beneficiário não prova pagamento, e pagamento não prova entrega.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Tuple

ETAPAS = ("autorizado", "indicado", "empenhado", "liquidado", "pago", "rap_inscrito", "rap_cancelado", "rap_pago")
ENTREGA = "entrega_comprovada"
NIVEIS = ("total", "documento")
# Colunas do arquivo aberto da CGU (dicionário de dados "Emendas Parlamentares", tabela de execução).
COLUNAS_CGU = {"Valor Empenhado": "empenhado", "Valor Liquidado": "liquidado", "Valor Pago": "pago",
               "Valor Restos A Pagar Inscritos": "rap_inscrito", "Valor Restos A Pagar Cancelados": "rap_cancelado",
               "Valor Restos A Pagar Pagos": "rap_pago"}


class LancamentoInvalido(ValueError):
    pass


def centavos(v: Any) -> int:
    """'1.234,56', '1234.56' ou número viram centavos exatos. Texto que não é valor é erro, nunca zero."""
    if isinstance(v, bool) or v is None or str(v).strip() == "":
        raise LancamentoInvalido(f"valor ausente: {v!r}")
    s = re.sub(r"[R$\s]", "", str(v))
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return int((Decimal(s) * 100).to_integral_value())
    except InvalidOperation:
        raise LancamentoInvalido(f"valor ilegível: {v!r}") from None


@dataclass(frozen=True)
class Lancamento:
    emenda: str                      # código na fonte, ex.: 71140001
    exercicio: int                   # ano da LOA da emenda
    etapa: str
    centavos: int
    fonte: str
    documento: str                   # nota de empenho, ordem bancária, ata, arquivo
    linha: str = ""                  # posição no documento: distingue duas linhas iguais
    nivel: str = "documento"
    exercicio_financeiro: Optional[int] = None
    favorecido: str = ""             # CNPJ
    municipio: str = ""
    url: str = ""
    trecho: str = ""

    def __post_init__(self):
        if self.etapa not in ETAPAS + (ENTREGA,):
            raise LancamentoInvalido(f"etapa desconhecida: {self.etapa!r}")
        if self.nivel not in NIVEIS:
            raise LancamentoInvalido(f"nível desconhecido: {self.nivel!r}")
        if not str(self.emenda).strip() or not self.documento:
            raise LancamentoInvalido("emenda e documento são obrigatórios: valor sem prova não entra no livro")

    @property
    def identidade(self) -> Tuple:
        return (self.exercicio, self.emenda, self.etapa, self.nivel, self.exercicio_financeiro, self.fonte, self.documento,
                self.linha, self.favorecido)

    @property
    def conteudo(self) -> Tuple:
        """Igual em tudo, menos na linha."""
        return (self.exercicio, self.emenda, self.etapa, self.nivel, self.exercicio_financeiro, self.fonte, self.documento,
                self.favorecido, self.municipio, self.centavos)


def da_cgu(linha: Dict[str, Any], documento: str, url: str = "") -> List[Lancamento]:
    """Uma linha do arquivo da CGU vira um lançamento de nível `total` por etapa preenchida."""
    codigo, ano = str(linha.get("Código da Emenda") or "").strip(), str(linha.get("Ano da Emenda") or "").strip()
    if not codigo or not ano.isdigit():
        raise LancamentoInvalido("linha da CGU sem código ou ano da emenda")
    if len(codigo) == 12 and codigo.startswith(ano):
        codigo = codigo[4:]     # 4 do ano + 4 do autor + 4 do número: nas atas da bancada aparece só autor + número
    onde = "/".join(str(linha.get(c) or "").strip() for c in ("Código Município IBGE", "Código Ação", "Código Plano Orçamentário"))
    return [Lancamento(emenda=codigo, exercicio=int(ano), etapa=etapa, centavos=centavos(linha[col]), fonte="CGU", documento=documento,
                       linha=onde, nivel="total", municipio=str(linha.get("Município") or ""), url=url)
            for col, etapa in COLUNAS_CGU.items() if str(linha.get(col) or "").strip()]


def livro(lancamentos: Iterable[Lancamento]) -> Dict[str, dict]:
    """{'<exercicio>/<emenda>': {total: {etapa: centavos}, documento: {...}, desembolso, alertas, lancamentos}}"""
    unicos: Dict[Tuple, Lancamento] = {}
    alertas: Dict[str, List[dict]] = {}
    iguais: Dict[Tuple, set] = {}
    for x in lancamentos:
        chave = f"{x.exercicio}/{x.emenda}"
        velho = unicos.get(x.identidade)
        if velho and velho.centavos != x.centavos:
            alertas.setdefault(chave, []).append({"tipo": "valor_alterado_na_fonte", "etapa": x.etapa, "documento": x.documento,
                                                  "antes": velho.centavos, "depois": x.centavos})
        unicos[x.identidade] = x          # leitura mais recente da mesma linha; a anterior fica no alerta
    for x in unicos.values():
        iguais.setdefault(x.conteudo, set()).add(x.linha)
    saida: Dict[str, dict] = {}
    for x in unicos.values():
        chave = f"{x.exercicio}/{x.emenda}"
        e = saida.setdefault(chave, {"emenda": x.emenda, "exercicio": x.exercicio, "total": {}, "documento": {}, "entregas": [],
                                     "por_favorecido": {}, "alertas": alertas.get(chave, []), "lancamentos": 0})
        e["lancamentos"] += 1
        if x.etapa == ENTREGA:
            e["entregas"].append({"documento": x.documento, "url": x.url, "trecho": x.trecho})
            continue
        e[x.nivel][x.etapa] = e[x.nivel].get(x.etapa, 0) + x.centavos
        if x.favorecido:
            f = e["por_favorecido"].setdefault(x.favorecido, {"municipio": x.municipio})
            f[x.etapa] = f.get(x.etapa, 0) + x.centavos
    for conteudo, linhas in iguais.items():
        if len(linhas) > 1:
            saida[f"{conteudo[0]}/{conteudo[1]}"]["alertas"].append(
                {"tipo": "linhas_iguais_no_mesmo_documento", "etapa": conteudo[2], "documento": conteudo[6], "linhas": sorted(linhas)})
    for e in saida.values():
        _conferir(e)
    return saida


def _conferir(e: dict) -> None:
    nivel = "total" if any(k in e["total"] for k in ("pago", "rap_pago")) else "documento"
    v = e[nivel]
    e["desembolso"] = ({"centavos": v.get("pago", 0) + v.get("rap_pago", 0), "nivel": nivel, "conta": "pago + rap_pago",
                        "parcelas": {k: v[k] for k in ("pago", "rap_pago") if k in v}} if "pago" in v or "rap_pago" in v else None)
    for etapa, soma in e["documento"].items():
        if etapa in e["total"] and soma > e["total"][etapa]:
            e["alertas"].append({"tipo": "documentos_acima_do_total", "etapa": etapa, "documentos": soma, "total": e["total"][etapa]})
    for n in NIVEIS:
        for menor, maior in (("liquidado", "empenhado"), ("pago", "liquidado")):
            if menor in e[n] and maior in e[n] and e[n][menor] > e[n][maior]:
                e["alertas"].append({"tipo": "etapa_maior_que_a_anterior", "nivel": n, "etapa": menor, "valor": e[n][menor], maior: e[n][maior]})


def leitura(e: dict) -> List[str]:
    """O que se pode afirmar, em frases curtas. Etapa sem prova aparece como lacuna, não como zero."""
    def reais(c: int) -> str:
        return "R$ " + f"{c / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    frases = []
    for etapa, verbo in (("autorizado", "autorizados na lei orçamentária"), ("indicado", "indicados a beneficiários (não é pagamento)"),
                         ("empenhado", "empenhados"), ("liquidado", "liquidados")):
        v = e["total"].get(etapa, e["documento"].get(etapa))
        frases.append(f"{reais(v)} {verbo}." if v is not None else f"Lacuna: sem prova da etapa {etapa}.")
    frases.append(f"{reais(e['desembolso']['centavos'])} desembolsados ({e['desembolso']['conta']})." if e["desembolso"]
                  else "Lacuna: sem prova de pagamento.")
    frases.append(f"{len(e['entregas'])} prova(s) de entrega." if e["entregas"] else "Lacuna: sem prova de entrega; pagamento não prova entrega.")
    return frases
