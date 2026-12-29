#!/usr/bin/env bash
# Testa 20261231_ia_por_carteira.sql num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; M="$MIG/20261231_ia_por_carteira"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54338}"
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
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
foto "$TMP/antes.sql"
$P -f "$M.sql"; $P -f "$M.sql"; echo "OK: migração aplicada duas vezes"
$P -f "${M}_rollback.sql"; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
$P -f "$M.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/10_testes.sql" 2> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 400) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
if $P -f "${M}_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou configuração alterada"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com configuração alterada"; fi
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
