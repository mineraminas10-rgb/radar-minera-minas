"""Peças comuns aos cenários: a análise de IA é uma linha fictícia em api_execucoes. Nenhuma IA, rede ou coletor."""
import json
import os
import sys
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", "..", ".."))
sys.path[:0] = [AQUI, os.path.join(RAIZ, "coletores", "comum")]
from banco import Banco  # noqa: E402

EMP = "a0000000-0000-0000-0000-000000000000"
EMP_B = "b0000000-0000-0000-0000-000000000000"
CART = "a1000000-0000-0000-0000-000000000000"
sb = Banco()


def novo(tabela, **campos):
    return sb.table(tabela).insert(campos).execute().data[0]


def conferir(nome, ok, detalhe=None):
    sb.rodar("insert into t.res(nome, ok, detalhe) values (%s, %s, %s)", (nome, bool(ok), json.dumps(detalhe, default=str, ensure_ascii=False)))


def fonte(url, empresa=EMP, carteira=CART):
    f = novo("sources", nome="Fonte " + url, url_base=url, empresa_id=empresa, carteira_id=carteira, ativa=True, pode_comprovar=True)["id"]
    novo("carteira_fontes", carteira_id=carteira, source_id=f)
    return f


def regra(cfg, fonte_id, tipo, carteira=CART, ligada=True, versao=1):
    r = novo("regras_evento", nome=f"{tipo} {uuid.uuid4().hex[:6]}", fonte_id=fonte_id, tipo_evento=tipo, versao=versao, carteira_id=carteira, config_json=cfg, ativo=False)
    if ligada:
        ligar(r["id"])
    return r["id"]


def ligar(regra_id):
    """No banco do teste a homologação é um UPDATE direto; em produção passa pela função do master."""
    sb.rodar("alter table public.regras_evento disable trigger user")
    sb.rodar("alter table public.regras_evento enable trigger trg_reabrir_reavaliacao_pos_ia_regra")
    sb.rodar("update public.regras_evento set status_homologacao = 'homologada', ativo = true where id = %s", (regra_id,))
    sb.rodar("alter table public.regras_evento enable trigger user")


def ia(event_id, empresa=EMP, carteira=CART, ok=True, status="sucesso"):
    """Como a Edge Function: nasce pendente e termina em um único update com a validação."""
    x = sb.rodar("insert into public.api_execucoes (empresa_id, carteira_id, event_id, operacao, status, metadata) values (%s,%s,%s,'analise_editorial','pendente','{}') returning id",
                 (empresa, carteira, event_id))[0]["id"]
    sb.rodar("update public.api_execucoes set status = %s, resposta_texto = %s, metadata = metadata || %s where id = %s",
             (status, json.dumps({"score": 100, "impacto": "gravíssimo"}), {"validacao": {"ok": ok}}, x))
    return x


def tarefa(execucao):
    r = sb.rodar("select * from public.reavaliacoes_pos_ia where api_execucao_id = %s", (execucao,))
    return r[0] if r else None


def notas(event_id, vigente=True):
    return sb.rodar("select * from public.event_scores where event_id = %s and (vigente or not %s) order by created_at", (event_id, vigente))


def consumir(empresa=EMP, hoje=None):
    import reavaliacao_pos_ia
    return reavaliacao_pos_ia.consumir(sb, empresa, agora=hoje)


def vencer_reservas():
    sb.rodar("update public.reavaliacoes_pos_ia set reservada_ate = now() - interval '1 second' where reservada_ate is not null")


def parar():
    """Fecha as tarefas de um cenário para não entrarem no seguinte."""
    sb.rodar("update public.reavaliacoes_pos_ia set situacao = 'sem_alteracao', concluida_em = now(), reserva = null where concluida_em is null")
