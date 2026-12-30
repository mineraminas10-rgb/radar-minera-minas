-- Rollback do gate: não apaga configuração, rascunho ou histórico.
begin;
create or replace function public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; f jsonb; c record; a jsonb; v_flag text;
begin
  v := public.ia_elegibilidade_evento_base(p_event_id);
  if v is null or coalesce(v ->> 'encontrado', 'false') <> 'true' then return v; end if;
  f := coalesce(v -> 'flags', '{}'::jsonb);
  if v ->> 'modulo' not in ('M6_outorgas', 'M8_acidentes_ambientais', 'M9A_anm_movimentacoes') then return v; end if;   -- já sai como fora_de_escopo
  select versao, atualidade into c from public.carteira_ia
   where carteira_id = (v ->> 'carteira_id')::uuid and modulo = lower(split_part(v ->> 'modulo', '_', 1)) and vigente;
  if not found then
    a := jsonb_build_object('classe', 'sem_configuracao'); v_flag := 'atualidade_sem_configuracao';
  else
    a := app_private.evento_atualidade(p_event_id, c.atualidade, (now() at time zone 'America/Sao_Paulo')::date) || jsonb_build_object('config_versao', c.versao);
    v_flag := case when a ->> 'classe' = 'sem_data' then 'sem_data_do_fato'
                   when c.atualidade -> 'classes' ? (a ->> 'classe') then null
                   when a ->> 'classe' = 'historico' then 'fato_historico'
                   else 'classe_fora_da_carteira' end;
  end if;
  if v_flag is not null then f := f || jsonb_build_object(v_flag, true); end if;
  return v || jsonb_build_object('flags', f, 'elegivel', f = '{}'::jsonb, 'atualidade', a);
end $f$;
revoke all on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) from public, anon, authenticated;
grant execute on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) to service_role;

update public.carteira_ia set vigente=false where carteira_id='3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and modulo='m7' and versao=1 and observacao='M7_DOCUMENTO_ITEM_V1 — proposta para homologação assistida' and vigente;
commit;

