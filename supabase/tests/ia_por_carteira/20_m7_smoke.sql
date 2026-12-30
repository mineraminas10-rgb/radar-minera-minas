-- Executar apenas no banco de homologação após aplicar a migração M7.
-- Somente leitura; não cria prova artificial nem dispara IA.
do $f$
declare n int; positivos int;
begin
  select count(*) into n from public.events e where e.modulo::text='M7_copam_cmi';
  if n = 0 then raise exception 'Preparar amostra M7 na homologação'; end if;
  if exists (
    select 1 from public.events e
     where e.modulo::text='M7_copam_cmi'
       and (nullif(btrim(e.pre_release),'') is not null or e.status_editorial::text not in ('novo','em_apuracao')
         or exists(select 1 from public.api_execucoes a where a.event_id=e.id and a.empresa_id=e.empresa_id and a.operacao='analise_editorial' and a.status in ('pendente','sucesso','erro')))
       and (public.ia_elegibilidade_evento_para_ia(e.id)->>'elegivel')='true'
  ) then raise exception 'M7 liberou histórico, rascunho existente ou análise anterior'; end if;
  if exists (
    select 1 from public.events e where e.modulo::text='M7_copam_cmi'
      and (public.ia_elegibilidade_evento_para_ia(e.id)->>'elegivel')='true'
      and not exists (
        select 1 from public.evidencias ev join public.documentos d on d.id=ev.documento_id
        where ev.event_id=e.id and d.event_id=e.id and ev.empresa_id=e.empresa_id and d.empresa_id=e.empresa_id
          and not coalesce(ev.superseded,false) and not coalesce(d.superseded,false)
          and d.url like 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/%'
          and d.data_documento <= (now() at time zone 'America/Sao_Paulo')::date
          and nullif(btrim(ev.trecho_literal),'') is not null and nullif(btrim(ev.pagina_secao),'') is not null
          and ((ev.campo_sustentado='parecer_item_material' and d.tipo='documento_item_pauta')
            or (ev.campo_sustentado='decisao_item_copam' and d.tipo in ('documento_item_pauta','decisao_copam')))
      )
  ) then raise exception 'M7 liberou item sem documento oficial específico'; end if;
  select count(*) into positivos from public.events e where e.modulo::text='M7_copam_cmi'
      and (public.ia_elegibilidade_evento_para_ia(e.id)->>'elegivel')='true';
  if positivos=0 then raise exception 'Falta caso positivo real na amostra; não considerar homologado'; end if;
  raise notice 'M7: % eventos, % positivos; travas negativas preservadas', n, positivos;
end $f$;
