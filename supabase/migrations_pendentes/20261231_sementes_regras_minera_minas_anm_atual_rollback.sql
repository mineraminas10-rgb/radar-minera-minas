-- Desfaz 20261231_sementes_regras_minera_minas_anm_atual.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('7d197cc9-2f3a-51bd-844f-d2a5c6369eee') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('7d197cc9-2f3a-51bd-844f-d2a5c6369eee'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('7d197cc9-2f3a-51bd-844f-d2a5c6369eee')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('7d197cc9-2f3a-51bd-844f-d2a5c6369eee');
end $semente$;
commit;
