-- Colunas de IA lidas do catálogo de produção (29/12/2026), só o necessário. Dados fictícios.
alter table public.api_execucoes add column operacao text, add column execucao_id uuid, add column total_tokens int, add column metadata jsonb default '{}'::jsonb;
create table public.m8_acidentes_detalhe (event_id uuid, faixa_vinculo text);
grant all on public.api_execucoes, public.m8_acidentes_detalhe to service_role;
grant usage on schema t to service_role; grant all on t.res to service_role; grant usage on sequence t.res_n_seq to service_role;
insert into public.carteiras (id, nome, empresa_id) values ('a3000000-0000-0000-0000-000000000000','A3','a0000000-0000-0000-0000-000000000000');
create function t.sou(p text) returns void language sql as $$ select set_config('t.uid', p, false), set_config('t.role', 'authenticated', false); $$;
create function t.hoje() returns date language sql stable as $$ select (now() at time zone 'America/Sao_Paulo')::date $$;
-- evento em apuração com uma evidência; p_dias = idade da data do evento (null = sem data)
create function t.ev(p_id text, p_modulo text, p_dias int, p_processo text default null, p_status text default 'em_apuracao', p_cart uuid default 'a1000000-0000-0000-0000-000000000000') returns uuid language plpgsql as $$
declare v uuid;
begin
  insert into public.events (id_evento, titulo_fato, tipo_evento, status_editorial, empresa_id, carteira_id, modulo, data_evento, processo)
  values (p_id, p_id, 'concessao de lavra', p_status::public.status_editorial, coalesce((select empresa_id from public.carteiras where id = p_cart), 'a0000000-0000-0000-0000-000000000000'), p_cart, p_modulo::public.modulo_semad, t.hoje() - p_dias, p_processo) returning id into v;
  insert into public.evidencias (event_id, trecho_literal, empresa_id, campo_sustentado) values (v, 'trecho', 'a0000000-0000-0000-0000-000000000000', 'descricao_tipo_evento');
  if p_modulo like 'M8%' then insert into public.m8_acidentes_detalhe values (v, 'provavel'); end if;
  return v;
end $$;
create function t.marco(p_id text, p_tipo text, p_dias int, p_novidade boolean default false) returns void language plpgsql as $$
declare e uuid := (select id from public.events where id_evento = p_id); v uuid;
begin
  if p_novidade then insert into public.evidencias (event_id, trecho_literal, empresa_id, campo_sustentado) values (e, 'ato novo', 'a0000000-0000-0000-0000-000000000000', 'novidade_material') returning id into v; end if;
  insert into public.timeline_processual (event_id, tipo_marco, data_marco, evidencia_id, empresa_id) values (e, p_tipo, t.hoje() - p_dias, v, 'a0000000-0000-0000-0000-000000000000');
end $$;
create function t.el(p_id text) returns jsonb language sql as $$ select public.ia_elegibilidade_evento_para_ia((select id from public.events where id_evento = p_id)) $$;
create function t.classe(p_id text) returns text language sql as $$ select t.el(p_id) #>> '{atualidade,classe}' $$;
select t.ev('m6-novo', 'M6_outorgas', 10), t.ev('m6-limite', 'M6_outorgas', 30), t.ev('m6-velho', 'M6_outorgas', 31), t.ev('m6-sem-data', 'M6_outorgas', null), t.ev('m6-futuro', 'M6_outorgas', -5),
       t.ev('m6-descartado', 'M6_outorgas', 3, null, 'descartado'), t.ev('m6-reaberta-1', 'M6_outorgas', 300, 'portaria-1'), t.ev('m6-reaberta-2', 'M6_outorgas', 40, 'portaria-1'),
       t.ev('m6-outro-processo', 'M6_outorgas', 12, 'portaria-2'), t.ev('m6-mesma-semana-1', 'M6_outorgas', 14, 'portaria-3'), t.ev('m6-mesma-semana-2', 'M6_outorgas', 9, 'portaria-3'),
       t.ev('m6-processo-vazio-1', 'M6_outorgas', 200, ' '), t.ev('m6-processo-vazio-2', 'M6_outorgas', 5, ' '),
       t.ev('m9-antigo', 'M9A_anm_movimentacoes', 900), t.ev('m9-reativado', 'M9A_anm_movimentacoes', 900), t.ev('m9-rotina', 'M9A_anm_movimentacoes', 900), t.ev('m9-novidade', 'M9A_anm_movimentacoes', 900),
       t.ev('m9-futuro', 'M9A_anm_movimentacoes', 900), t.ev('m9-publicacao', 'M9A_anm_movimentacoes', 20),
       t.ev('m8-novo', 'M8_acidentes_ambientais', 4), t.ev('m8-velho', 'M8_acidentes_ambientais', 200),
       t.ev('m7', 'M7_copam_cmi', 4), t.ev('sem-carteira', 'M6_outorgas', 4, null, 'em_apuracao', null), t.ev('sem-config', 'M6_outorgas', 4, null, 'em_apuracao', 'a3000000-0000-0000-0000-000000000000');
select t.marco('m9-reativado', 'decisao', 15), t.marco('m9-rotina', 'documento', 15), t.marco('m9-novidade', 'documento', 15, true), t.marco('m9-futuro', 'decisao', -15), t.marco('m9-publicacao', 'publicacao', 17);
update public.events set data_publicacao = t.hoje() - 6 where id_evento = 'm6-sem-data';
-- outra empresa com o mesmo processo: não pode virar "já havia história"
insert into public.events (id_evento, titulo_fato, empresa_id, carteira_id, modulo, data_evento, processo, status_editorial)
values ('b-mesmo-processo', 'x', 'b0000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000000', 'M7_copam_cmi', t.hoje() - 500, 'portaria-2', 'em_apuracao');
insert into public.api_execucoes (empresa_id, event_id, operacao, status) select empresa_id, id, 'analise_editorial', 'sucesso' from public.events where id_evento in ('m6-novo', 'm9-antigo');
create table t.antes as select (select md5(string_agg(e::text, '' order by id)) from public.events e) ev, (select md5(string_agg(a::text, '' order by id)) from public.api_execucoes a) ia;
create table t.elig as select e.id, e.id_evento, public.ia_elegibilidade_evento_para_ia(e.id) j from public.events e;
