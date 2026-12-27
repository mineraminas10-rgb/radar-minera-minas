"""Acompanha sessões e reuniões do agendamento ao resultado, sem deixar nenhuma sumir. Sem rede, sem banco e sem IA.

Seção opcional `sessao` da regra genérica:
  chave       ["id"]                    campos que identificam a sessão na fonte
  casa        "casa"                    campo com a Casa; ou casa_fixa: "CD". A Casa faz parte da chave: numa sessão
                                        conjunta, o mesmo encontro é acompanhado em separado para cada Casa
  inicio      "data"                    campo com a data (e a hora, se houver)
  situacao    "situacao"                campo com a situação informada pela fonte; ou lista de campos, comparados
                                        juntos ("N/S" para ["desconvocada", "ocorreu"])
  resultado   "resultado"               opcional: campo que prova o resultado (vazio, "N", "não", "false" e 0 não provam)
  situacoes   {"prevista": ["Convocada"], "cancelada": ["Cancelada"], "realizada": ["Encerrada"],
               "nao_realizada": ["Não Realizada"]}       nao_realizada é opcional (falta de quórum, por exemplo)

Cada leitura compara o que a fonte mostra agora com o que a leitura anterior esperava. Estados: prevista, remarcada,
cancelada_oficialmente, nao_realizada, realizada_documentos_pendentes, realizada_com_resultado, fonte_indisponivel, nao_classificada.
Conferências obrigatórias depois da sessão: fechamento, D+1 e D+3. O resultado fica em execucoes.totais.sessoes.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional

from motor_regras import data as ler_data, normalizar

CHAVES = {"chave", "casa", "casa_fixa", "inicio", "situacao", "resultado", "situacoes"}
SITUACOES = ("prevista", "cancelada", "realizada")
OPCIONAIS = ("nao_realizada",)
CONFERENCIAS = (("fechamento", 0), ("D+1", 1), ("D+3", 3))
GUARDAR_DIAS = 10      # depois disso, com tudo conferido, a sessão sai do acompanhamento (o evento continua)
FINAIS = ("cancelada_oficialmente", "nao_realizada", "realizada_com_resultado")


def _texto(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def erros(cfg: Any, campos: set) -> List[str]:
    if not isinstance(cfg, dict):
        return ["sessao: precisa ser um objeto"]
    saida = []
    if set(cfg) - CHAVES:
        saida.append(f"sessao: chaves desconhecidas {sorted(set(cfg) - CHAVES)}")
    chave = cfg.get("chave")
    if not isinstance(chave, list) or not chave or any(c not in campos for c in chave if _texto(c)) or not all(_texto(c) for c in chave):
        saida.append("sessao.chave: lista com campos lidos na captura")
    if _texto(cfg.get("casa")) == _texto(cfg.get("casa_fixa")):
        saida.append("sessao: informe casa (campo) ou casa_fixa, uma das duas")
    for k in ("casa", "inicio", "situacao", "resultado"):
        if k in ("inicio", "situacao") or k in cfg:
            v = cfg.get(k)
            if k == "situacao" and isinstance(v, list) and v and all(_texto(x) and x in campos for x in v):
                continue
            if not _texto(v) or v not in campos:
                saida.append(f"sessao.{k}: precisa ser um campo lido na captura")
    s = cfg.get("situacoes")
    if (not isinstance(s, dict) or set(s) - set(OPCIONAIS) != set(SITUACOES)
            or any(not isinstance(v, list) or not v or not all(_texto(x) for x in v) for v in s.values())):
        saida.append("sessao.situacoes: prevista, cancelada e realizada, cada uma com a lista de textos da fonte")
    return saida


def _situacao(cfg: Mapping, campos: Mapping) -> str:
    nomes = cfg["situacao"] if isinstance(cfg["situacao"], list) else [cfg["situacao"]]
    return "/".join(str(campos.get(n) if campos.get(n) is not None else "") for n in nomes)


def _tem_resultado(cfg: Mapping, campos: Mapping) -> bool:
    return bool(cfg.get("resultado")) and normalizar(campos.get(cfg["resultado"])) not in ("", "n", "nao", "false", "0")


def _classificar(cfg: Mapping, campos: Mapping) -> str:
    texto = normalizar(_situacao(cfg, campos))
    for nome in SITUACOES + OPCIONAIS:
        if texto and texto in {normalizar(x) for x in cfg["situacoes"].get(nome) or []}:
            return nome
    return "nao_classificada"


def _estado(cfg: Mapping, campos: Mapping, inicio: str, anterior: Optional[Mapping]) -> str:
    tipo = _classificar(cfg, campos)
    if tipo == "cancelada":
        return "cancelada_oficialmente"
    if tipo == "realizada":
        return "realizada_com_resultado" if _tem_resultado(cfg, campos) else "realizada_documentos_pendentes"
    if tipo == "prevista" and anterior and (anterior["inicio"] != inicio or anterior["estado"] == "remarcada"):
        return "remarcada"
    return tipo


def _conferir_prazos(item: dict, dia: Optional[date], hoje: date) -> None:
    feitas = item.setdefault("conferencias", {})
    if dia and item["estado"] not in ("cancelada_oficialmente", "nao_realizada"):
        for nome, dias in CONFERENCIAS:
            if hoje >= dia + timedelta(days=dias) and nome not in feitas:
                feitas[nome] = {"em": hoje.isoformat(), "estado": item["estado"]}


def conferir(cfg: Mapping, registros: Iterable[Mapping], anteriores: Iterable[Mapping], hoje: date, completa: bool = True) -> Dict:
    """Retrato das sessões depois desta leitura, com o que mudou e o que precisa de atenção."""
    antes = {i["chave"]: i for i in anteriores}
    itens: Dict[str, dict] = {}
    alertas: List[dict] = []

    def alerta(tipo: str, chave: str, detalhe: str) -> None:
        alertas.append({"tipo": tipo, "chave": chave, "detalhe": detalhe[:200]})

    lidos = 0
    for campos in registros:
        lidos += 1
        casa = str(cfg.get("casa_fixa") or campos.get(cfg["casa"]) or "").strip()
        partes = [str(campos.get(c) if campos.get(c) is not None else "").strip() for c in cfg["chave"]]
        inicio = str(campos.get(cfg["inicio"]) or "").strip()
        if not casa or not all(partes):
            alerta("sessao_sem_identidade", "|".join([casa, *partes]), "a fonte não informou a Casa ou o identificador")
            continue
        chave = "|".join([casa, *partes])
        velho = antes.get(chave)
        novo = {"chave": chave, "casa": casa, "inicio": inicio, "estado": _estado(cfg, campos, inicio, velho),
                "situacao_na_fonte": _situacao(cfg, campos), "conferencias": dict((velho or {}).get("conferencias") or {})}
        repetida = itens.get(chave)
        if repetida and repetida["estado"] == "realizada_com_resultado":
            novo["estado"] = "realizada_com_resultado"        # uma linha por item da pauta: basta um com resultado
        dia = ler_data(inicio)
        if novo["estado"] == "nao_classificada":
            alerta("situacao_desconhecida", chave, f"a fonte informou {novo['situacao_na_fonte']!r}, que não está em sessao.situacoes")
        elif novo["estado"] in ("prevista", "remarcada") and dia and dia < hoje:
            alerta("sessao_vencida_sem_desfecho", chave, f"era para {inicio} e a fonte ainda mostra {novo['situacao_na_fonte']!r}")
        elif novo["estado"] == "remarcada" and velho and velho["inicio"] != inicio:
            alerta("sessao_remarcada", chave, f"de {velho['inicio']} para {inicio}")
        if dia is None:
            alerta("sessao_sem_data", chave, f"data ilegível: {inicio!r}")
        _conferir_prazos(novo, dia, hoje)
        itens[chave] = novo

    for chave, velho in antes.items():
        if chave in itens:
            continue
        dia = ler_data(velho["inicio"])
        em_aberto = velho["estado"] not in FINAIS or (velho["estado"] == "realizada_com_resultado" and "D+3" not in (velho.get("conferencias") or {}))
        if velho["estado"] in FINAIS and not em_aberto or (dia and hoje > dia + timedelta(days=GUARDAR_DIAS)):
            if velho["estado"] not in FINAIS:
                alerta("sessao_encerrada_sem_resultado", chave, f"sem desfecho comprovado {GUARDAR_DIAS} dias depois de {velho['inicio']}")
            continue
        itens[chave] = {**velho, "ausente_desde": velho.get("ausente_desde") or hoje.isoformat()}
        if completa and velho["estado"] not in FINAIS:
            alerta("sessao_sumiu_da_agenda", chave, f"esperada para {velho['inicio']}; a fonte não a mostra mais, e isso não prova cancelamento")

    resumo: Dict[str, int] = {}
    for i in itens.values():
        resumo[i["estado"]] = resumo.get(i["estado"], 0) + 1
    return {"itens": [itens[k] for k in sorted(itens)], "resumo": resumo, "alertas": alertas,
            # zero só é zero quando a leitura chegou ao fim e nada era esperado
            "zero_confirmado": completa and lidos == 0 and not antes}


def fonte_fora(anteriores: Iterable[Mapping], motivo: str) -> Dict:
    """A leitura falhou: o que era esperado continua esperado, marcado como não conferido."""
    itens = [{**i, "estado": "fonte_indisponivel", "ultimo_estado": i.get("ultimo_estado") or i["estado"]} for i in anteriores]
    return {"itens": itens, "resumo": {"fonte_indisponivel": len(itens)} if itens else {}, "zero_confirmado": False,
            "alertas": [{"tipo": "fonte_indisponivel", "chave": "", "detalhe": motivo[:200]}]}


def anteriores(sb, empresa_id: str, carteira_id: str, chave_regra: str) -> List[dict]:
    """Último retrato gravado por esta regra (qualquer versão)."""
    r = (sb.table("execucoes").select("id_execucao, totais, inicio").eq("empresa_id", empresa_id).eq("carteira_id", carteira_id)
         .order("inicio", desc=True).limit(200).execute())
    for x in r.data or []:
        s = (x.get("totais") or {}).get("sessoes")
        if s and str(x.get("id_execucao") or "").startswith(f"REGRA-{chave_regra}-v"):
            return [{**{k: v for k, v in i.items() if k != "ultimo_estado"}, "estado": i.get("ultimo_estado") or i["estado"]}
                    for i in s.get("itens") or []]
    return []
