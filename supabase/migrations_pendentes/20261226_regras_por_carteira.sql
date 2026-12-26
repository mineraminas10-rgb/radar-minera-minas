-- PENDENTE: não aplicar em produção sem aprovação. Desfaz com 20261226_regras_por_carteira_rollback.sql.
--
-- O que muda: só a tabela regras_evento (vazia em produção em 26/12/2026) e leituras de histórico.
--   1. Uma fonte pode ter regras em várias carteiras: a regra passa a ser validada por carteira_fontes,
--      não mais por sources.carteira_id.
--   2. Regra tem chave estável e versões. Uma versão ativa por chave e carteira.
--   3. Regra nasce desabilitada e só liga depois de homologada. Regra ligada ou já usada não é editada: cria-se versão.
--   4. Toda mudança fica em admin_auditoria.
--   5. Quem tem acesso à empresa lê regras, execuções e log de coleta; só o master escreve regra. anon perde acesso.
-- Não toca em events, event_scores, sources, carteiras nem em nenhum registro histórico.
begin;

-- 1) colunas ------------------------------------------------------------------------------------------------
alter table public.regras_evento alter column ativo set default false;
alter table public.regras_evento add column if not exists status_homologacao text not null default 'rascunho';
alter table public.regras_evento add column if not exists chave text generated always as (config_json ->> 'chave') stored;
alter table public.regras_evento add column if not exists homologada_por uuid;
alter table public.regras_evento add column if not exists homologada_em timestamptz;

do $$ begin
  if not exists (select 1 from pg_constraint where conname = 'chk_regra_status_homologacao') then
    alter table public.regras_evento add constraint chk_regra_status_homologacao
      check (status_homologacao in ('rascunho','em_homologacao','homologada','suspensa','obsoleta'));
  end if;
  if not exists (select 1 from pg_constraint where conname = 'chk_regra_ativa_homologada') then
    alter table public.regras_evento add constraint chk_regra_ativa_homologada
      check (ativo is false or status_homologacao = 'homologada');
  end if;
  -- "is not distinct from": com a chave ausente, '=' daria nulo e o check deixaria passar
  if not exists (select 1 from pg_constraint where conname = 'chk_regra_contrato') then
    alter table public.regras_evento add constraint chk_regra_contrato
      check (config_json ->> 'schema' is not distinct from 'radar-regra/1'
             and coalesce(config_json ->> 'chave', '') ~ '^[a-z0-9][a-z0-9-]{2,79}$'
             and coalesce(config_json ->> 'adaptador', '') <> '' and carteira_id is not null and versao >= 1);
  end if;
end $$;

-- 2) unicidade por carteira ---------------------------------------------------------------------------------
alter table public.regras_evento drop constraint if exists regras_evento_fonte_id_tipo_evento_subtipo_evento_versao_key;
create unique index if not exists uq_regra_carteira_chave_versao on public.regras_evento (carteira_id, chave, versao);
create unique index if not exists uq_regra_uma_versao_ativa on public.regras_evento (carteira_id, chave) where ativo;
create index if not exists idx_regra_fonte on public.regras_evento (fonte_id);

-- 3) validação ----------------------------------------------------------------------------------------------
create or replace function public.trg_regra_evento_carteira_herda_e_valida()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $function$
declare v_cart_emp uuid; v_fonte_emp uuid;
begin
  if new.carteira_id is null then  -- compatível com o comportamento anterior: herda da fonte quando ela tem uma só
    select carteira_id into new.carteira_id from public.sources where id = new.fonte_id;
  end if;
  if new.carteira_id is null then
    raise exception 'regra sem carteira: informe carteira_id' using errcode = 'check_violation';
  end if;
  select empresa_id into v_cart_emp from public.carteiras where id = new.carteira_id;
  select empresa_id into v_fonte_emp from public.sources where id = new.fonte_id;
  if v_cart_emp is null or v_cart_emp is distinct from v_fonte_emp then
    raise exception 'a carteira e a fonte da regra precisam ser da mesma empresa' using errcode = 'check_violation';
  end if;
  if not exists (select 1 from public.carteira_fontes
                  where carteira_id = new.carteira_id and source_id = new.fonte_id) then
    raise exception 'a fonte % não está autorizada na carteira %', new.fonte_id, new.carteira_id using errcode = 'check_violation';
  end if;
  return new;
end $function$;

create or replace function public.trg_regra_evento_versao_imutavel()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $function$
declare v_usada boolean;
begin
  v_usada := old.ativo or old.homologada_em is not null
             or exists (select 1 from public.events where regra_evento_id = old.id)
             or exists (select 1 from public.event_scores where regra_evento_id = old.id);
  if tg_op = 'DELETE' then
    if v_usada then
      raise exception 'regra já homologada ou usada não é apagada: suspenda ou marque como obsoleta' using errcode = 'check_violation';
    end if;
    return old;
  end if;
  if v_usada and (new.config_json, new.fonte_id, new.carteira_id, new.tipo_evento, new.versao)
                 is distinct from (old.config_json, old.fonte_id, old.carteira_id, old.tipo_evento, old.versao) then
    raise exception 'regra já homologada ou usada não é editada: crie uma nova versão' using errcode = 'check_violation';
  end if;
  if new.status_homologacao = 'homologada' and old.status_homologacao <> 'homologada' then
    new.homologada_em := now();
    new.homologada_por := auth.uid();
  end if;
  return new;
end $function$;

drop trigger if exists trg_regra_versao_imutavel on public.regras_evento;
create trigger trg_regra_versao_imutavel before update or delete on public.regras_evento
  for each row execute function public.trg_regra_evento_versao_imutavel();

-- 4) auditoria ----------------------------------------------------------------------------------------------
create or replace function public.trg_regra_evento_auditoria()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $function$
declare v_emp uuid; v_linha public.regras_evento;
begin
  if tg_op = 'UPDATE' and (to_jsonb(new) - 'updated_at') = (to_jsonb(old) - 'updated_at') then return null; end if;
  if tg_op = 'DELETE' then v_linha := old; else v_linha := new; end if;
  select empresa_id into v_emp from public.carteiras where id = v_linha.carteira_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), v_emp, 'regra_' || lower(tg_op), 'regras_evento', v_linha.id::text,
          case when tg_op <> 'INSERT' then to_jsonb(old) end, case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return null;
end $function$;

drop trigger if exists trg_regra_auditoria on public.regras_evento;
create trigger trg_regra_auditoria after insert or update or delete on public.regras_evento
  for each row execute function public.trg_regra_evento_auditoria();

-- 5) troca de versão numa única transação -------------------------------------------------------------------
create or replace function public.regra_ativar(p_regra_id uuid)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $function$
declare r public.regras_evento; v_antes uuid;
begin
  if not app_private.is_master() then
    raise exception 'só o master ativa regra' using errcode = 'insufficient_privilege';
  end if;
  select * into r from public.regras_evento where id = p_regra_id for update;
  if not found then raise exception 'regra não encontrada' using errcode = 'no_data_found'; end if;
  if r.status_homologacao <> 'homologada' then
    raise exception 'regra não homologada não pode ser ativada' using errcode = 'check_violation';
  end if;
  update public.regras_evento set ativo = false
   where carteira_id = r.carteira_id and chave = r.chave and ativo and id <> r.id returning id into v_antes;
  update public.regras_evento set ativo = true where id = r.id;
  return jsonb_build_object('ok', true, 'ativa', r.id, 'substituida', v_antes);
end $function$;
revoke all on function public.regra_ativar(uuid) from public, anon;
grant execute on function public.regra_ativar(uuid) to authenticated;

-- 6) acesso -------------------------------------------------------------------------------------------------
alter table public.regras_evento enable row level security;
revoke all on public.regras_evento, public.execucoes, public.log_coleta from anon;
revoke truncate, references, trigger on public.regras_evento, public.execucoes, public.log_coleta from authenticated;

drop policy if exists regras_evento_select_acesso on public.regras_evento;
create policy regras_evento_select_acesso on public.regras_evento for select to authenticated
  using (exists (select 1 from public.carteiras c where c.id = carteira_id and app_private.usuario_tem_acesso_empresa(c.empresa_id)));
drop policy if exists regras_evento_write_master on public.regras_evento;
create policy regras_evento_write_master on public.regras_evento for all to authenticated
  using ((select app_private.is_master())) with check ((select app_private.is_master()));
drop policy if exists execucoes_select_acesso on public.execucoes;
create policy execucoes_select_acesso on public.execucoes for select to authenticated
  using (app_private.usuario_tem_acesso_empresa(empresa_id));
drop policy if exists log_coleta_select_acesso on public.log_coleta;
create policy log_coleta_select_acesso on public.log_coleta for select to authenticated
  using (app_private.usuario_tem_acesso_empresa(empresa_id));

commit;
