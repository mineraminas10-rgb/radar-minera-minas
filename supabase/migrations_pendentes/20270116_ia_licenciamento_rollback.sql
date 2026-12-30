-- Volta a elegibilidade para a versão de 20270105 e desliga o texto de M1 e M5. Não apaga configuração, análise ou histórico.
begin;
create or replace function public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; f jsonb; c record; a jsonb; v_flag text; e record;
begin
  v := public.ia_elegibilidade_evento_base(p_event_id);
  if v is null or coalesce(v ->> 'encontrado', 'false') <> 'true' then return v; end if;
  f := coalesce(v -> 'flags', '{}'::jsonb);
  if v ->> 'modulo' not in ('M6_outorgas', 'M7_copam_cmi', 'M8_acidentes_ambientais', 'M9A_anm_movimentacoes') then return v; end if;
  if v ->> 'modulo' = 'M7_copam_cmi' then
    select id, empresa_id, carteira_id, pre_release, status_editorial::text as status_editorial
      into e from public.events where id = p_event_id;
    -- Nunca reabrir matéria concluída, descartada ou de outra carteira.
    if not found or e.status_editorial not in ('novo','em_apuracao') then return v; end if;
    f := f - 'fora_de_escopo'; -- apenas a exclusão genérica de módulo da função-base
    if nullif(btrim(e.pre_release),'') is not null or coalesce(v ->> 'ia_sucesso_previo','false') = 'true' then
      f := f || '{"enriquecimento_ja_concluido":true}'::jsonb;
    end if;
    if exists (select 1 from public.api_execucoes x where x.event_id=e.id and x.empresa_id=e.empresa_id and x.operacao='analise_editorial' and x.status in ('pendente','sucesso','erro')) then
      f := f || '{"registro_identico":true}'::jsonb;
    end if;
    -- Uma agenda, a existência de um arquivo e uma decisão de outra reunião NÃO são prova do item.
    -- O extrator/revisor deve registrar a evidência específica com página e trecho original.
    if not exists (
      select 1 from public.evidencias ev join public.documentos d on d.id=ev.documento_id
       where ev.event_id=e.id and d.event_id=e.id and ev.empresa_id=e.empresa_id and d.empresa_id=e.empresa_id
         and not coalesce(ev.superseded,false) and not coalesce(d.superseded,false)
         and d.url like 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/%'
         and d.data_documento <= (now() at time zone 'America/Sao_Paulo')::date
         and nullif(btrim(ev.trecho_literal),'') is not null and nullif(btrim(ev.pagina_secao),'') is not null
         and ((ev.campo_sustentado='parecer_item_material' and d.tipo='documento_item_pauta')
           or (ev.campo_sustentado='decisao_item_copam' and d.tipo in ('documento_item_pauta','decisao_copam')))
    ) then
      f := f || '{"bloqueado_por_falta_de_documento":true}'::jsonb;
    end if;
    v := v || jsonb_build_object('regra_pre_ia','PRE_IA_M7_DOCUMENTO_ITEM_V1');
  end if;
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


update public.carteira_ia set vigente=false where carteira_id='3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and modulo in ('m1','m5') and versao=1
  and observacao='LICENCIAMENTO_DOCUMENTO_V1 — homologação assistida' and vigente;
commit;
