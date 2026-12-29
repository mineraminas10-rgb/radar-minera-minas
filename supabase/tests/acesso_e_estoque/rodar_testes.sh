#!/usr/bin/env bash
# Migrações pendentes de 29/12 num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção.
# Reproduz o acesso sem login (antes), aplica, confere (depois), desfaz e compara o esquema; e mede o estoque com diversidade.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes";
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54335}"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres
mkdir -p "$TMP/sock"; chown -R postgres "$TMP" 2>/dev/null || true
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust -E UTF8 --locale=C.UTF-8 >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true; rm -rf "$TMP"' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"
$P -f "$HERE/../metas_temas/00_schema.sql" >/dev/null
$P -f "$MIG/20261226_regras_por_carteira.sql"; $P -f "$MIG/20261227_metas_temas_dossies.sql"
$P -f "$HERE/../isolamento/00_producao.sql"; $P -f "$HERE/../isolamento/05_massa.sql"; $P -f "$HERE/00_producao.sql"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
testar() { $P -o /dev/null -v ON_ERROR_STOP=0 -v fase="${2:-}" -f "$HERE/$1" 2>> "$TMP/erros.txt" || true; }
LOTE="20261229_funcoes_sem_acesso_anonimo 20261229_empresas_sem_leitura_anonima 20261229_estoque_diversidade 20261229_estoque_elegivel 20261230_relevancia_antes_da_diversidade"
testar 10_acesso.sql antes; foto "$TMP/antes.sql"
for m in $LOTE; do $P -f "$MIG/$m.sql"; $P -f "$MIG/$m.sql"; done
testar 10_acesso.sql depois
for m in $(echo $LOTE | tr " " "\n" | tac); do $P -f "$MIG/${m}_rollback.sql"; done; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
$P -f "$MIG/20261229_estoque_diversidade.sql"; testar 20_estoque.sql
$P -f "$MIG/20261229_estoque_elegivel.sql"; testar 30_elegivel.sql
$P -f "$MIG/20261230_relevancia_antes_da_diversidade.sql"; testar 40_relevancia.sql
if $P -f "$MIG/20261230_relevancia_antes_da_diversidade_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback ignorou critério em uso"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com cobertura mínima configurada"; fi
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 400) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
if $P -f "$MIG/20261229_estoque_elegivel_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou ressalva"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com ressalva registrada"; fi
if $P -f "$MIG/20261229_estoque_diversidade_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou escolha editorial"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com mínimo de temas configurado"; fi
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ] && [ "$($P -At -c "select count(*) from t.res")" = 85 ]
