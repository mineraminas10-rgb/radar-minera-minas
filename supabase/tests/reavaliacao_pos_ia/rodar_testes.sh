#!/usr/bin/env bash
# Reavaliação pós-IA (RAD-108) num Postgres 16 TEMPORÁRIO (socket unix, sem rede): coletor, executor, régua e banco juntos.
# Nunca toca em produção, nunca chama IA, coletor de rede ou agente. Precisa de psycopg2 e das dependências dos coletores
# (PYTHON=/caminho/do/venv/bin/python).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; PYTHON="${PYTHON:-python3}"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54342}"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMP/sock"; chown -R postgres "$TMP" 2>/dev/null || true
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust -E UTF8 --locale=C.UTF-8 >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true; rm -rf "$TMP"' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"
$P -f "$HERE/../metas_temas/00_schema.sql" >/dev/null
for m in 20261226_regras_por_carteira 20261227_metas_temas_dossies; do $P -f "$MIG/$m.sql"; done
sed -n '/^create or replace function public.ia_elegibilidade_evento/,/^end \$\$;/p' "$FEITAS/20261013_ia_operacao_assistida.sql" > "$TMP/base.sql"
$P -f "$TMP/base.sql"; $P -f "$FEITAS/20261129090000_ia_elegibilidade_assistida.sql"
$P -o /dev/null -f "$HERE/../ia_por_carteira/00_producao.sql"
for m in 20261229_estoque_diversidade 20261229_estoque_elegivel 20261230_relevancia_antes_da_diversidade 20261231_ia_por_carteira; do $P -f "$MIG/$m.sql"; done
$P -o /dev/null -f "$HERE/../producao_automatica/00_producao.sql"
for m in 20270101_orcamento_ia 20270102_producao_automatica 20270103_indicadores_operacao 20270106_vinculo_na_producao; do $P -f "$MIG/$m.sql"; done
$P -o /dev/null -f "$HERE/00_producao.sql"
sed -n '/^create or replace function public.fila_decisao_score/,/^end \$\$;/p' "$FEITAS/20261129193000_score_prioriza_sem_excluir.sql" > "$TMP/fila.sql"; $P -f "$TMP/fila.sql"
LOTE="20270107_reavaliacao_pos_ia 20270108_fila_e_estoque_pos_ia 20270113_estoque_sem_fato_incompleto"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
foto "$TMP/antes.sql"
for m in $LOTE; do $P -f "$MIG/$m.sql"; $P -f "$MIG/$m.sql"; done; echo "OK: migrações aplicadas duas vezes"
for m in $(echo $LOTE | tr ' ' '\n' | tac); do $P -f "$MIG/${m}_rollback.sql"; done; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
for m in $LOTE; do $P -f "$MIG/$m.sql"; done
$P -At -c "select 'FALHA: a instalação criou tarefa' from public.reavaliacoes_pos_ia limit 1"
for c in ${CENARIOS:-generica m9a m8 estoque estoque_limpo rodada desdobramento}; do (cd "$HERE" && "$PYTHON" "cenarios_$c.py") || { echo "FALHA: cenarios_$c.py parou"; ERRO=1; }; done
if $P -f "$MIG/20270107_reavaliacao_pos_ia_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou reavaliação registrada"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com reavaliação registrada"; fi
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 900) end from t.res order by n"
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ -z "${ERRO:-}" ] && [ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
