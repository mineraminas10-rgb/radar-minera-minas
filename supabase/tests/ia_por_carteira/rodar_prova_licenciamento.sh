#!/usr/bin/env bash
# Nota de licenciamento pela marcação humana (20270120), num Postgres 16 TEMPORÁRIO (socket unix, sem rede). Nunca toca em produção nem chama IA.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations"; M="$MIG/20261231_ia_por_carteira"
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54345}"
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
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
NOVA="$MIG/20270120_prova_licenciamento"
foto "$TMP/antes.sql"
$P -f "$NOVA.sql"; $P -f "$NOVA.sql"; echo "OK: migração aplicada duas vezes"
$P -f "${NOVA}_rollback.sql"; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
$P -f "$NOVA.sql"
S="$MIG/20270131_prova_sugerida"
foto "$TMP/antes_s.sql"; $P -f "$S.sql"; $P -f "$S.sql"; $P -f "${S}_rollback.sql"; foto "$TMP/volta_s.sql"
diff "$TMP/antes_s.sql" "$TMP/volta_s.sql" && echo "OK: 20270131 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270131 deixou diferença"; exit 1; }
$P -f "$S.sql"
C="$MIG/20270134_cinco_situacoes_do_impacto"
foto "$TMP/antes_c.sql"; $P -f "$C.sql"; $P -f "$C.sql"; $P -f "${C}_rollback.sql"; foto "$TMP/volta_c.sql"
diff "$TMP/antes_c.sql" "$TMP/volta_c.sql" && echo "OK: 20270134 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270134 deixou diferença"; exit 1; }
$P -f "$C.sql"
U="$MIG/20270137_autuacao_sem_dano"
foto "$TMP/antes_u.sql"; $P -f "$U.sql"; $P -f "$U.sql"; $P -f "${U}_rollback.sql"; foto "$TMP/volta_u.sql"
diff "$TMP/antes_u.sql" "$TMP/volta_u.sql" && echo "OK: 20270137 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270137 deixou diferença"; exit 1; }
$P -f "$U.sql"
python3 "$HERE/paridade_licenciamento.py" > "$TMP/regras.sql"; $P -f "$TMP/regras.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -v lic=3bc3debb-3fb2-5ea9-a198-255acb0dcd28 -v aud=d1bbcf6e-1fcf-5d59-a396-6bb42f9ae8ba -f "$HERE/80_prova_licenciamento_testes.sql" -f "$HERE/81_prova_sugerida_testes.sql" -f "$HERE/82_cinco_situacoes_testes.sql" -f "$HERE/84_autuacao_sem_dano_testes.sql" 2> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 700) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
$P -f "${U}_rollback.sql"; echo "OK: rollback de 20270137 roda com marcações registradas"
if $P -f "${C}_rollback.sql" 2>"$TMP/rc"; then echo "FALHA: rollback de 20270134 rodou com alegação marcada"; exit 1; else grep -q rollback_recusado "$TMP/rc" && echo "OK: rollback de 20270134 recusado com alegação marcada"; fi
if $P -f "${S}_rollback.sql" 2>"$TMP/rs"; then echo "FALHA: rollback de 20270131 rodou com previsão marcada"; exit 1; else grep -q rollback_recusado "$TMP/rs" && echo "OK: rollback de 20270131 recusado com previsão marcada"; fi
if $P -f "${NOVA}_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou marcação"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com marcação registrada"; fi
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
