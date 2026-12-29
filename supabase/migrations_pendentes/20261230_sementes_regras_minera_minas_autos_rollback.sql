-- Desfaz 20261230_sementes_regras_minera_minas_autos.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('ae6b391f-8fd8-584e-bfd5-fd3052f10358') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('ae6b391f-8fd8-584e-bfd5-fd3052f10358'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('ae6b391f-8fd8-584e-bfd5-fd3052f10358')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('ae6b391f-8fd8-584e-bfd5-fd3052f10358');
  delete from public.carteira_fontes where source_id = '05f1dfe5-7313-50ad-ada0-349661eab5e0';
  delete from public.sources where id = '05f1dfe5-7313-50ad-ada0-349661eab5e0' and ativa is false;
end $semente$;
commit;
