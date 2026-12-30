#!/usr/bin/env bash
# M7 na IA assistida (PR 67): 20270105 e 20270114 num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; M="$MIG/20261231_ia_por_carteira"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54339}"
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
LOTE="20270105_ia_m7_copam 20270114_m7_prova_do_item"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
foto "$TMP/antes.sql"
for m in $LOTE; do $P -f "$MIG/$m.sql"; $P -f "$MIG/$m.sql"; done; echo "OK: migrações aplicadas duas vezes"
for m in $(echo $LOTE | tr ' ' '\n' | tac); do $P -f "$MIG/${m}_rollback.sql"; done; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
for m in $LOTE; do $P -f "$MIG/$m.sql"; done
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/40_m7_testes.sql" 2> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 500) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
$P -c "reset client_min_messages" -f "$HERE/20_m7_smoke.sql" && echo "OK: conferência da amostra (20_m7_smoke.sql)"
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
