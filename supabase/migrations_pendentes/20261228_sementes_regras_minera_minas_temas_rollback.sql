-- Desfaz 20261228_sementes_regras_minera_minas_temas.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('eff5a076-b755-5126-b5b0-e57e06cc1e62', '3fdcce45-482e-59fe-871f-466375d5d0c7', '48c3e424-535a-51c3-bab6-fd294b6bac3e', 'cda0bd9c-ade6-5e4d-8421-b754d666e500', '5592f52a-6289-5abd-8138-42188e9e334a', 'cf5ca5c2-1da6-58e8-afe4-aa0f29685172') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('eff5a076-b755-5126-b5b0-e57e06cc1e62', '3fdcce45-482e-59fe-871f-466375d5d0c7', '48c3e424-535a-51c3-bab6-fd294b6bac3e', 'cda0bd9c-ade6-5e4d-8421-b754d666e500', '5592f52a-6289-5abd-8138-42188e9e334a', 'cf5ca5c2-1da6-58e8-afe4-aa0f29685172'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('eff5a076-b755-5126-b5b0-e57e06cc1e62', '3fdcce45-482e-59fe-871f-466375d5d0c7', '48c3e424-535a-51c3-bab6-fd294b6bac3e', 'cda0bd9c-ade6-5e4d-8421-b754d666e500', '5592f52a-6289-5abd-8138-42188e9e334a', 'cf5ca5c2-1da6-58e8-afe4-aa0f29685172')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('eff5a076-b755-5126-b5b0-e57e06cc1e62', '3fdcce45-482e-59fe-871f-466375d5d0c7', '48c3e424-535a-51c3-bab6-fd294b6bac3e', 'cda0bd9c-ade6-5e4d-8421-b754d666e500', '5592f52a-6289-5abd-8138-42188e9e334a', 'cf5ca5c2-1da6-58e8-afe4-aa0f29685172');
  delete from public.carteira_fontes where source_id = '8448096d-4890-527a-a55e-87166e536671';
  delete from public.sources where id = '8448096d-4890-527a-a55e-87166e536671' and ativa is false;
  delete from public.carteira_fontes where source_id = 'abe249ed-f8d7-573c-b44c-2bc52a871aa1';
  delete from public.sources where id = 'abe249ed-f8d7-573c-b44c-2bc52a871aa1' and ativa is false;
  delete from public.carteira_fontes where source_id = '86072e8a-f270-5831-a187-c5edf02cd2fa';
  delete from public.sources where id = '86072e8a-f270-5831-a187-c5edf02cd2fa' and ativa is false;
end $semente$;
commit;
