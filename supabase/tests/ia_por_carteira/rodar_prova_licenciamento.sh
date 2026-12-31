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
if $P -f "$MIG/20270136_prioridade_de_apuracao.sql" 2>"$TMP/ro"; then echo "FALHA: 20270136 instalou antes da 20270137"; exit 1; else grep -q "instale antes a 20270137" "$TMP/ro" && echo "OK: 20270136 recusada antes da 20270137" || { echo "FALHA: motivo errado"; exit 1; }; fi
foto "$TMP/antes_u.sql"; $P -f "$U.sql"; $P -f "$U.sql"; $P -f "${U}_rollback.sql"; foto "$TMP/volta_u.sql"
diff "$TMP/antes_u.sql" "$TMP/volta_u.sql" && echo "OK: 20270137 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270137 deixou diferença"; exit 1; }
$P -f "$U.sql"
# a regra editorial por carteira é de 20270124; aqui entram só a tabela e as funções que a prioridade de apuração usa
R="$MIG/20270124_regras_editoriais.sql"
{ sed -n '/^create table if not exists public.regras_editoriais_carteira/,/^);/p' "$R"; for f in editorial_agora editorial_config_erro editorial_regra; do sed -n "/^create or replace function app_private.$f(/,/\$f\$;/p" "$R"; done; sed -n '/^create or replace function public.regras_editoriais_salvar/,/^end \$f\$;/p' "$R"; } > "$TMP/editorial.sql"; $P -f "$TMP/editorial.sql"
$P -c "insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config) values ('4a8f5089-7662-4b38-a07b-907b76428a88', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 1, 'previa', '{\"exclusividade\": {\"sem_diferencial\": \"baixar_um_nivel\", \"busca_vale_dias\": 7}, \"situacao\": {\"dias\": 7, \"movimentacao_recente_dias\": 15, \"prazo_relevante_dias\": 30, \"dias_sensivel\": {\"CRITICO\": 1, \"ALTA\": 2, \"demais\": 3}}}');"
A="$MIG/20270136_prioridade_de_apuracao"
if $P -f "$MIG/20270138_conferencia_e_urgencia.sql" 2>"$TMP/ro"; then echo "FALHA: 20270138 instalou antes da 20270136"; exit 1; else grep -q "instale antes a 20270136" "$TMP/ro" && echo "OK: 20270138 recusada antes da 20270136" || { echo "FALHA: motivo errado"; exit 1; }; fi
foto "$TMP/antes_a.sql"; $P -c "create table public.zz_cfg as select * from public.regras_editoriais_carteira"; $P -f "$A.sql"; $P -f "$A.sql"; $P -f "${A}_rollback.sql"
[ "$($P -At -c "select count(*) from ((table public.zz_cfg except table public.regras_editoriais_carteira) union all (table public.regras_editoriais_carteira except table public.zz_cfg)) z")" = 0 ] || { echo "FALHA: rollback de 20270136 mudou a configuração"; exit 1; }
$P -c "drop table public.zz_cfg"; foto "$TMP/volta_a.sql"
diff "$TMP/antes_a.sql" "$TMP/volta_a.sql" && echo "OK: 20270136 aplicada duas vezes e, depois do rollback, esquema e configuração idênticos" || { echo "FALHA: rollback de 20270136 deixou diferença"; exit 1; }
$P -f "$A.sql"
E="$MIG/20270138_conferencia_e_urgencia"
foto "$TMP/antes_e.sql"; $P -f "$E.sql"; $P -f "$E.sql"; $P -f "${E}_rollback.sql"; foto "$TMP/volta_e.sql"
diff "$TMP/antes_e.sql" "$TMP/volta_e.sql" && echo "OK: 20270138 aplicada duas vezes e, depois do rollback, esquema idêntico" || { echo "FALHA: rollback de 20270138 deixou diferença"; exit 1; }
$P -f "$E.sql"
python3 "$HERE/paridade_licenciamento.py" > "$TMP/regras.sql"; $P -f "$TMP/regras.sql"
$P -o /dev/null -v ON_ERROR_STOP=0 -v lic=3bc3debb-3fb2-5ea9-a198-255acb0dcd28 -v aud=d1bbcf6e-1fcf-5d59-a396-6bb42f9ae8ba -f "$HERE/80_prova_licenciamento_testes.sql" -f "$HERE/81_prova_sugerida_testes.sql" -f "$HERE/82_cinco_situacoes_testes.sql" -f "$HERE/83_prioridade_apuracao_testes.sql" -f "$HERE/84_autuacao_sem_dano_testes.sql" -f "$HERE/85_24_trechos_testes.sql" -f "$HERE/86_conferencia_e_urgencia_testes.sql" 2> "$TMP/erros.txt" || true
$P -At -F ' | ' -c "select case when ok then 'ok   ' else 'FALHA' end, nome, case when ok then '' else left(coalesce(detalhe,''), 700) end from t.res order by n"
grep "ERROR" "$TMP/erros.txt" && { echo "HÁ ERRO DE SQL"; exit 1; } || true
if $P -f "${E}_rollback.sql" 2>"$TMP/re"; then echo "FALHA: rollback de 20270138 apagou conferência"; exit 1; else grep -q rollback_recusado "$TMP/re" && echo "OK: rollback de 20270138 recusado com marcação conferida"; fi
$P -c "update public.licenciamento_marcacoes set conferencia = null, nexo_evidencia_id = null, nexo_fundamento = null, consequencia = null, desdobramento_evidencia_id = null, desdobramento_data = null, desdobramento_data_origem = null"; $P -f "${E}_rollback.sql"; echo "OK: rollback de 20270138 roda sem conferência registrada"
$P -f "${A}_rollback.sql"; echo "OK: rollback de 20270136 roda com marcações e configuração salva"
$P -f "${U}_rollback.sql"; echo "OK: rollback de 20270137 roda com marcações registradas"
if $P -f "${C}_rollback.sql" 2>"$TMP/rc"; then echo "FALHA: rollback de 20270134 rodou com alegação marcada"; exit 1; else grep -q rollback_recusado "$TMP/rc" && echo "OK: rollback de 20270134 recusado com alegação marcada"; fi
if $P -f "${S}_rollback.sql" 2>"$TMP/rs"; then echo "FALHA: rollback de 20270131 rodou com previsão marcada"; exit 1; else grep -q rollback_recusado "$TMP/rs" && echo "OK: rollback de 20270131 recusado com previsão marcada"; fi
if $P -f "${NOVA}_rollback.sql" 2>"$TMP/rb"; then echo "FALHA: rollback apagou marcação"; exit 1; else grep -q rollback_recusado "$TMP/rb" && echo "OK: rollback recusado com marcação registrada"; fi
echo "== $($P -At -c "select count(*) from t.res") testes, $($P -At -c "select count(*) from t.res where not ok") falhas"
[ "$($P -At -c "select count(*) from t.res where not ok")" = 0 ]
