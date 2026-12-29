-- Desfaz 20261229_sementes_regras_minera_minas_impacto_comprovado.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('2bcfa3cb-525b-537f-afcc-0609e051b51c', 'ffdc086f-9f0c-553c-954e-8961b935698f') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('2bcfa3cb-525b-537f-afcc-0609e051b51c', 'ffdc086f-9f0c-553c-954e-8961b935698f'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('2bcfa3cb-525b-537f-afcc-0609e051b51c', 'ffdc086f-9f0c-553c-954e-8961b935698f')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('2bcfa3cb-525b-537f-afcc-0609e051b51c', 'ffdc086f-9f0c-553c-954e-8961b935698f');
end $semente$;
commit;
