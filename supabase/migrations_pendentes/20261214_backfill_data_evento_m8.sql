-- Backfill de events.data_evento do M8 a partir da dd/mm/aaaa do título ("Comunicado de Acidente - Cidade/MG - 30/11/2026").
-- Só eventos M8 SEM data; título sem data válida fica como está. Backup antes; desfazer no fim.
begin;
create table if not exists app_private.bkp_events_data_evento_m8_20261214 as
  select id, data_evento from public.events
   where modulo::text like 'M8%' and data_evento is null and titulo_fato ~ '\d{2}/\d{2}/\d{4}';
alter table app_private.bkp_events_data_evento_m8_20261214 enable row level security;
update public.events e
   set data_evento = to_date(substring(e.titulo_fato from '(\d{2}/\d{2}/\d{4})'), 'DD/MM/YYYY')
  from app_private.bkp_events_data_evento_m8_20261214 b
 where e.id = b.id;
commit;
-- Desfazer:
--   update public.events e set data_evento = null from app_private.bkp_events_data_evento_m8_20261214 b where e.id = b.id;
--   drop table app_private.bkp_events_data_evento_m8_20261214;
