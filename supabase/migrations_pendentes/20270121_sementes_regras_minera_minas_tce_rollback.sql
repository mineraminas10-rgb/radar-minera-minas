-- Desfaz 20270121_sementes_regras_minera_minas_tce.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('a3313263-e3ee-5111-a609-74c324f31650') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('a3313263-e3ee-5111-a609-74c324f31650'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('a3313263-e3ee-5111-a609-74c324f31650')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('a3313263-e3ee-5111-a609-74c324f31650');
  delete from public.carteira_fontes where source_id = '494a2ec5-44a6-5fdf-8ae4-1bf33b9eb92e';
  delete from public.sources where id = '494a2ec5-44a6-5fdf-8ae4-1bf33b9eb92e' and ativa is false;
end $semente$;
commit;
