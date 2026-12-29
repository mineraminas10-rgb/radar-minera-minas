"""IA assistida no horário agendado — SÓ PREPARA, SEM CUSTO (decisão da Rapha, 12/12/2026).

Roda depois dos coletores na rodada diária. NÃO chama a OpenAI, NÃO chama a edge function executar-ai, NÃO grava
nada no banco. Faz duas coisas:

  1. Versão do prompt (BLOQUEANTE): a versão que o site pede (PILOTO_PROMPT em index.html) precisa existir ativa
     no catálogo da função (supabase/functions/_shared/prompts.ts) e ter hash congelado
     (supabase/functions/tests/prompts_congelados.json). Se faltar, sai com código 1.
     Limite: isso confere o REPOSITÓRIO. Se a função implantada no Supabase está na mesma versão só se confirma
     olhando o Supabase (este script não tem como ver).
  2. Fila preparada (só leitura): por empresa, lista os eventos recentes que o servidor consideraria elegíveis
     (RPC ia_elegibilidade_eventos_para_ia, a mesma do painel, sem custo) e separa a faixa D, que só vai para a IA
     por clique humano. O resultado vai para o resumo da execução no GitHub e para um JSON.

Uso:
    python coletores/comum/preparar_ia.py --somente-prompt          # só a checagem 1 (sem banco)
    python coletores/comum/preparar_ia.py --saida fila_ia.json      # 1 + 2 (precisa de SUPABASE_URL/KEY e RADAR_EMPRESA_ID)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from typing import Dict, List, Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
INDEX_HTML = os.path.join(RAIZ, "index.html")
PROMPTS_TS = os.path.join(RAIZ, "supabase", "functions", "_shared", "prompts.ts")
CONGELADOS = os.path.join(RAIZ, "supabase", "functions", "tests", "prompts_congelados.json")

# Mesmo recorte do painel (index.html: PILOTO_MODULOS / PILOTO_RECENTES).
MODULOS = ["M6_outorgas", "M8_acidentes_ambientais", "M9A_anm_movimentacoes"]
RECENTES = 250
FAIXA_SO_CLIQUE_HUMANO = "D"


# ---------------------------------------------------------------- 1. versão do prompt
def prompts_pedidos_pelo_site(html: str) -> Dict[str, str]:
    m = re.search(r"const\s+PILOTO_PROMPT\s*=\s*\{([^}]*)\}", html)
    if not m:
        return {}
    return dict(re.findall(r"(\w+)\s*:\s*'([A-Z0-9_]+)'", m.group(1)))


def prompts_ativos_no_catalogo(ts: str) -> set:
    ativos = set()
    for linha in ts.splitlines():
        n = re.search(r"nome:\s*'([A-Z0-9_]+)'", linha)
        v = re.search(r"versao:\s*'(V\d+)'", linha)
        if n and v and re.search(r"ativo:\s*true", linha):
            ativos.add(f"{n.group(1)}_{v.group(1)}")
    return ativos


def checar_prompts(raiz: str = RAIZ) -> List[str]:
    def ler(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    erros = []
    pedidos = prompts_pedidos_pelo_site(ler(os.path.join(raiz, "index.html")))
    if not pedidos:
        return ["index.html: PILOTO_PROMPT não encontrado"]
    ativos = prompts_ativos_no_catalogo(ler(os.path.join(raiz, "supabase", "functions", "_shared", "prompts.ts")))
    congelados = json.loads(ler(os.path.join(raiz, "supabase", "functions", "tests", "prompts_congelados.json")))
    for modulo, prompt in sorted(pedidos.items()):
        if prompt not in ativos:
            erros.append(f"{modulo}: o site pede {prompt}, que não existe ativo em _shared/prompts.ts")
        if prompt not in congelados:
            erros.append(f"{modulo}: {prompt} sem hash congelado em prompts_congelados.json")
    return erros


# ---------------------------------------------------------------- 2. fila preparada (só leitura)
def faixa_do_evento(scores: List[dict]) -> Optional[str]:
    """Prioridade das linhas vigentes. Se alguma vigente diz D, trata como D (lado seguro: só clique humano)."""
    prios = {s.get("prioridade") for s in scores if s.get("prioridade")}
    if FAIXA_SO_CLIQUE_HUMANO in prios:
        return FAIXA_SO_CLIQUE_HUMANO
    return min(prios) if prios else None


def montar_fila(eventos: List[dict], elegibilidades: List[dict], scores: List[dict]) -> dict:
    por_ev: Dict[str, List[dict]] = {}
    for s in scores:
        por_ev.setdefault(s["event_id"], []).append(s)
    eleg = {e.get("event_id"): e for e in elegibilidades if isinstance(e, dict)}
    fila, so_clique, dispensados, dois_scores = [], [], 0, []
    classes = Counter()    # fato novo, desdobramento e histórico: quem classifica é o banco, com as janelas da carteira
    for ev in eventos:
        e = eleg.get(ev["id"]) or {}
        vig = por_ev.get(ev["id"], [])
        classe = (e.get("atualidade") or {}).get("classe")
        if classe:
            classes[classe] += 1
        if len({s.get("prioridade") for s in vig}) > 1:
            dois_scores.append(ev.get("id_evento") or ev["id"])
        if e.get("elegivel") is not True:
            dispensados += 1
            continue
        faixa = faixa_do_evento(vig)
        item = {"event_id": ev["id"], "id_evento": ev.get("id_evento"), "modulo": ev.get("modulo"), "faixa": faixa, "atualidade": classe,
                "ja_analisado_pela_ia": e.get("ia_sucesso_previo") is True}
        (so_clique if faixa == FAIXA_SO_CLIQUE_HUMANO else fila).append(item)
    return {"pronto_para_ia": fila, "faixa_d_so_clique_humano": so_clique, "dispensados_pre_ia": dispensados,
            "com_prioridades_diferentes": dois_scores, "lidos": len(eventos), "por_atualidade": dict(sorted(classes.items()))}


def ler_banco(sb, empresa_id: str) -> dict:
    ev = (sb.table("events").select("id, id_evento, modulo, status_editorial, created_at")
          .eq("empresa_id", empresa_id).in_("modulo", MODULOS)
          .order("created_at", desc=True).limit(RECENTES).execute().data or [])
    if not ev:
        return montar_fila([], [], [])
    ids = [e["id"] for e in ev]
    elig = sb.rpc("ia_elegibilidade_eventos_para_ia", {"p_event_ids": ids}).execute().data or []
    sc = (sb.table("event_scores").select("event_id, prioridade, estagio")
          .in_("event_id", ids).eq("vigente", True).execute().data or [])
    return montar_fila(ev, elig, sc)


def resumo_md(empresa: str, fila: dict, erros_prompt: List[str]) -> str:
    linhas = [f"## IA assistida — preparação sem custo ({empresa})", ""]
    linhas.append("Nenhuma chamada paga foi feita. A IA só roda quando alguém clica no painel.")
    linhas.append("")
    linhas.append(f"- Versão do prompt: {'OK' if not erros_prompt else 'PROBLEMA'}")
    linhas.append(f"- Eventos recentes lidos: {fila['lidos']}")
    linhas.append(f"- Prontos para a IA (fora da faixa D): {len(fila['pronto_para_ia'])}")
    linhas.append(f"- Faixa D (só com clique humano, nunca em lote): {len(fila['faixa_d_so_clique_humano'])}")
    linhas.append(f"- Dispensados pela regra pré-IA: {fila['dispensados_pre_ia']}")
    if fila["por_atualidade"]:
        linhas.append("- Atualidade: " + ", ".join(f"{k} {n}" for k, n in fila["por_atualidade"].items()))
    if fila["com_prioridades_diferentes"]:
        linhas.append(f"- Com prioridades vigentes diferentes (aguarda decisão da ordem dos scores): {len(fila['com_prioridades_diferentes'])}")
    return "\n".join(linhas) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Prepara a IA assistida sem custo (sem chamada paga, sem gravação).")
    ap.add_argument("--somente-prompt", action="store_true", help="só confere a versão do prompt (não lê o banco)")
    ap.add_argument("--empresa", default=os.environ.get("RADAR_EMPRESA_NOME", "empresa"), help="nome para o relatório")
    ap.add_argument("--saida", default=None, help="arquivo JSON com a fila preparada")
    args = ap.parse_args(argv)

    erros = checar_prompts()
    for e in erros:
        print(f"[ia] PROMPT: {e}")
    if erros:
        print("[ia] BLOQUEADO: versão do prompt pedida pelo site não existe no catálogo.")
        return 1
    print("[ia] versão do prompt OK no repositório (a função implantada precisa ser conferida no Supabase).")
    if args.somente_prompt:
        return 0

    empresa_id = os.environ.get("RADAR_EMPRESA_ID")
    if not empresa_id:
        print("[ia] BLOQUEADO: RADAR_EMPRESA_ID não definido para esta empresa.")
        return 1
    from supabase import create_client
    sb = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    fila = ler_banco(sb, empresa_id)
    md = resumo_md(args.empresa, fila, erros)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md)
    if args.saida:
        with open(args.saida, "w", encoding="utf-8") as f:
            json.dump({"empresa": args.empresa, **fila}, f, ensure_ascii=False, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
