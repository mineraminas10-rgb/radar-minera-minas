#!/usr/bin/env bash
# IA para decisão do TCE (20270122), num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; M="$MIG/20261231_ia_por_carteira"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54347}"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres
mkdir -p "$TMP/sock"; chown -R postgres "$TMP" 2>/dev/null || true
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust -E UTF8 --locale=C.UTF-8 >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true; rm -rf "$TMP"' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"
$P -f "$HERE/../metas_temas/00_schema.sql" >/dev/null
$P -f "$MIG/20261226_regras_por_carteira.sql"; $P -f "$MIG/20261227_metas_temas_dossies.sql"
# só a elegibilidade da 20261013 (o resto dela é trava de lote, testada em outro lugar)
sed -n '/^create or replace function public.ia_elegibilidade_evento/,/^end \$\$;/p' "$FEITAS/20261013_ia_operacao_assistida.sql" > "$TMP/base.sql"
$P -f "$TMP/base.sql"; $P -f "$FEITAS/20261129090000_ia_elegibilidade_assistida.sql"
$P -o /dev/null -f "$HERE/00_producao.sql"
$P -f "$M.sql"; $P -o /dev/null -f "$HERE/30_m7_amostra.sql"
$P -f "$MIG/20270105_ia_m7_copam.sql"
$P -c "create table t.elig_lic as select e.id, public.ia_elegibilidade_evento_para_ia(e.id) as j from public.events e;"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
$P -f "$MIG/20270116_ia_licenciamento.sql"
sed -n '/^create or replace function public.ia_dossie_evento/,/^end \$\$;/p' "$FEITAS/20261013_ia_operacao_assistida.sql" > "$TMP/dossie.sql"; $P -f "$TMP/dossie.sql"
$P -o /dev/null -f <(sed -n "/^create function t.livre/,/^create function t.motivo/p" "$HERE/40_m7_testes.sql")
$P -o /dev/null -f <(sed -n '/^create function t.lic/,/^update public.evidencias/p' "$HERE/50_licenciamento_testes.sql")
# em produção o M6 da carteira 4 já tem a versão 1; no banco de teste ele nasce aqui
$P -c "insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt) select empresa_id, carteira_id, 'm6', 1, atualidade, prompt from public.carteira_ia where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and modulo = 'm7' and vigente;"
$P -c "update public.documentos set orgao = 'Feam' where event_id = (select id from public.events where id_evento = 'l-ok');"
$P -c "create table t.elig_regua as select id, public.ia_elegibilidade_evento_para_ia(id) as j, public.ia_dossie_evento(id) as d from public.events;"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
$P -f "$MIG/20270117_regua_licenciamento_v2.sql"; $P -f "$MIG/20270118_regua_licenciamento_v2_1.sql"
$P -c "insert into public.carteiras (id, nome, empresa_id) values ('914bc570-d828-49f2-88c6-8ac116275c8e', '5 · Fiscalização e justiça', '4a8f5089-7662-4b38-a07b-907b76428a88');"
$P -c "drop table t.elig_regua; create table t.elig_regua as select id, public.ia_elegibilidade_evento_para_ia(id) as j from public.events;"
NOVA="$MIG/20270122_ia_decisao_tce"
foto "$TMP/antes.sql"; $P -f "$NOVA.sql"; $P -f "$NOVA.sql"; $P -f "${NOVA}_rollback.sql"; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
$P -f "$NOVA.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/90_decisao_tce_testes.sql" 2> "$TMP/erros.txt" || true
TR="$MIG/20270123_ia_coleta_de_outra_carteira"
$P -c "create schema if not exists app_private; alter table public.events add column if not exists execucao_criacao_id uuid; alter table public.api_execucoes add column if not exists execucao_id uuid, add column if not exists carteira_id uuid;"
$P -f "$TR.sql"; $P -f "${TR}_rollback.sql"; $P -f "$TR.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/95_coleta_outra_carteira_testes.sql" 2>> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 500) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
