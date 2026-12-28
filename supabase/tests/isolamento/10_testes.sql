-- Isolamento entre empresas: um registro de cada tipo por empresa e seis identidades. Roda duas vezes: antes e depois da migração das views (:fase).
create or replace function t.sou(p text) returns void language sql as $$ select set_config('t.uid', p, false), set_config('t.role', 'authenticated', false); $$;
create temp table alvos (tabela text, coluna text);
insert into alvos select unnest(array['events','carteiras','sources','carteira_fontes','carteira_pesos','carteira_membros','event_scores','evidencias','documentos','checklist_editorial',
  'execucoes','log_coleta','carteira_temas','carteira_metas','dossies_enriquecimento']), 'empresa_id';
insert into alvos values ('empresas', 'id');
grant select on alvos to authenticated, anon;

-- visão de cada identidade: quantas linhas da empresa A e da B enxerga em cada tabela
create or replace function t.vistas(p_emp uuid) returns jsonb language plpgsql as $$
declare a record; n int; r jsonb := '{}'; begin
  for a in select * from alvos loop execute format('select count(*) from public.%I where %I = $1', a.tabela, a.coluna) into n using p_emp; r := r || jsonb_build_object(a.tabela, n); end loop;
  select count(*) into n from public.regras_evento g join public.carteiras c on c.id = g.carteira_id where c.empresa_id = p_emp;
  return r || jsonb_build_object('regras_evento', n); end $$;
create or replace function t.zeradas(j jsonb) returns boolean language sql as $$ select bool_and(value::int = 0) from jsonb_each_text(j) $$;
create or replace function t.cheias(j jsonb) returns boolean language sql as $$ select bool_and(value::int > 0) from jsonb_each_text(j) $$;
\set A '\'a0000000-0000-0000-0000-000000000000\''
\set B '\'b0000000-0000-0000-0000-000000000000\''

select t.chk('massa: as duas empresas têm registro em toda tabela', t.cheias(t.vistas(:A)) and t.cheias(t.vistas(:B)), t.vistas(:A)::text || t.vistas(:B)::text);

set role authenticated;
select t.sou('00000000-0000-0000-0000-00000000000c');
select t.chk('admin da A vê tudo da A', t.cheias(t.vistas(:A)), t.vistas(:A)::text);
select t.chk('admin da A não vê nada da B', t.zeradas(t.vistas(:B)), t.vistas(:B)::text);
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('admin da B vê tudo da B', t.cheias(t.vistas(:B)), t.vistas(:B)::text);
select t.chk('admin da B não vê nada da A', t.zeradas(t.vistas(:A)), t.vistas(:A)::text);
select t.sou('00000000-0000-0000-0000-00000000000d');
select t.chk('perfil desativado não vê nada, mesmo com vínculo', t.zeradas(t.vistas(:A)) and t.zeradas(t.vistas(:B)));
select t.sou('00000000-0000-0000-0000-00000000000e');
select t.chk('vínculo desativado não vê nada', t.zeradas(t.vistas(:A)) and t.zeradas(t.vistas(:B)));
select t.sou('00000000-0000-0000-0000-0000000000ff');
select t.chk('login sem perfil não vê nada', t.zeradas(t.vistas(:A)) and t.zeradas(t.vistas(:B)));
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('master vê as duas', t.cheias(t.vistas(:A)) and t.cheias(t.vistas(:B)));

-- escrita cruzada pelo admin da A
select t.sou('00000000-0000-0000-0000-00000000000c');
with x as (update public.events set titulo_fato = 'invadido' where empresa_id = :B returning 1) select t.chk('admin da A não altera evento da B', (select count(*) from x) = 0);
with x as (delete from public.carteira_fontes where empresa_id = :B returning 1) select t.chk('admin da A não apaga vínculo da B', (select count(*) from x) = 0);
select t.chk('admin da A não cria evento na B', t.falha($$insert into public.events (id_evento, empresa_id) values ('x', 'b0000000-0000-0000-0000-000000000000')$$) like '%row-level security%');
select t.chk('admin da A não leva evento seu para a B', t.falha($$update public.events set empresa_id = 'b0000000-0000-0000-0000-000000000000' where empresa_id = 'a0000000-0000-0000-0000-000000000000'$$) like '%row-level security%');
select t.chk('admin da A não liga fonte da B à sua carteira', t.falha($$insert into public.carteira_fontes (carteira_id, source_id, empresa_id) values ('a1000000-0000-0000-0000-000000000000', 'bf000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000')$$) like '%fonte_de_outra_empresa%');
select t.chk('admin da A não põe evento da B na sua carteira', t.falha($$insert into public.carteira_membros (carteira_id, event_id, empresa_id) values ('a1000000-0000-0000-0000-000000000000', 'be000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000')$$) like '%evento_de_outra_empresa%');
select t.chk('score, evidência e documento não aceitam escrita pelo site', t.falha('update public.event_scores set score_bruto = 1') like '%permission%' and t.falha('delete from public.evidencias') like '%permission%' and t.falha('delete from public.documentos') like '%permission%');
select t.chk('só o master ativa regra', t.falha($$select public.regra_ativar('ae000000-0000-0000-0000-000000000000')$$) like '%master%');
with x as (update public.regras_evento set nome = 'x' returning 1) select t.chk('admin não edita regra, nem a da própria empresa', (select count(*) from x) = 0);
select t.chk('indicadores da B são recusados ao admin da A', t.falha($$select public.carteira_indicadores('b1000000-0000-0000-0000-000000000000')$$) like '%sem acesso%');
select t.chk('acervo da B é recusado ao admin da A', t.falha($$select public.carteira_reabastecimento('b1000000-0000-0000-0000-000000000000')$$) like '%sem acesso%');
reset role;

-- views: é aqui que produção falha hoje
select set_config('t.fase', :'fase', false);
create or replace function t.quer(p_nome text, p_seguro boolean) returns void language plpgsql as $$ begin
  if current_setting('t.fase') = 'antes' then perform t.chk('ANTES, falha reproduzida: ' || p_nome, not p_seguro); else perform t.chk('DEPOIS: ' || p_nome, p_seguro); end if; end $$;
set role authenticated;
select t.quer('admin da A não vê card da B', (select count(*) from public.vw_card_editor where event_id = 'be000000-0000-0000-0000-000000000000') = 0);
select t.quer('admin da A não vê configuração da B', (select count(*) from public.vw_hierarquia_configuracao where empresa_id = :B) = 0);
select t.chk('admin da A continua vendo os próprios cards e configuração', (select count(*) from public.vw_card_editor where event_id = 'ab000000-0000-0000-0000-000000000000') = 1 and (select count(*) from public.vw_hierarquia_configuracao where empresa_id = :A) > 0);
select t.chk('a tela de carteiras continua listando as colunas de events', (select count(*) from public.events_campos_criterio) > 40);
reset role;
select set_config('t.uid', '', false);
set role anon;
select t.quer('sem login não lê vw_card_editor', coalesce(t.falha('select 1 from public.vw_card_editor') like '%permission%', false));
select t.quer('sem login não lê vw_hierarquia_configuracao', coalesce(t.falha('select 1 from public.vw_hierarquia_configuracao') like '%permission%', false));
select t.chk('sem login não lê nenhuma tabela com dado de empresa', (select bool_and(coalesce(t.falha(format('select 1 from public.%I', a.tabela)) like '%permission%', false)) from alvos a) and t.falha('select 1 from public.regras_evento') like '%permission%');
select t.chk('sem login não executa função de carteira nem ativa regra', t.falha($$select public.carteira_indicadores('a1000000-0000-0000-0000-000000000000')$$) like '%permission%' and t.falha($$select public.regra_ativar('ae000000-0000-0000-0000-000000000000')$$) like '%permission%');
reset role;
