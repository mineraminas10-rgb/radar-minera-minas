#!/usr/bin/env bash
# Régua V2 da carteira 4: 20270117 sobre 20270116, num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; M="$MIG/20261231_ia_por_carteira"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54342}"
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
NOVA="$MIG/20270117_regua_licenciamento_v2"
foto "$TMP/antes.sql"
$P -f "$NOVA.sql"; $P -f "$NOVA.sql"; echo "OK: migração aplicada duas vezes"
$P -f "${NOVA}_rollback.sql"; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
[ "$($P -At -c "select count(*) from public.carteira_ia where vigente and versao = 1 and modulo in ('m1','m5','m6','m7')")" = 4 ] && echo "OK: rollback religa a versão 1"
$P -f "$NOVA.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/60_regua_testes.sql" 2> "$TMP/erros.txt" || true
AJ="$MIG/20270118_regua_licenciamento_v2_1"
$P -c "create table t.v2 as select * from public.carteira_ia;"
$P -f "$AJ.sql"; $P -f "$AJ.sql"; $P -f "${AJ}_rollback.sql"
[ "$($P -At -c "select count(*) from public.carteira_ia c join t.v2 v using (id) where c.vigente = v.vigente and c.prompt = v.prompt")" = "$($P -At -c "select count(*) from t.v2")" ] && echo "OK: o retorno do ajuste religa a V2 sem mudar texto" || { echo "FALHA: retorno do ajuste"; exit 1; }
$P -f "$AJ.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/70_regua_ajuste_testes.sql" 2>> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 500) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
