-- Desfaz 20261228_sementes_regras_minera_minas_regua.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('df098ff7-e725-5326-877d-14a3c82252ab', 'dfa5a1d4-5638-564b-b824-999818561cc8') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('df098ff7-e725-5326-877d-14a3c82252ab', 'dfa5a1d4-5638-564b-b824-999818561cc8'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('df098ff7-e725-5326-877d-14a3c82252ab', 'dfa5a1d4-5638-564b-b824-999818561cc8')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('df098ff7-e725-5326-877d-14a3c82252ab', 'dfa5a1d4-5638-564b-b824-999818561cc8');
end $semente$;
commit;
