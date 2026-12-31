-- IA assistida para decisão do Tribunal de Contas sobre licenciamento (M1 na carteira "Fiscalização e justiça"), só por seleção humana.
-- Recria ia_elegibilidade_evento_para_ia (a de 20270116 com uma prova a mais: a decisão no site do TCE) e cadastra o texto da carteira 5.
-- Não altera evento, nota ou status, não liga coleta e não chama IA. M5, M6, M7, M8 e M9A continuam como estavam.
-- Volta: 20270122_ia_decisao_tce_rollback.sql
begin;
create or replace function public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; f jsonb; c record; a jsonb; v_flag text; e record;
begin
  v := public.ia_elegibilidade_evento_base(p_event_id);
  if v is null or coalesce(v ->> 'encontrado', 'false') <> 'true' then return v; end if;
  f := coalesce(v -> 'flags', '{}'::jsonb);
  if v ->> 'modulo' not in ('M1_licenciamento', 'M5_audiencias_eia_rima', 'M6_outorgas', 'M7_copam_cmi', 'M8_acidentes_ambientais', 'M9A_anm_movimentacoes') then return v; end if;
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
  if v ->> 'modulo' in ('M1_licenciamento', 'M5_audiencias_eia_rima') then
    select id, empresa_id, carteira_id, pre_release, status_editorial::text as status_editorial into e
      from public.events where id = p_event_id;
    if not found or e.status_editorial not in ('novo','em_apuracao') then return v; end if;
    f := f - 'fora_de_escopo';  -- apenas a exclusão genérica de módulo da função-base
    if nullif(btrim(e.pre_release),'') is not null or coalesce(v ->> 'ia_sucesso_previo','false') = 'true' then
      f := f || '{"enriquecimento_ja_concluido":true}'::jsonb;
    end if;
    if exists (select 1 from public.api_execucoes x where x.event_id=e.id and x.empresa_id=e.empresa_id
               and x.operacao='analise_editorial' and x.status in ('pendente','sucesso','erro')) then
      f := f || '{"registro_identico":true}'::jsonb;
    end if;
    -- Linha de listagem não é prova: exige o parecer, a decisão ou o edital do próprio processo, com página e trecho original.
    if not exists (
      select 1 from public.evidencias ev join public.documentos d on d.id=ev.documento_id
       where ev.event_id=e.id and d.event_id=e.id and ev.empresa_id=e.empresa_id and d.empresa_id=e.empresa_id
         and not coalesce(ev.superseded,false) and not coalesce(d.superseded,false)
         and d.data_documento <= (now() at time zone 'America/Sao_Paulo')::date
         and nullif(btrim(ev.trecho_literal),'') is not null and nullif(btrim(ev.pagina_secao),'') is not null
         and ((d.url like 'https://sistemas.meioambiente.mg.gov.br/licenciamento/%'
              and ((v ->> 'modulo' = 'M1_licenciamento' and ev.campo_sustentado in ('parecer_licenca_ambiental','decisao_licenca_ambiental'))
                or (v ->> 'modulo' = 'M5_audiencias_eia_rima' and ev.campo_sustentado = 'edital_audiencia_publica')))
           or (v ->> 'modulo' = 'M1_licenciamento' and ev.campo_sustentado = 'decisao_tribunal_de_contas' and d.url like 'https://tce.mg.gov.br/%'))
    ) then
      f := f || '{"bloqueado_por_falta_de_documento":true}'::jsonb;
    end if;
    v := v || jsonb_build_object('regra_pre_ia', 'PRE_IA_LICENCIAMENTO_DOCUMENTO_V1');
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
do $do$
declare v public.carteira_ia; p jsonb;
  a1 text := 'A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato.';
begin
  if exists (select 1 from public.carteira_ia where carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e' and modulo = 'm1' and vigente) then return; end if;
  update public.carteira_ia set vigente = true where carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e' and modulo = 'm1' and observacao = 'TCE_DECISAO_V1 — decisão do Tribunal de Contas sobre licenciamento, só por seleção humana';   -- reaplicar depois do rollback
  if found then return; end if;
  select * into strict v from public.carteira_ia where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and modulo = 'm1' and vigente;
  if position(a1 in v.prompt ->> 'abordagem') = 0 then raise exception 'o texto vigente do licenciamento mudou: revise antes de aplicar'; end if;
  p := v.prompt || jsonb_build_object(
    'orientacao', $t$Avalie a decisão do Tribunal de Contas do Estado e o que aconteceu com ela depois. Distinga o que os autores da representação pediram, o que a área técnica do tribunal apontou, o que o relator decidiu, o que o colegiado confirmou e o que a Justiça decidiu em seguida. A situação atual é a da decisão mais recente: medida suspensa por liminar não pode ser descrita como vigente. Liminar é provisória, não julga o mérito e não autoriza obra nem operação. Falha apontada em estudo não comprova contaminação nem dano. O que só aparece na imprensa deve ser atribuído ao veículo. Traga também a posição do órgão ambiental e da empresa quando as evidências registrarem.$t$,
    'abordagem', replace(v.prompt ->> 'abordagem', a1, a1 || $t$ Quando a Justiça tiver mudado o efeito da decisão, abra por essa mudança e explique em seguida o que o Tribunal de Contas havia apontado.$t$));
  insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt, observacao)
  values (v.empresa_id, '914bc570-d828-49f2-88c6-8ac116275c8e', 'm1', 1, v.atualidade, p, 'TCE_DECISAO_V1 — decisão do Tribunal de Contas sobre licenciamento, só por seleção humana');
end $do$;
commit;
