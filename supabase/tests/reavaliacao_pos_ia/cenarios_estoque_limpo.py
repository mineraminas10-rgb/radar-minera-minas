"""Estoque sem registro incompleto nem repetido (RAD-057, RAD-106). Roda depois de cenarios_estoque.py, no mesmo banco."""
from datetime import date

from comum_pos_ia import CART, EMP, conferir, novo, sb

MASTER = "00000000-0000-0000-0000-00000000000a"
sb.rodar("select set_config('t.uid', %s, false), set_config('t.role', 'authenticated', false)", (MASTER,))
sb.rodar("update public.events set status_editorial = 'arquivado' where carteira_id = %s", (CART,))
sb.rodar("update public.carteira_metas set vigente = false where carteira_id = %s", (CART,))


def evento(nome, titulo, status="liberado_para_pre_release", tipo="outorga", processo=None):
    ev = novo("events", id_evento="limpo-" + nome, titulo_fato=titulo, tipo_evento=tipo, processo=processo, data_evento=date.today().isoformat(),
              empresa_id=EMP, carteira_id=CART, status_editorial=status, pre_release="Texto" if status.startswith("liberado") else None)["id"]
    novo("evidencias", event_id=ev, empresa_id=EMP, trecho_literal="prova", campo_sustentado="x")
    return ev


def ler():
    return sb.um("select public.carteira_estoque_elegivel(%s)", CART)


def fotografia():
    return sb.um("select md5(string_agg(e::text, '|' order by id)) from public.events e where carteira_id = %s", CART)


evento("boa", "Empresa A capta água do rio B para lavra", processo="830.001/2021")
evento("sem-titular", "(titular não identificado) — indeterminado")
evento("sem-ato", "Empresa C", tipo="indeterminado")
evento("sem-titulo", " ")
foto = fotografia()
r = ler(); m = {p["id_evento"]: p["motivos"] for p in r["prontas"]}
conferir("estoque limpo: o total bruto continua o mesmo e só a matéria completa serve", (r["bruto"], r["elegivel"]) == (4, 1), r)
conferir("estoque limpo: registro sem titular, sem ato ou sem título sai com o motivo", all(m["limpo-" + n] == ["fato_incompleto"] for n in ("sem-titular", "sem-ato", "sem-titulo")), m)
evento("copia", "Empresa A capta água do rio B para lavra", status="em_apuracao", processo="830.001/2021")
evento("outro-ato", "Empresa A capta água do rio B para lavra", status="em_apuracao", processo="830.002/2021")
r = ler()
conferir("estoque limpo: candidata que repete matéria pronta não entra na reposição; outro processo entra",
         r["motivos_das_candidatas"].get("ja_ha_materia_deste_fato") == 1 and [x["id_evento"] for x in r["repor_com"]] == ["limpo-outro-ato"], r)
a, b = evento("subst-a", "Caducidade do alvará", processo="830.003/2021"), evento("subst-b", "Caducidade do alvará", processo="830.003/2021")
conferir("RAD-106: o mesmo ato gravado por substância conta uma vez", ler()["bruto"] == 5, ler())
antes = fotografia()
sb.um("select public.evento_ressalva_estoque_registrar(array[%s]::uuid[], 'fato_repetido', 'mesmo ato do evento principal')", b)
conferir("RAD-106: apontar a repetição não muda nem apaga o evento", fotografia() == antes and sb.um("select count(*) from public.events where id in (%s, %s)", a, b) == 2)
sb.um("select public.evento_ressalva_estoque_registrar(array[%s]::uuid[], 'fato_repetido', null, true)", b)
conferir("RAD-106: o apontamento pode ser retirado", sb.um("select count(*) from public.evento_ressalvas_estoque where event_id = %s and retirada_em is null", b) == 0)
