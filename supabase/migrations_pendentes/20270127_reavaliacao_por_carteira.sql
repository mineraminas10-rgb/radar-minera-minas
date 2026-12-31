-- RAD-107/108. A reavaliação da nota depois da IA passa a ter chave por carteira e data de início.
-- Hoje a variável RADAR_REAVALIACAO_POS_IA liga a fila inteira da empresa, da tarefa mais antiga para a mais nova: as oito de
-- calibração de 30/12/2026 seriam as primeiras consumidas. Com esta migração, só é reservada tarefa de carteira ligada e criada
-- depois da ligação. As anteriores ficam onde estão, sem marca, sem tentativa e sem exclusão.
-- Nasce sem nenhuma carteira ligada. Volta: 20270127_reavaliacao_por_carteira_rollback.sql
begin;
create table if not exists public.reavaliacao_carteira (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  versao int not null,
  vigente boolean not null default true,
  modo text not null check (modo in ('desligada','ligada')),
  valido_desde timestamptz not null,
  observacao text,
  criada_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (carteira_id, versao)
);
create unique index if not exists uq_reavaliacao_carteira_vigente on public.reavaliacao_carteira (carteira_id) where vigente;
alter table public.reavaliacao_carteira enable row level security;
revoke all on public.reavaliacao_carteira from public, anon, authenticated;
grant select on public.reavaliacao_carteira to authenticated, service_role;
drop policy if exists reavaliacao_carteira_ler on public.reavaliacao_carteira;
create policy reavaliacao_carteira_ler on public.reavaliacao_carteira for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));

-- Ligar vale daqui para a frente: não há como pedir uma data passada. Desligar para na hora e guarda o histórico.
create or replace function public.reavaliacao_carteira_salvar(p_carteira uuid, p_modo text, p_observacao text default null) returns jsonb
language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.reavaliacao_carteira; a public.reavaliacao_carteira; v_emp uuid;
begin
  if not app_private.is_master() then raise exception 'só o master liga a reavaliação' using errcode = 'insufficient_privilege'; end if;
  if coalesce(p_modo, '') not in ('desligada','ligada') then raise exception 'modo: desligada ou ligada' using errcode = 'check_violation'; end if;
  select empresa_id into v_emp from public.carteiras where id = p_carteira and ativa;
  if not found then raise exception 'carteira não encontrada ou inativa' using errcode = 'no_data_found'; end if;
  perform pg_advisory_xact_lock(hashtextextended('reavaliacao_carteira|' || p_carteira, 0));
  select * into a from public.reavaliacao_carteira where carteira_id = p_carteira and vigente;
  if a.modo is not distinct from p_modo then return to_jsonb(a); end if;   -- nada mudou: a data de início não anda
  update public.reavaliacao_carteira set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.reavaliacao_carteira (empresa_id, carteira_id, versao, modo, valido_desde, observacao)
  values (v_emp, p_carteira, coalesce((select max(versao) from public.reavaliacao_carteira where carteira_id = p_carteira), 0) + 1, p_modo, now(), p_observacao) returning * into v;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), v_emp, 'reavaliacao_carteira_salvar', 'reavaliacao_carteira', v.id::text, to_jsonb(a), to_jsonb(v));
  return to_jsonb(v);
end $f$;
revoke all on function public.reavaliacao_carteira_salvar(uuid, text, text) from public, anon;
grant execute on function public.reavaliacao_carteira_salvar(uuid, text, text) to authenticated;

create or replace function app_private.reavaliacao_liberada(p_carteira uuid, p_criada timestamptz) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select exists (select 1 from public.reavaliacao_carteira r where r.carteira_id = p_carteira and r.vigente and r.modo = 'ligada' and p_criada >= r.valido_desde)
$f$;
revoke all on function app_private.reavaliacao_liberada(uuid, timestamptz) from public;
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('public.reavaliacao_pos_ia_reservar(uuid)', 'situacao=''pendente'' and tentativas>=3 and reservada_ate<now();', 'situacao=''pendente'' and tentativas>=3 and reservada_ate<now() and app_private.reavaliacao_liberada(carteira_id,criada_em);'),
    ('public.reavaliacao_pos_ia_reservar(uuid)', 'and situacao=''pendente'' and tentativas<3 and (', 'and app_private.reavaliacao_liberada(carteira_id,criada_em) and situacao=''pendente'' and tentativas<3 and ('),
    -- desdobramento de processo acompanhado: com a chave desligada não abre recálculo (a reavaliação editorial continua, para uma pessoa);
    -- ligada, só reaproveita tarefa que a reserva aceitaria
    ('app_private.acompanhamento_pedir_reavaliacao(uuid, uuid)', 'and e.status_editorial::text not in (''publicado'',''pronto_para_publicar'',''arquivado'',''descartado'') then',
     'and app_private.reavaliacao_liberada(e.carteira_id, now()) and e.status_editorial::text not in (''publicado'',''pronto_para_publicar'',''arquivado'',''descartado'') then'),
    ('app_private.acompanhamento_pedir_reavaliacao(uuid, uuid)', 'and q.concluida_em is null order by q.criada_em desc limit 1 for update;',
     'and q.concluida_em is null and app_private.reavaliacao_liberada(q.carteira_id, q.criada_em) order by q.criada_em desc limit 1 for update;')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then continue; end if;
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
commit;
