#!/usr/bin/env bash
# Leitura do trecho por frase (20270141), num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"
export PGOPTIONS="-c client_min_messages=warning" PGHOST="$TMP/sock" PGPORT="${PORT:-54347}" PGUSER=postgres PGDATABASE=postgres
mkdir -p "$TMP/sock"; chown -R postgres "$TMP"
run_pg() { su postgres -s /bin/bash -c "$*"; }
run_pg "$BIN/initdb -D $TMP/data -A trust -E UTF8 --locale=C.UTF-8 >/dev/null"
run_pg "$BIN/pg_ctl -D $TMP/data -o '-c listen_addresses= -k $TMP/sock -p $PGPORT' -l $TMP/pg.log -w start >/dev/null"
trap 'run_pg "$BIN/pg_ctl -D $TMP/data -m immediate stop >/dev/null" || true; rm -rf "$TMP"' EXIT
P="psql -X -q -v ON_ERROR_STOP=1"; N="$MIG/20270141_contexto_da_afirmacao"
$P -c "create role anon; create role authenticated; create schema app_private; create schema t"
sed -n '/^create or replace function app_private.licenciamento_normalizar/,/\$f\$;/p' "$MIG/20270120_prova_licenciamento.sql" | $P
sed -n '/^create or replace/,/^end \$f\$;/p' "$MIG/20270134_cinco_situacoes_do_impacto.sql" | sed -n '/function app_private.licenciamento_ler_trecho/,/^end \$f\$;/p' | $P
$P -c "revoke all on function app_private.licenciamento_ler_trecho(text, text) from public"
if $P -f "$N.sql" 2>"$TMP/e"; then echo "FALHA: instalou sem a 20270137"; exit 1; else grep -q "instale antes a 20270137" "$TMP/e" && echo "OK: recusada sem a 20270137"; fi
$P -f "$MIG/20270137_autuacao_sem_dano.sql"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
foto "$TMP/a"; $P -f "$N.sql"; $P -f "$N.sql"; $P -f "${N}_rollback.sql"; foto "$TMP/b"
diff "$TMP/a" "$TMP/b" && echo "OK: aplicada duas vezes e, depois do rollback, esquema idêntico"
$P -f "$N.sql"
$P -c "create table t.res(n serial, nome text, ok boolean, detalhe text);
create function t.chk(p text, o boolean, d text default null) returns void language sql as \$\$ insert into t.res(nome, ok, detalhe) values (p, coalesce(o, false), d) \$\$;
create function t.ler(p_doc text, p text) returns text language sql as \$\$ select concat_ws('/', x ->> 'ocorrencia', x ->> 'sem_sugestao', x ->> 'tipo') from app_private.licenciamento_ler_trecho(p_doc, p) x \$\$;"
# as leituras já exigidas em 20270131, 20270134 e 20270137 continuam valendo
for f in 81_prova_sugerida 82_cinco_situacoes 84_autuacao_sem_dano; do sed -n "/^select t.chk('leitura/,/;\$/p" "$HERE/${f}_testes.sql"; done | $P -o /dev/null
$P -o /dev/null -f "$HERE/88_contexto_da_afirmacao_testes.sql"
$P -At -F ' | ' -c "select 'FALHA', nome, detalhe from t.res where not ok order by n"
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
