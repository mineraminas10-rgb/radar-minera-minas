create table if not exists public.fila_pre_release_manuales (
  id uuid primary key default gen_random_uuid(),
  event_id uuid not null references public.events(id),
  empresa_id uuid not null,
  usuario_id uuid not null,
  pre_release_anterior text,
  pre_release_novo text not null,
  criado_em timestamptz not null default now()
);

alter table public.fila_pre_release_manuales enable row level security;
revoke all on public.fila_pre_release_manuales from public, anon, authenticated;

create or replace function public.fila_salvar_pre_release_manual(
  p_event_id uuid,
  p_texto text,
  p_substituir boolean default false
)
returns jsonb
language plpgsql
volatile
security definer
set search_path = public, pg_catalog
as $$
declare
  uid uuid := auth.uid();
  emp uuid;
  ant text;
  st text;
begin
  if uid is null then
    raise exception 'fila_salvar_pre_release_manual: sessão obrigatória' using errcode = 'insufficient_privilege';
  end if;
  if not public.fila_pode_editar_evento(p_event_id) then
    raise exception 'fila_salvar_pre_release_manual: sem permissão para este evento' using errcode = 'insufficient_privilege';
  end if;
  if p_texto is null or char_length(btrim(p_texto)) < 40 or char_length(btrim(p_texto)) > 5000 then
    raise exception 'pre_release_manual_recusado: texto deve ter entre 40 e 5000 caracteres' using errcode = 'check_violation';
  end if;
  select e.pre_release, e.empresa_id, e.status_editorial::text
    into ant, emp, st
    from public.events e where e.id = p_event_id for update;
  if not found then
    raise exception 'pre_release_manual_recusado: evento inexistente' using errcode = 'no_data_found';
  end if;
  if st = any(array['pronto_para_publicar','publicado','arquivado','descartado']) then
    raise exception 'pre_release_manual_recusado: evento já decidido' using errcode = 'check_violation';
  end if;
  if coalesce(btrim(ant), '') <> '' and not coalesce(p_substituir, false) then
    raise exception 'pre_release_manual_recusado: evento já tem pré-release; confirme substituição' using errcode = 'check_violation';
  end if;
  update public.events set pre_release = btrim(p_texto) where id = p_event_id;
  insert into public.fila_pre_release_manuales(event_id, empresa_id, usuario_id, pre_release_anterior, pre_release_novo)
    values (p_event_id, emp, uid, ant, btrim(p_texto));
  return jsonb_build_object('ok', true, 'event_id', p_event_id, 'origem', 'manual', 'pre_release', btrim(p_texto));
end;
$$;

revoke all on function public.fila_salvar_pre_release_manual(uuid, text, boolean) from public, anon;
grant execute on function public.fila_salvar_pre_release_manual(uuid, text, boolean) to authenticated;
