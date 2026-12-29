-- Desfaz 20261230_sementes_regras_minera_minas_ajustes.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('7882d8a2-698a-5ad7-9e54-bc4566b45653', 'caba6b36-cad1-5c55-87e2-0d3e55f21c60', '7daf7816-51e9-515d-b2bb-a9611214d15b') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('7882d8a2-698a-5ad7-9e54-bc4566b45653', 'caba6b36-cad1-5c55-87e2-0d3e55f21c60', '7daf7816-51e9-515d-b2bb-a9611214d15b'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('7882d8a2-698a-5ad7-9e54-bc4566b45653', 'caba6b36-cad1-5c55-87e2-0d3e55f21c60', '7daf7816-51e9-515d-b2bb-a9611214d15b')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('7882d8a2-698a-5ad7-9e54-bc4566b45653', 'caba6b36-cad1-5c55-87e2-0d3e55f21c60', '7daf7816-51e9-515d-b2bb-a9611214d15b');
end $semente$;
commit;
