#!/usr/bin/env bash
# Orçamento de IA, produção automática e indicadores num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em
# produção, nunca chama IA, nunca aciona agente.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54341}"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT=$PORT PGUSER=postgres PGDATABASE=postgres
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
$P -o /dev/null -f "$HERE/00_producao.sql"
LOTE="${LOTE:-20270101_orcamento_ia 20270102_producao_automatica 20270103_indicadores_operacao 20270106_vinculo_na_producao}"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
testar() { $P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/$1" 2>> "$TMP/erros.txt" || true; }
foto "$TMP/antes.sql"
for m in $LOTE; do $P -f "$MIG/$m.sql"; $P -f "$MIG/$m.sql"; done; echo "OK: migrações aplicadas duas vezes"
for m in $(echo $LOTE | tr ' ' '\n' | tac); do $P -f "$MIG/${m}_rollback.sql"; done; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
for m in $LOTE; do $P -f "$MIG/$m.sql"; done
for f in "$HERE"/[1-9]0_*.sql; do testar "$(basename "$f")"; done
# duas chamadas ao mesmo tempo, com espaço para uma só
$P -o /dev/null -c "update public.api_execucoes set created_at = created_at - interval '70 days'; select t.sou('00000000-0000-0000-0000-00000000000a'); update public.ia_orcamentos set vigente = false; select t.orc('{\"escopo\":\"global\",\"limite_dia_usd\":0.10,\"limite_mes_usd\":1}')"
for i in $(seq 8); do $P -o /dev/null -c "begin; select t.ch('a1000000-0000-0000-0000-000000000000', 0.06); select pg_sleep(0.2); commit" 2>>"$TMP/corrida" & done; wait || true
$P -o /dev/null -c "select t.chk('oito chamadas ao mesmo tempo, espaço para uma: passa uma', (select count(*) from public.api_execucoes where created_at > now() - interval '1 hour') = 1, (select count(*)::text from public.api_execucoes where created_at > now() - interval '1 hour'))"
for m in $LOTE; do if $P -f "$MIG/${m}_rollback.sql" 2>"$TMP/rb"; then grep -q "não guarda decisão" "$MIG/${m}_rollback.sql" || { echo "FALHA: $m apagou decisão registrada"; exit 1; }; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com uso registrado ($m)"; fi; done
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 900) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
