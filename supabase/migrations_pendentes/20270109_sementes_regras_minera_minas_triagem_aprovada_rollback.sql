-- Desfaz 20270109_sementes_regras_minera_minas_triagem_aprovada.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('1092a8f2-e334-5b98-852b-c48e87a9fac3', 'd7d09214-795d-54ab-ba55-d4dd9521ba9d') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('1092a8f2-e334-5b98-852b-c48e87a9fac3', 'd7d09214-795d-54ab-ba55-d4dd9521ba9d'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('1092a8f2-e334-5b98-852b-c48e87a9fac3', 'd7d09214-795d-54ab-ba55-d4dd9521ba9d')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('1092a8f2-e334-5b98-852b-c48e87a9fac3', 'd7d09214-795d-54ab-ba55-d4dd9521ba9d');
end $semente$;
commit;
