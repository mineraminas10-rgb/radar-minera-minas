-- Completa a réplica de metas_temas/00_schema.sql com o que decide acesso em produção: funções, policies, grants e views
-- lidos do catálogo em 28/12/2026 (só leitura). Dados fictícios. Nunca aplicar em produção.
alter table public.usuarios_perfil add column ativo boolean not null default true;
alter table public.usuario_empresas add column ativo boolean not null default true;
create or replace function app_private."current_role"() returns text language sql stable security definer set search_path to 'public', 'pg_catalog' as $$
  select up.role from public.usuarios_perfil up where up.id = auth.uid() and up.ativo = true limit 1 $$;
create or replace function app_private.is_master() returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $$
  select coalesce(app_private.current_role() = 'master', false) $$;
create or replace function app_private.usuario_tem_acesso_empresa(p uuid) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $$
  select coalesce((select case up.role when 'master' then true
      when 'admin' then exists (select 1 from public.usuario_empresas ue where ue.usuario_id = up.id and ue.empresa_id = p and ue.ativo = true)
      else false end from public.usuarios_perfil up where up.id = auth.uid() and up.ativo = true), false) $$;

create type public.resposta_fechamento as enum ('confirmado','nao_localizado','requer_apuracao_humana','nao_aplicavel');
create table public.checklist_editorial (id uuid primary key default gen_random_uuid(), event_id uuid not null references public.events(id), pergunta_numero int, resposta public.resposta_fechamento, empresa_id uuid not null);

do $$ declare t text; begin
  drop policy s on public.carteiras; drop policy s on public.sources;
  foreach t in array array['events','carteiras','sources','carteira_fontes','carteira_pesos','carteira_membros','event_scores','evidencias','documentos','checklist_editorial','empresas'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('create policy %I on public.%I for select to authenticated using (app_private.usuario_tem_acesso_empresa(%s))', t || '_select_acesso', t, case t when 'empresas' then 'id' else 'empresa_id' end);
  end loop;
  foreach t in array array['events','carteiras','sources','carteira_fontes','carteira_pesos','carteira_membros','checklist_editorial'] loop
    execute format('grant select, insert, update, delete on public.%I to authenticated', t);
    execute format('create policy %I on public.%I for all to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id)) with check (app_private.usuario_tem_acesso_empresa(empresa_id))', t || '_write_acesso', t);
  end loop;
  foreach t in array array['event_scores','evidencias','documentos','empresas'] loop execute format('revoke insert, update, delete on public.%I from authenticated', t); end loop;
end $$;
revoke all on public.admin_auditoria from anon;
grant select on public.checklist_editorial to authenticated;

-- Views com o mesmo dono, a mesma origem de dados e os mesmos grants de produção.
create view public.vw_card_editor as
  with cobertura as (select ce.event_id, count(*) filter (where ce.resposta <> 'nao_aplicavel') as aplicaveis, count(*) filter (where ce.resposta = 'confirmado') as confirmados
                       from public.checklist_editorial ce group by ce.event_id)
  select e.id as event_id, e.id_evento, e.titulo_fato, s.score_normalizado as score_editorial, s.prioridade as prioridade_automatica, s.justificativa_score,
         c.aplicaveis as fechamento_aplicaveis, c.confirmados as fechamento_confirmados, e.status_editorial as decisao_editorial, e.revisao_humana
    from public.events e left join cobertura c on c.event_id = e.id left join public.event_scores s on s.event_id = e.id and s.vigente;
create view public.vw_hierarquia_configuracao as
  select emp.id as empresa_id, emp.nome as empresa_nome, c.id as carteira_id, c.nome as carteira_nome, s.id as fonte_id, s.nome as fonte_nome, re.id as regra_evento_id, re.tipo_evento, re.ativo as regra_ativa
    from public.empresas emp left join public.sources s on s.empresa_id = emp.id left join public.carteiras c on c.id = s.carteira_id left join public.regras_evento re on re.fonte_id = s.id;
create view public.events_campos_criterio as select column_name from information_schema.columns where table_schema::name = 'public' and table_name::name = 'events' order by column_name;
create view public.v_fila_decisao_score with (security_invoker = true) as select e.id as event_id, e.empresa_id, e.status_editorial::text as status_editorial from public.events e;
grant all on public.vw_card_editor, public.vw_hierarquia_configuracao, public.events_campos_criterio, public.v_fila_decisao_score to anon, authenticated, service_role;
