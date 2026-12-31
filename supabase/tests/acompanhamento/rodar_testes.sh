#!/usr/bin/env bash
# Testa 20270125_acompanhamento_processos.sql num cluster Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MIG="${MIG_DIR:-$HERE/../../migrations_pendentes}"
BIN=/usr/lib/postgresql/16/bin
TMP="$(mktemp -d)"; chmod 755 "$TMP"
PORT=54351
export PGOPTIONS="-c client_min_messages=warning"
export PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres
mkdir -p "$TMP/sock"; chown -R postgres "$TMP" 2>/dev/null || true
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"
$P -f "$HERE/../fila_editorial/00_stubs.sql"; $P -o /dev/null -f "$HERE/../regras_editoriais/00_base.sql"
$P -f "$MIG/20261016_fila_editorial_travas.sql"; $P -o /dev/null -f "$HERE/../../../20261019_fila_regras_no_banco.sql"; $P -o /dev/null -f "$HERE/../regras_editoriais/05_producao.sql"; $P -f "$HERE/00_base.sql"; sed -n '/^create or replace function app_private.ordem_da_nota/,/^create or replace function app_private.enfileirar/p' "$MIG/20270107_reavaliacao_pos_ia.sql" | grep -v '^create or replace function app_private.enfileirar\|^create policy\|^drop policy\|^using (\|^ and e.empresa_id' > "$TMP/fila.sql"; $P -f "$TMP/fila.sql"; $P -o /dev/null -f "$MIG/20270124_regras_editoriais.sql"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
N="$MIG/20270125_acompanhamento_processos"
$P -c "create table t.fila_antes as select id, public.fila_item(id) as j from public.events;"
foto "$TMP/antes.sql"; $P -o /dev/null -f "$N.sql"; $P -o /dev/null -f "$N.sql"; $P -f "${N}_rollback.sql"; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
$P -o /dev/null -f "$N.sql"
S="$MIG/20270132_situacao_sugerida"; $P -f "$HERE/20_base_situacao_sugerida.sql"
foto "$TMP/antes_s.sql"; $P -f "$S.sql"; $P -f "$S.sql"; $P -f "${S}_rollback.sql"; foto "$TMP/volta_s.sql"
diff "$TMP/antes_s.sql" "$TMP/volta_s.sql" && echo "OK: 20270132 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270132 deixou diferença"; exit 1; }
$P -f "$S.sql"
V="$MIG/20270133_andamento_por_processo"
foto "$TMP/antes_v.sql"; $P -f "$V.sql"; $P -f "$V.sql"; $P -f "${V}_rollback.sql"; foto "$TMP/volta_v.sql"
diff "$TMP/antes_v.sql" "$TMP/volta_v.sql" && echo "OK: 20270133 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270133 deixou diferença"; exit 1; }
$P -f "$V.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/10_testes.sql" -f "$HERE/21_situacao_sugerida_testes.sql" -f "$HERE/22_andamento_por_processo_testes.sql" 2> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 600) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
if $P -f "${N}_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback rodou com registros"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusa quando há registros"; fi
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
