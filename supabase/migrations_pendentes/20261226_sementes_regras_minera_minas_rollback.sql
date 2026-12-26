-- Desfaz 20261226_sementes_regras_minera_minas.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('6b8b2b62-9daf-5a80-ba11-dab497f21f84', '53a2c5bb-8efe-5a9b-8bf7-192cd7b8aac3', '3a04bc47-e561-52d5-baba-8747139c1e90', '7efb5040-33a7-5090-98d9-aed8180a2d12', 'cdcacb59-6cb3-5808-b049-e8ddc545aa1d') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('6b8b2b62-9daf-5a80-ba11-dab497f21f84', '53a2c5bb-8efe-5a9b-8bf7-192cd7b8aac3', '3a04bc47-e561-52d5-baba-8747139c1e90', '7efb5040-33a7-5090-98d9-aed8180a2d12', 'cdcacb59-6cb3-5808-b049-e8ddc545aa1d'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('6b8b2b62-9daf-5a80-ba11-dab497f21f84', '53a2c5bb-8efe-5a9b-8bf7-192cd7b8aac3', '3a04bc47-e561-52d5-baba-8747139c1e90', '7efb5040-33a7-5090-98d9-aed8180a2d12', 'cdcacb59-6cb3-5808-b049-e8ddc545aa1d')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('6b8b2b62-9daf-5a80-ba11-dab497f21f84', '53a2c5bb-8efe-5a9b-8bf7-192cd7b8aac3', '3a04bc47-e561-52d5-baba-8747139c1e90', '7efb5040-33a7-5090-98d9-aed8180a2d12', 'cdcacb59-6cb3-5808-b049-e8ddc545aa1d');
end $semente$;
commit;
