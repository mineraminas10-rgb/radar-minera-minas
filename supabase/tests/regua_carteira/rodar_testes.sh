#!/usr/bin/env bash
# Homologa 20261228_sementes_regras_minera_minas_regua.sql num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção.
# Prova: entra como rascunho v2, não mexe na v1 nem em evento ou nota que já existe, repete sem duplicar e sai com o rollback.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54335}"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres
mkdir -p "$TMP/sock"; chown -R postgres "$TMP" 2>/dev/null || true
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust -E UTF8 --locale=C.UTF-8 >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true; rm -rf "$TMP"' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"; M="$MIG/20261228_sementes_regras_minera_minas_regua"; V1="$MIG/20261226_sementes_regras_minera_minas.sql"
falha() { echo "FALHA: $1"; exit 1; }
igual() { [ "$1" = "$2" ] && echo "ok    | $3" || falha "$3 (esperado '$2', veio '$1')"; }
$P -f "$HERE/../metas_temas/00_schema.sql" >/dev/null
$P -f "$MIG/20261226_regras_por_carteira.sql"
# carteiras e fontes que as sementes procuram, lidas do próprio SQL
$P -c "insert into public.empresas (nome, slug) values ('Minera Minas', 'minera-minas') on conflict do nothing"
cat "$V1" "$M.sql" | grep -E "into strict v_(cart|fonte) " | sed -E "s/.*nome = '([^']+)'.*/C \1/; s/.* id = '([^']+)'.*/F \1/" | while read -r tipo valor; do
  if [ "$tipo" = C ]; then cart="$valor"
    $P -c "insert into public.carteiras (nome, empresa_id) select '$cart', id from public.empresas e where slug = 'minera-minas' and not exists (select 1 from public.carteiras c where c.nome = '$cart' and c.empresa_id = e.id)"
  else
    $P -c "insert into public.sources (id, nome, url_base, empresa_id, carteira_id) select '$valor', 'fonte', 'https://exemplo.test', c.empresa_id, c.id from public.carteiras c join public.empresas e on e.id = c.empresa_id where e.slug = 'minera-minas' and c.nome = '$cart' on conflict do nothing"
    $P -c "insert into public.carteira_fontes (carteira_id, source_id, empresa_id) select id, '$valor', empresa_id from public.carteiras where nome = '$cart' on conflict do nothing"
  fi
done
$P -f "$V1"
$P -c "with e as (insert into public.events (id_evento, titulo_fato, status_editorial, empresa_id, carteira_id, modulo)
         select 'antigo', 'Evento do acervo', 'em_apuracao', empresa_id, id, 'M9A_anm_movimentacoes' from public.carteiras where nome = '3 · Direitos e regulação' returning id, empresa_id)
       insert into public.event_scores (event_id, empresa_id, versao_score, score_relevancia, componentes) select id, empresa_id, 'CRIT-V1.3', 45, '{\"modulo\": \"M9A\"}' from e"
foto() { $P -At -c "select md5(coalesce(string_agg(t::text, '|' order by t::text), '')) from (select r::text t from public.regras_evento r where versao = 1 union all select e::text from public.events e union all select s::text from public.event_scores s) x"; }
antes="$(foto)"
$P -f "$M.sql"; $P -f "$M.sql"
igual "$($P -At -c "select string_agg(chave || ' ' || ativo || ' ' || status_homologacao, ', ' order by chave) from public.regras_evento where versao = 2")" "acidentes-semad false rascunho, movimentacoes-anm false rascunho" "aplicada duas vezes: só dois rascunhos v2, desligados"
igual "$($P -At -c "select string_agg(distinct m.value #>> '{criticidade,parametros,versao_regra}', ',') from public.regras_evento r, jsonb_each(r.config_json -> 'modulos') m where versao = 2")" "CRIT-V2.0" "a régua inteira está dentro da regra"
igual "$(foto)" "$antes" "regras v1, eventos e notas do acervo idênticos depois da aplicação"
$P -f "${M}_rollback.sql"
igual "$($P -At -c "select count(*) from public.regras_evento where versao = 2")" "0" "rollback retira os dois rascunhos"
igual "$(foto)" "$antes" "rollback não mexe em mais nada"
$P -f "$M.sql"
$P -c "insert into public.event_scores (event_id, empresa_id, versao_score, regra_evento_id) select e.id, e.empresa_id, 'CRIT-V2.0', r.id from public.events e, public.regras_evento r where e.id_evento = 'antigo' and r.versao = 2 and r.chave = 'movimentacoes-anm'"
if $P -f "${M}_rollback.sql" 2>"$TMP/rb"; then falha "rollback apagou regra já usada"; else grep -q rollback_recusado "$TMP/rb" && echo "ok    | rollback recusado depois que a regra gerou nota"; fi
# 20261229: versão 4 da ANM (suspensão judicial por causa e consequência) entra desligada, sem tocar no que já existe
N="$MIG/20261229_sementes_regras_minera_minas_anm_contexto"
foto_n() { $P -At -c "select md5(coalesce(string_agg(t::text, '|' order by t::text), '')) from (select r::text t from public.regras_evento r where versao < 4 union all select e::text from public.events e union all select s::text from public.event_scores s) x"; }
antes="$(foto_n)"
$P -f "$N.sql"; $P -f "$N.sql"
igual "$($P -At -c "select string_agg(chave || ' ' || ativo || ' ' || status_homologacao || ' ' || (config_json #>> '{modulos,M9A,criticidade,parametros,versao_regra}'), ', ') from public.regras_evento where versao = 4")" "movimentacoes-anm false rascunho CRIT-V3.0" "aplicada duas vezes: só um rascunho v4, desligado, com a régua dentro"
igual "$(foto_n)" "$antes" "versões anteriores, eventos e notas idênticos"
$P -f "${N}_rollback.sql"
igual "$($P -At -c "select count(*) from public.regras_evento where versao = 4")" "0" "rollback retira só a v4"
igual "$(foto_n)" "$antes" "rollback da v4 não mexe em mais nada"
