-- Desfaz 20270130_sementes_regras_minera_minas_normas_estaduais.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('764b6334-c88d-5988-84ff-72b2d6140662', '0030abcd-7d40-5559-b7ca-8257698f9891') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('764b6334-c88d-5988-84ff-72b2d6140662', '0030abcd-7d40-5559-b7ca-8257698f9891'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('764b6334-c88d-5988-84ff-72b2d6140662', '0030abcd-7d40-5559-b7ca-8257698f9891')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('764b6334-c88d-5988-84ff-72b2d6140662', '0030abcd-7d40-5559-b7ca-8257698f9891');
  delete from public.carteira_fontes where source_id = '56c62b90-7756-5d6e-b09a-627d719c5921';
  delete from public.sources where id = '56c62b90-7756-5d6e-b09a-627d719c5921' and ativa is false;
end $semente$;
commit;
