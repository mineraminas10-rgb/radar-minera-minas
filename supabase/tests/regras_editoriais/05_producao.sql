-- O que a produção tem depois de 20261019 e que a migração nova usa (lido do banco em 31/12/2026).
create or replace function public.fila_pode_editar_evento(p_event_id uuid) returns boolean language sql stable as $$ select coalesce(current_setting('t.editor', true) = 'sim', false) and exists (select 1 from public.events where id = p_event_id) $$;
create function public.fila_excecao_revisao_ativa(p uuid) returns boolean language sql stable as $$ select false $$;
create or replace function public.fila_bloqueios_por_evento(p_event_id uuid, p_pre_release text, p_status_atual text, p_revisao text, p_acao text, p_decisao jsonb, p_comp jsonb)
 returns jsonb language sql stable security definer set search_path to 'pg_catalog', 'public' as $function$
 SELECT public.fila_bloqueios_core(
   p_pre_release, p_status_atual,
   CASE WHEN public.fila_excecao_revisao_ativa(p_event_id) THEN 'Aprovada' ELSE p_revisao END,
   p_acao, p_decisao, p_comp)
$function$;
do $$ declare d text := pg_get_functiondef('public.fila_item(uuid)'::regprocedure); begin
  execute replace(d, 'public.fila_bloqueios_core(ev.pre_release', 'public.fila_bloqueios_por_evento(ev.id, ev.pre_release'); end $$;
create function t.ev(p text, p_nota numeric, p_crit text default null, p_proc text default 'PROC 1', p_cart uuid default '914bc570-d828-49f2-88c6-8ac116275c8e') returns uuid language sql as $$
  with e as (insert into public.events (id_evento, empresa_id, carteira_id, processo, pre_release, revisao_humana, data_evento, titulo_fato)
    select p, empresa_id, id, p_proc, 'texto', 'Aprovada', current_date - 5, p from public.carteiras where id = p_cart returning id),
  s as (insert into public.event_scores (event_id, estagio, score_normalizado, componentes) select id, 'final', p_nota,
    jsonb_build_object('reforcos', jsonb_build_array('x'), 'evidencia_suficiente', true) || case when p_crit is null then '{}'::jsonb else jsonb_build_object('criticidade', p_crit) end from e),
  v as (insert into public.evidencias (event_id, trecho_literal, pagina_secao) select id, 'trecho literal do documento', 'p. 1' from e)
  select id from e $$;
select t.ev('nota60', 60), t.ev('nota85', 85), t.ev('nota45', 45), t.ev('critico', 90, 'CRITICO'), t.ev('sem-processo', 60, null, null), t.ev('poder', 60, null, 'P', '00000000-0000-4000-8000-0000000000c2'),
  t.ev('outra-empresa', 60, null, 'X', '00000000-0000-4000-8000-0000000000c4'), t.ev('dois', 60), t.ev('sit', 60);
