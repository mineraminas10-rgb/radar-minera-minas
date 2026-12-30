\set A '''a0000000-0000-0000-0000-000000000000'''
\set A1 '''a1000000-0000-0000-0000-000000000000'''
delete from public.log_coleta; 
create function t.conf() returns jsonb language plpgsql as $$ begin return public.operacao_incidentes_conferir('a0000000-0000-0000-0000-000000000000'); end $$;
create function t.leitura(p_id text, p_horas numeric, p_erros int default 0, p_status text default 'concluída') returns void language sql as $$
  with x as (insert into public.execucoes (id_execucao, inicio, status_final, empresa_id, carteira_id) values (p_id, now() - make_interval(mins => (p_horas * 60)::int), p_status, 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000') returning id)
  insert into public.log_coleta (execucao_id, source_id, analisados, duplicatas_bloqueadas, identicos, erros, empresa_id) select id, 'af000000-0000-0000-0000-000000000000', 5, 2, 3, p_erros, 'a0000000-0000-0000-0000-000000000000' from x $$;
create function t.inc(p_tipo text) returns public.operacao_incidentes language sql as $$ select i from public.operacao_incidentes i where tipo = p_tipo order by aberto_em desc limit 1 $$;
select t.robo();
select t.leitura('L1', 5, 2, 'parcial');
create temp table c1 as select t.conf() j; create temp table c2 as select t.conf() j; create temp table c3 as select t.conf() j;
select t.chk('leitura com falha abre um caso só', (select count(*) from public.operacao_incidentes where tipo = 'coleta_com_falha') = 1 and (select j ->> 'novos' like '%coleta_com_falha%' from c1), (select j::text from c1));
select t.chk('repetição soma no mesmo caso e não avisa de novo', (t.inc('coleta_com_falha')).ocorrencias = 3 and (select j -> 'novos' = '[]' from c2) and (select j -> 'novos' = '[]' from c3), (select j::text from c3));
select t.leitura('L2', 1); create temp table c4 as select t.conf() j;
select t.chk('a leitura boa fecha o caso e fica como prova', (t.inc('coleta_com_falha')).encerrado_em is not null and (t.inc('coleta_com_falha')).prova_da_volta ->> 'status' = 'concluída' and (select j ->> 'encerrados' like '%coleta_com_falha%' from c4), (select j::text from c4));
update public.execucoes set inicio = now() - interval '40 hours' where id_execucao in ('L1','L2'); select t.conf();
select t.chk('fonte que parou de ser lida vira problema grave', (t.inc('fonte_sem_leitura')).gravidade = 'alta' and (t.inc('fonte_sem_leitura')).encerrado_em is null);
delete from public.log_coleta; select t.conf();
select t.chk('sem prova da volta o caso não fecha, mesmo que o sinal suma', (t.inc('fonte_sem_leitura')).encerrado_em is null);
select t.leitura('L3', 0.5); select t.conf();
select t.chk('com a leitura nova, fecha', (t.inc('fonte_sem_leitura')).encerrado_em is not null);
-- orçamento
update public.api_execucoes set created_at = created_at - interval '60 days'; update public.ia_orcamentos set vigente = false; select t.sou('00000000-0000-0000-0000-00000000000a');
select t.orc('{"escopo":"empresa","empresa_id":"a0000000-0000-0000-0000-000000000000","limite_dia_usd":0.01,"limite_mes_usd":100}'); select t.ch(:A1, 0.009); select t.robo(); select t.conf();
select t.chk('perto do teto avisa antes de travar', (t.inc('orcamento_ia')).gravidade = 'aviso' and (t.inc('orcamento_ia')).resumo like '%90%%', (t.inc('orcamento_ia'))::text);
update public.api_execucoes set created_at = created_at - interval '60 days'; select t.conf();
select t.chk('virou o dia, o aviso fecha com a medida', (t.inc('orcamento_ia')).prova_da_volta ? 'medida');
-- indicadores
create temp table ind as select x from jsonb_array_elements(public.operacao_indicadores(:A, 7) -> 'carteiras') x where x ->> 'carteira_id' = :A1;
select t.chk('indicadores batem com o que está gravado', (select (x #>> '{producao,entregues_ao_editor}')::int = (select count(*) from public.producao_tarefas where carteira_id = :A1 and situacao = 'aguardando_editor') and (x #>> '{especialistas,pedidos}')::int = (select count(*) from public.producao_tarefas where carteira_id = :A1 and responsavel = 'especialista' and modo = 'piloto')
   and (x #>> '{aproveitamento,descartadas}')::int = 1 and (x #>> '{coleta,duplicatas_evitadas}')::int = 2 and x #> '{ia,custo_usd}' is not null and x #> '{estoque,minimo}' is not null from ind), (select x::text from ind));
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('outra empresa não vê indicador nem problema', t.falha($$select public.operacao_indicadores('a0000000-0000-0000-0000-000000000000')$$) is not null and t.falha('select t.conf()') like 'só a rotina%');
insert into public.usuario_empresas values ('00000000-0000-0000-0000-00000000000b', 'a0000000-0000-0000-0000-000000000000');
select t.chk('quem não é master vê a operação, mas não o custo', (select bool_and(not x -> 'ia' ? 'custo_usd') from jsonb_array_elements(public.operacao_indicadores(:A, 7) -> 'carteiras') x));
set role authenticated; select t.chk('nem o aviso de orçamento', (select count(*) from public.operacao_incidentes where tipo = 'orcamento_ia') = 0 and (select count(*) from public.operacao_incidentes) > 0); reset role;
delete from public.usuario_empresas where usuario_id = '00000000-0000-0000-0000-00000000000b' and empresa_id = :A;
-- prontidão
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('sem teto e sem simulação suficiente não pode ir ao piloto', not (public.producao_prontidao(:A1) ->> 'pode_ir_ao_piloto')::boolean and jsonb_array_length(public.producao_prontidao(:A1) -> 'itens') = 7, public.producao_prontidao(:A1)::text);
insert into public.carteira_metas (carteira_id, empresa_id, versao) select :A1, :A, 99 where not exists (select 1 from public.carteira_metas where carteira_id = :A1 and vigente);
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome) select :A1, :A, 'tema-x', 'Tema x' where not exists (select 1 from public.carteira_temas where carteira_id = :A1);
select t.chk('com metas, temas e leitura em dia, pode simular', (public.producao_prontidao(:A1) ->> 'pode_simular')::boolean, public.producao_prontidao(:A1)::text);
