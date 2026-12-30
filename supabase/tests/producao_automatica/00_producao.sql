-- Completa a réplica com o que a operação automática usa e que existe em produção (catálogo lido em 29/12/2026). Dados fictícios.
alter table public.api_execucoes add column usuario_id uuid, add column provider text not null default 'openai', add column modelo text, add column modulo text, add column hash_chamada text,
  add column created_at timestamptz not null default now(), add column data_fim timestamptz, add column erro text, add column motivo_chamada text, add column motivo_bloqueio text, add column resposta_texto text;
alter table public.api_execucoes alter column status set default 'pendente';
create table public.empresa_api_config (id uuid primary key default gen_random_uuid(), empresa_id uuid not null, provider text not null default 'openai', ativo boolean default true, modelo_padrao text, limite_mensal_usd numeric, limite_mensal_tokens bigint, limite_diario_usd numeric);
grant all on public.empresa_api_config, public.api_execucoes to service_role;
create function t.ch(p_cart uuid, p_usd numeric, p_extra jsonb default '{}', p_hash text default null, p_op text default 'analise_editorial') returns uuid language sql as $$
  insert into public.api_execucoes (empresa_id, carteira_id, operacao, modelo, hash_chamada, metadata)
  select empresa_id, id, p_op, 'modelo-x', p_hash, case when p_usd is null then p_extra else p_extra || jsonb_build_object('reserva', jsonb_build_object('usd', p_usd, 'tokens', 1000)) end from public.carteiras where id = p_cart returning id $$;
create function t.orc(p jsonb) returns jsonb language plpgsql as $$ begin return public.ia_orcamento_salvar(p); end $$;
