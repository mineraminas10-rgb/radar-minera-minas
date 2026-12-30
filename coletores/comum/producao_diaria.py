"""Produção automática do dia: do fato novo ao pré-release que o editor revisa. Roda depois da coleta.

O que decide está no banco (supabase/migrations_pendentes/20270102_producao_automatica.sql), por carteira:
    desligado   nada acontece
    simulacao   registra o que faria; não escreve texto e não chama IA
    piloto      texto simples com os dados oficiais; IA só quando falta texto e há orçamento; o resto espera uma pessoa
Este programa só segue a fila: planeja, reserva uma tarefa, executa, encerra. Não publica, não muda status nem nota e não
aciona agente (tarefa de especialista fica esperando). O repositório é público: o resumo traz só contagens, sem título de
matéria, sem fonte e sem custo.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from typing import Callable, Dict, Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import preparar_ia  # noqa: E402

MAX_POR_RODADA = 200   # trava contra laço; os limites de verdade são os da carteira
# recusas em que a chamada nem saiu: a tarefa volta para a fila e a rodada de IA da carteira para por hoje
DEVOLVE = {"orcamento_excedido", "orcamento_ausente", "limite_atingido", "limite_ia_do_lote", "limite_ia_do_lote_atingido", "chamada_identica_em_andamento",
           "api_nao_configurada", "api_pausada", "modelo_nao_definido", "modelo_sem_preco", "credencial_ausente", "carteira_sem_prompt", "automatica_nao_autorizada"}


class NaoInstalado(Exception):
    pass


def chamar_ia(url: str, chave: str, tarefa_id: str, prompt: str, abrir: Callable = urllib.request.urlopen) -> dict:
    req = urllib.request.Request(f"{url.rstrip('/')}/functions/v1/executar-ai", method="POST",
                                 data=json.dumps({"tarefa_id": tarefa_id, "prompt": prompt}).encode(),
                                 headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json", "x-radar-rotina": "1"})
    try:
        with abrir(req, timeout=120) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:   # recusa com motivo também é resposta
        try:
            return json.loads(e.read().decode())
        except ValueError:
            return {"ok": False, "code": f"http_{e.code}"}


def desfecho_ia(r: dict) -> tuple:
    """(situação, resultado, execução, parar). Só vale como entregue o que tem rascunho."""
    ex = r.get("execucao_id")
    if r.get("ok") is True:
        resposta = r.get("resposta") or {}
        if not resposta and r.get("texto"):
            try:
                resposta = json.loads(r["texto"])
            except ValueError:
                resposta = {}
        if str((resposta.get("proposta_abordagem") or {}).get("rascunho_pre_release") or "").strip():
            return "aguardando_editor", {}, ex, False
        return "recusada", {"motivo": "a IA não encontrou prova suficiente para um texto"}, ex, False
    codigo = str(r.get("code") or "sem_resposta")
    if codigo in DEVOLVE and r.get("chamou_provider") is not True:
        return "na_fila", {"motivo": codigo}, None, True
    if codigo.startswith("pre_ia_") or codigo in ("evento_ja_analisado", "evento_ja_chamado_no_lote"):
        return "recusada", {"motivo": codigo}, None, False
    return "falhou", {"motivo": codigo}, ex if r.get("chamou_provider") is True else None, False


def rodar_carteira(rpc: Callable[[str, dict], object], ia: Callable[[str, str], dict], prompts: Dict[str, str], carteira_id: str) -> dict:
    plano = rpc("producao_planejar", {"p_carteira": carteira_id}) or {}
    feito: Counter = Counter()
    if plano.get("situacao") != "planejada" or plano.get("modo") != "piloto":
        return {"plano": plano, "feito": dict(feito)}
    for _ in range(MAX_POR_RODADA):
        t = rpc("producao_reservar", {"p_carteira": carteira_id, "p_responsavel": "texto_simples"})
        if not t:
            break
        try:
            r = rpc("producao_texto_simples", {"p_tarefa": t["id"]}) or {}
            feito[f"texto_simples:{r.get('situacao')}"] += 1
        except NaoInstalado:
            raise
        except Exception:   # uma tarefa que quebra não derruba as outras; a sequência de falhas aciona o freio no banco
            rpc("producao_encerrar", {"p_tarefa": t["id"], "p_situacao": "falhou", "p_resultado": {"motivo": "erro ao montar o texto"}})
            feito["texto_simples:falhou"] += 1
    for _ in range(MAX_POR_RODADA):
        t = rpc("producao_reservar", {"p_carteira": carteira_id, "p_responsavel": "ia"})
        if not t:
            break
        prompt = prompts.get(str((t.get("fato") or {}).get("modulo") or "").split("_")[0].lower())
        try:
            r = ia(t["id"], prompt) if prompt else {"ok": False, "code": "sem_prompt_para_o_modulo"}
        except Exception as e:
            r = {"ok": False, "code": f"sem_resposta_{type(e).__name__}"}
        situacao, resultado, execucao, parar = desfecho_ia(r)
        try:
            rpc("producao_encerrar", {"p_tarefa": t["id"], "p_situacao": situacao, "p_resultado": resultado, "p_execucao": execucao})
        except NaoInstalado:
            raise
        except Exception:   # a chamada pode ter saído e o banco sabe: a retomada da próxima rodada resolve sem chamar de novo
            situacao, parar = "sem_fechar", True
        feito[f"ia:{situacao}"] += 1
        if parar:
            feito[f"ia_parou:{resultado.get('motivo', 'sem_fechar')}"] += 1
            break
    return {"plano": plano, "feito": dict(feito)}


def resumo_md(empresa: str, carteiras: list, incidentes: dict) -> str:
    linhas = [f"## Produção automática ({empresa})", ""]
    for i, c in enumerate(carteiras, 1):
        p = c["plano"]
        partes = [f"{p.get('situacao', 'erro')}" + (f" ({p['modo']})" if p.get("modo") else "") + (f": {p['motivo']}" if p.get("motivo") else "")]
        for rotulo, d in (("criadas", p.get("criadas")), ("ficaram de fora", p.get("ficaram_fora")), ("feito", c["feito"])):
            if d:
                partes.append(f"{rotulo}: " + ", ".join(f"{k} {n}" for k, n in sorted(d.items())))
        linhas.append(f"- Carteira {i}: " + "; ".join(partes))
    novos, fechados = Counter(x["tipo"] for x in incidentes.get("novos", [])), Counter(x["tipo"] for x in incidentes.get("encerrados", []))
    linhas.append("")
    linhas.append("- Problemas novos: " + (", ".join(f"{k} {n}" for k, n in sorted(novos.items())) or "nenhum"))
    linhas.append("- Problemas resolvidos: " + (", ".join(f"{k} {n}" for k, n in sorted(fechados.items())) or "nenhum"))
    linhas.append(f"- Ainda abertos: {incidentes.get('abertos', 0)}")
    return "\n".join(linhas) + "\n"


def criar_rpc(sb) -> Callable[[str, dict], object]:
    def rpc(nome: str, params: dict):
        try:
            return sb.rpc(nome, params).execute().data
        except Exception as e:
            if "PGRST202" in str(e) or "Could not find the function" in str(e):
                raise NaoInstalado(nome) from e
            raise
    return rpc


def main() -> int:
    empresa_id: Optional[str] = os.environ.get("RADAR_EMPRESA_ID")
    if not empresa_id:
        print("[producao] BLOQUEADO: RADAR_EMPRESA_ID não definido para esta empresa.")
        return 1
    with open(preparar_ia.INDEX_HTML, encoding="utf-8") as f:
        prompts = preparar_ia.prompts_pedidos_pelo_site(f.read())
    from supabase import create_client
    url, chave = os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    sb = create_client(url, chave)
    rpc = criar_rpc(sb)
    ids = [c["id"] for c in (sb.table("carteiras").select("id, nome").eq("empresa_id", empresa_id).eq("ativa", True).order("nome").execute().data or [])]
    feitas, erros = [], 0
    try:
        for cid in ids:
            try:
                feitas.append(rodar_carteira(rpc, lambda t, p: chamar_ia(url, chave, t, p), prompts, cid))
            except NaoInstalado:
                raise
            except Exception as e:   # uma carteira com problema não para as outras
                erros += 1
                feitas.append({"plano": {"situacao": "erro", "motivo": type(e).__name__}, "feito": {}})
        incidentes = rpc("operacao_incidentes_conferir", {"p_empresa": empresa_id}) or {}
    except NaoInstalado as e:
        print(f"[producao] ainda não instalada no banco ({e}): nada foi feito.")
        return 0
    md = resumo_md(os.environ.get("RADAR_EMPRESA_NOME", "empresa"), feitas, incidentes)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md)
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
