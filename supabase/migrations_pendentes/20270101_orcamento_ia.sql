-- PENDENTE: não aplicada. Desfaz com 20270101_orcamento_ia_rollback.sql.
--
-- Teto de gasto de IA por empresa, carteira, agente, função e modelo (RAD-102).
--   ia_orcamentos              limites por dia e por mês, versionados. NASCE VAZIA: nenhum valor é sugerido aqui
--   trava no banco             toda chamada passa por api_execucoes antes de ir ao provedor; é nesse insert, com fila de um
--                              por vez, que o teto é conferido. Duas chamadas juntas não furam o limite
--   ia_orcamento_salvar        só o master grava; ia_orcamento_painel mostra limite, gasto e reserva
-- Sem orçamento cadastrado, a chamada feita por uma pessoa segue como hoje (limites de empresa_api_config). A chamada
-- automática é recusada até existir teto global, da empresa e da carteira.
-- Nenhuma chamada é feita, nenhuma execução já gravada é alterada.
begin;
create table if not exists public.ia_orcamentos (
  id uuid primary key default gen_random_uuid(),
  escopo text not null check (escopo in ('global','empresa','carteira','agente','funcao','modelo')),
  empresa_id uuid references public.empresas(id),
  carteira_id uuid references public.carteiras(id),
  chave text check (chave is null or chave ~ '^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$'),   -- nome do agente, da função ou do modelo
  alvo text not null generated always as (escopo || '|' || coalesce(empresa_id::text, '') || '|' || coalesce(carteira_id::text, '') || '|' || coalesce(chave, '')) stored,
  limite_dia_usd numeric(12,6) check (limite_dia_usd >= 0),
  limite_mes_usd numeric(12,6) check (limite_mes_usd >= 0),
  limite_dia_tokens bigint check (limite_dia_tokens >= 0),
  limite_mes_tokens bigint check (limite_mes_tokens >= 0),
  limite_dia_chamadas int check (limite_dia_chamadas >= 0),
  alerta_pct int not null default 80 check (alerta_pct between 1 and 100),
  versao int not null check (versao >= 1),
  vigente boolean not null default true,
  observacao text,
  criado_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (alvo, versao),
  constraint ia_orcamentos_alvo_coerente check (case escopo
    when 'global'   then empresa_id is null and carteira_id is null and chave is null
    when 'empresa'  then empresa_id is not null and carteira_id is null and chave is null
    when 'carteira' then empresa_id is not null and carteira_id is not null and chave is null
    else chave is not null and carteira_id is null end),                             -- agente, função e modelo: de todas as empresas ou de uma
  constraint ia_orcamentos_algum_limite check (coalesce(limite_dia_usd, limite_mes_usd, limite_dia_tokens, limite_mes_tokens, limite_dia_chamadas) is not null)
);
create unique index if not exists uq_ia_orcamentos_vigente on public.ia_orcamentos (alvo) where vigente;
create index if not exists idx_api_execucoes_criadas on public.api_execucoes (created_at) where status in ('pendente','sucesso','erro');

create or replace function app_private.ia_orcamento_imutavel() returns trigger language plpgsql set search_path to 'pg_catalog' as $f$
begin
  if tg_op = 'DELETE' or (to_jsonb(new) - 'vigente' - 'alvo') is distinct from (to_jsonb(old) - 'vigente' - 'alvo') then  -- alvo é coluna calculada
    raise exception 'orçamento gravado não é editado nem apagado: grave uma nova versão' using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_imutavel on public.ia_orcamentos;
create trigger trg_imutavel before update or delete on public.ia_orcamentos for each row execute function app_private.ia_orcamento_imutavel();
alter table public.ia_orcamentos enable row level security;
revoke all on public.ia_orcamentos from public, anon, authenticated;
drop policy if exists so_master on public.ia_orcamentos;
create policy so_master on public.ia_orcamentos for select to authenticated using (app_private.is_master());   -- custo só aparece para o master
grant select on public.ia_orcamentos to authenticated, service_role;

-- O que já foi gasto ou está reservado no alvo. Chamada sem custo conhecido (em andamento, ou que caiu no meio) vale a
-- reserva pessimista feita antes dela: dúvida conta como gasto, nunca como sobra.
create or replace function app_private.ia_orcamento_consumo(o public.ia_orcamentos, p_agora timestamptz default now())
returns table (dia_usd numeric, mes_usd numeric, dia_tokens bigint, mes_tokens bigint, dia_chamadas int, sem_custo int)
language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  with j as (select date_trunc('day', p_agora at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo' as dia,
                    date_trunc('month', p_agora at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo' as mes),
  x as (
    select a.created_at >= j.dia as hoje, coalesce(a.custo_estimado_usd, (a.metadata #>> '{reserva,usd}')::numeric, 0) as usd,
           case when a.total_tokens > 0 then a.total_tokens else coalesce((a.metadata #>> '{reserva,tokens}')::bigint, 0) end as tk, a.custo_estimado_usd is null as aberto
      from public.api_execucoes a, j
     where a.status in ('pendente','sucesso','erro') and a.created_at >= j.mes
       and (o.empresa_id is null or a.empresa_id = o.empresa_id) and (o.carteira_id is null or a.carteira_id = o.carteira_id)
       and case o.escopo when 'agente' then a.metadata ->> 'agente' = o.chave when 'funcao' then a.operacao = o.chave
                         when 'modelo' then coalesce(a.metadata ->> 'modelo_pedido', a.modelo) = o.chave else true end)
  select coalesce(sum(usd) filter (where hoje), 0), coalesce(sum(usd), 0), coalesce(sum(tk) filter (where hoje), 0)::bigint, coalesce(sum(tk), 0)::bigint,
         (count(*) filter (where hoje))::int, (count(*) filter (where aberto))::int from x
$f$;

-- Confere uma chamada antes de ela existir. Devolve null se cabe, ou o motivo. Quem quer garantia chama com a fila fechada (o gatilho).
create or replace function app_private.ia_orcamento_recusa(p_empresa uuid, p_carteira uuid, p_funcao text, p_modelo text, p_agente text, p_usd numeric, p_tokens bigint, p_automatica boolean)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare o public.ia_orcamentos; c record; v_falta text; v_viola text; v_tetos jsonb := '[]'::jsonb;
begin
  if p_automatica then   -- sem teto cadastrado a operação automática não gasta
    select string_agg(e, ', ' order by i) into v_falta from unnest(array['global','empresa','carteira']) with ordinality u(e, i)
     where not exists (select 1 from public.ia_orcamentos x where x.vigente and x.escopo = e and x.limite_dia_usd is not null and x.limite_mes_usd is not null
                          and (e = 'global' or x.empresa_id = p_empresa) and (e <> 'carteira' or x.carteira_id = p_carteira));
    if v_falta is not null then return jsonb_build_object('codigo', 'orcamento_ausente', 'alvo', v_falta); end if;
  end if;
  -- o limite que a empresa já tem (empresa_api_config) entra na mesma conferência: antes, duas chamadas juntas podiam passar dele
  select null::uuid as id, 'empresa' as escopo, g.empresa_id, limite_diario_usd, limite_mensal_usd, limite_mensal_tokens into c from public.empresa_api_config g where g.empresa_id = p_empresa and g.provider = 'openai';
  if found and p_usd is not null and p_tokens is not null then
    o.escopo := 'empresa'; o.empresa_id := p_empresa; o.limite_dia_usd := c.limite_diario_usd; o.limite_mes_usd := c.limite_mensal_usd; o.limite_mes_tokens := c.limite_mensal_tokens;
    select * into c from app_private.ia_orcamento_consumo(o);
    v_viola := case when c.dia_usd + p_usd > o.limite_dia_usd then 'dia_usd' when c.mes_usd + p_usd > o.limite_mes_usd then 'mes_usd' when c.mes_tokens + p_tokens > o.limite_mes_tokens then 'mes_tokens' end;
    if v_viola is not null then return jsonb_build_object('codigo', 'orcamento_excedido', 'alvo', 'empresa_api_config', 'limite', v_viola); end if;
  end if;
  for o in select * from public.ia_orcamentos x where x.vigente and (x.empresa_id is null or x.empresa_id = p_empresa) and (x.carteira_id is null or x.carteira_id = p_carteira)
             and case x.escopo when 'agente' then x.chave = p_agente when 'funcao' then x.chave = p_funcao when 'modelo' then x.chave = p_modelo else true end
            order by array_position(array['global','empresa','carteira','agente','funcao','modelo'], x.escopo) loop
    if p_usd is null or p_tokens is null then return jsonb_build_object('codigo', 'custo_sem_estimativa', 'alvo', o.escopo); end if;
    select * into c from app_private.ia_orcamento_consumo(o);
    v_viola := case when c.dia_usd + p_usd > o.limite_dia_usd then 'dia_usd' when c.mes_usd + p_usd > o.limite_mes_usd then 'mes_usd'
                    when c.dia_tokens + p_tokens > o.limite_dia_tokens then 'dia_tokens' when c.mes_tokens + p_tokens > o.limite_mes_tokens then 'mes_tokens'
                    when c.dia_chamadas + 1 > o.limite_dia_chamadas then 'dia_chamadas' end;
    if v_viola is not null then return jsonb_build_object('codigo', 'orcamento_excedido', 'alvo', o.escopo, 'limite', v_viola, 'orcamento_id', o.id); end if;
    v_tetos := v_tetos || to_jsonb(o.id);
  end loop;
  return jsonb_build_object('codigo', null, 'orcamentos', v_tetos);
end $f$;

create or replace function app_private.ia_orcamento_trava() returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare r jsonb;
begin
  if tg_op = 'UPDATE' then   -- a função regrava os metadados ao terminar: os tetos que valeram na saída ficam registrados
    if old.metadata ? 'orcamentos' and not coalesce(new.metadata, '{}'::jsonb) ? 'orcamentos' then new.metadata := coalesce(new.metadata, '{}'::jsonb) || jsonb_build_object('orcamentos', old.metadata -> 'orcamentos'); end if;
    return new;
  end if;
  if new.status <> 'pendente' then return new; end if;                 -- só a chamada que vai ao provedor
  perform pg_advisory_xact_lock(hashtextextended('ia_orcamento', 0));  -- uma por vez: o que a anterior reservou já conta para esta
  if new.hash_chamada is not null and exists (select 1 from public.api_execucoes a where a.empresa_id = new.empresa_id and a.hash_chamada = new.hash_chamada
       and a.status = 'pendente' and a.created_at > now() - interval '15 minutes') then
    raise exception 'chamada_identica_em_andamento' using errcode = '54000'; end if;
  r := app_private.ia_orcamento_recusa(new.empresa_id, new.carteira_id, new.operacao, coalesce(new.metadata ->> 'modelo_pedido', new.modelo), new.metadata ->> 'agente',
         (new.metadata #>> '{reserva,usd}')::numeric, (new.metadata #>> '{reserva,tokens}')::bigint, coalesce(new.metadata ->> 'origem', '') = 'automatica');
  if r ->> 'codigo' is not null then raise exception '%:%:%', r ->> 'codigo', r ->> 'alvo', coalesce(r ->> 'limite', '-') using errcode = '54000'; end if;
  if r -> 'orcamentos' <> '[]'::jsonb then new.metadata := coalesce(new.metadata, '{}'::jsonb) || jsonb_build_object('orcamentos', r -> 'orcamentos'); end if;
  return new;
end $f$;
drop trigger if exists trg_zz_orcamento on public.api_execucoes;       -- "zz": depois das travas de escopo e de lote, que já existem
create trigger trg_zz_orcamento before insert or update of metadata on public.api_execucoes for each row execute function app_private.ia_orcamento_trava();

create or replace function public.ia_orcamento_salvar(p jsonb) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.ia_orcamentos; a public.ia_orcamentos; v_emp uuid := (p ->> 'empresa_id')::uuid; v_cart uuid := (p ->> 'carteira_id')::uuid; v_alvo text; k text;
begin
  if not app_private.is_master() then raise exception 'só o master altera orçamento de IA' using errcode = 'insufficient_privilege'; end if;
  select x into k from jsonb_object_keys(p) x where x not in ('escopo','empresa_id','carteira_id','chave','limite_dia_usd','limite_mes_usd','limite_dia_tokens','limite_mes_tokens','limite_dia_chamadas','alerta_pct','observacao') limit 1;
  if k is not null then raise exception 'parâmetro de orçamento desconhecido: %', k using errcode = 'check_violation'; end if;
  if v_cart is not null then
    select empresa_id into v_emp from public.carteiras where id = v_cart and (v_emp is null or empresa_id = v_emp);
    if not found then raise exception 'carteira não encontrada nesta empresa' using errcode = 'no_data_found'; end if;
  end if;
  v_alvo := concat(p ->> 'escopo', '|', v_emp, '|', v_cart, '|', p ->> 'chave');
  perform pg_advisory_xact_lock(hashtextextended('ia_orcamento', 0));
  select * into a from public.ia_orcamentos where alvo = v_alvo and vigente;
  update public.ia_orcamentos set vigente = false where alvo = v_alvo and vigente;
  insert into public.ia_orcamentos (escopo, empresa_id, carteira_id, chave, limite_dia_usd, limite_mes_usd, limite_dia_tokens, limite_mes_tokens, limite_dia_chamadas, alerta_pct, versao, observacao)
  values (p ->> 'escopo', v_emp, v_cart, p ->> 'chave', (p ->> 'limite_dia_usd')::numeric, (p ->> 'limite_mes_usd')::numeric, (p ->> 'limite_dia_tokens')::bigint,
          (p ->> 'limite_mes_tokens')::bigint, (p ->> 'limite_dia_chamadas')::int, coalesce((p ->> 'alerta_pct')::int, a.alerta_pct, 80),
          coalesce((select max(versao) from public.ia_orcamentos where alvo = v_alvo), 0) + 1, p ->> 'observacao') returning * into v;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), v_emp, 'ia_orcamento_salvar', 'ia_orcamentos', v.id::text, to_jsonb(a), to_jsonb(v));
  return to_jsonb(v);
end $f$;

create or replace function public.ia_orcamento_painel() returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb;
begin
  if not (app_private.is_master() or auth.role() = 'service_role') then raise exception 'só o master vê o custo da IA' using errcode = 'insufficient_privilege'; end if;
  select coalesce(jsonb_agg(jsonb_build_object('escopo', o.escopo, 'empresa', e.nome, 'carteira', k.nome, 'chave', o.chave, 'versao', o.versao, 'alerta_pct', o.alerta_pct,
           'limites', jsonb_strip_nulls(jsonb_build_object('dia_usd', o.limite_dia_usd, 'mes_usd', o.limite_mes_usd, 'dia_tokens', o.limite_dia_tokens, 'mes_tokens', o.limite_mes_tokens, 'dia_chamadas', o.limite_dia_chamadas)),
           'usado', jsonb_build_object('dia_usd', c.dia_usd, 'mes_usd', c.mes_usd, 'dia_tokens', c.dia_tokens, 'mes_tokens', c.mes_tokens, 'dia_chamadas', c.dia_chamadas, 'chamadas_sem_custo_final', c.sem_custo),
           'uso_pct', u.pct, 'situacao', case when u.pct >= 100 then 'esgotado' when u.pct >= o.alerta_pct then 'alerta' else 'ok' end)
           order by array_position(array['global','empresa','carteira','agente','funcao','modelo'], o.escopo), e.nome, k.nome, o.chave), '[]'::jsonb) into v
    from public.ia_orcamentos o left join public.empresas e on e.id = o.empresa_id left join public.carteiras k on k.id = o.carteira_id
    cross join lateral app_private.ia_orcamento_consumo(o) c
    -- limite zero é "nada pode ser gasto": já nasce esgotado
    cross join lateral (select round(max(case when lim = 0 then 100 else 100.0 * uso / lim end)) as pct from (values (c.dia_usd, o.limite_dia_usd), (c.mes_usd, o.limite_mes_usd), (c.dia_tokens::numeric, o.limite_dia_tokens::numeric),
                 (c.mes_tokens::numeric, o.limite_mes_tokens::numeric), (c.dia_chamadas::numeric, o.limite_dia_chamadas::numeric)) z(uso, lim) where lim is not null) u
   where o.vigente;
  return v;
end $f$;

revoke all on function public.ia_orcamento_salvar(jsonb), public.ia_orcamento_painel() from public, anon;
grant execute on function public.ia_orcamento_salvar(jsonb) to authenticated;
grant execute on function public.ia_orcamento_painel() to authenticated, service_role;
revoke all on function app_private.ia_orcamento_consumo(public.ia_orcamentos, timestamptz), app_private.ia_orcamento_recusa(uuid, uuid, text, text, text, numeric, bigint, boolean),
  app_private.ia_orcamento_trava(), app_private.ia_orcamento_imutavel() from public;
commit;
