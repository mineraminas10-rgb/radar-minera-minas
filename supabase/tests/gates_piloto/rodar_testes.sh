#!/usr/bin/env bash
# Travas antes do piloto (20270126 a 20270129 e 20270140) num Postgres 16 TEMPORÁRIO (socket unix, sem rede).
# Nunca toca em produção, nunca chama IA, coletor ou agente.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; MIG="$HERE/../../migrations_pendentes"; FEITAS="$HERE/../../migrations";
BIN=/usr/lib/postgresql/16/bin; TMP="$(mktemp -d)"; chmod 755 "$TMP"; PORT="${PORT:-54349}"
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
$P -o /dev/null -f "$HERE/../producao_automatica/00_producao.sql"
for m in 20270101_orcamento_ia 20270102_producao_automatica 20270103_indicadores_operacao 20270106_vinculo_na_producao; do $P -f "$MIG/$m.sql"; done
$P -o /dev/null -f "$HERE/../reavaliacao_pos_ia/00_producao.sql"
sed -n '/^create or replace function public.fila_decisao_score/,/^end \$\$;/p' "$FEITAS/20261129193000_score_prioriza_sem_excluir.sql" > "$TMP/fila.sql"; $P -f "$TMP/fila.sql"
for m in 20270107_reavaliacao_pos_ia 20270108_fila_e_estoque_pos_ia 20270113_estoque_sem_fato_incompleto; do $P -f "$MIG/$m.sql"; done
# do acompanhamento de processos (20270125) só entra o que encosta na fila: as colunas e a função que pede o recálculo
$P -c "create function app_private.editorial_agora() returns timestamptz language sql stable as 'select now()'; create table public.reavaliacoes_acompanhamento (id uuid primary key default gen_random_uuid(), empresa_id uuid, event_id uuid, atos uuid[], nota_anterior_id uuid, nota_anterior numeric, tarefa_id uuid, criada_em timestamptz, concluida_em timestamptz);"
{ grep -E '^alter table public.reavaliacoes_pos_ia ' "$MIG/20270125_acompanhamento_processos.sql"; sed -n '/^create or replace function app_private.acompanhamento_pedir_reavaliacao/,/^end \$f\$;/p' "$MIG/20270125_acompanhamento_processos.sql"; } > "$TMP/acomp.sql"; $P -f "$TMP/acomp.sql"
LOTE="20270126_ia_sem_fragmento 20270127_reavaliacao_por_carteira 20270128_prontidao_do_piloto 20270129_dia_de_simulacao_com_fonte_lida 20270140_dia_de_teste_abonado"
foto() { $BIN/pg_dump -s | grep -v '^\\\(un\)\?restrict' | sort > "$1"; }
foto "$TMP/antes.sql"
for m in $LOTE; do $P -f "$MIG/$m.sql"; $P -f "$MIG/$m.sql"; done; echo "OK: migrações aplicadas duas vezes"
for m in $(echo $LOTE | tr ' ' '\n' | tac); do $P -f "$MIG/${m}_rollback.sql"; done; foto "$TMP/volta.sql"
diff "$TMP/antes.sql" "$TMP/volta.sql" && echo "OK: depois do rollback o esquema é idêntico" || { echo "FALHA: rollback deixou diferença"; exit 1; }
for m in $LOTE; do $P -f "$MIG/$m.sql"; done
$P -o /dev/null -v ON_ERROR_STOP=0 -f "$HERE/10_testes.sql" 2> "$TMP/erros.txt" || true
for m in 20270127_reavaliacao_por_carteira 20270128_prontidao_do_piloto; do if $P -f "$MIG/${m}_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou histórico ($m)"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com uso registrado ($m)"; fi; done
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 900) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
