-- Desfaz 20261229_sementes_regras_minera_minas_anm_contexto.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('8e248d53-0d1e-513f-b6ca-c921037d685b') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('8e248d53-0d1e-513f-b6ca-c921037d685b'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('8e248d53-0d1e-513f-b6ca-c921037d685b')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('8e248d53-0d1e-513f-b6ca-c921037d685b');
end $semente$;
commit;
