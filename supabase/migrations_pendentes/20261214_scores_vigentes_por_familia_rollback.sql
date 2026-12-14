-- Desfaz 20261214_scores_vigentes_por_familia.sql.
-- Antes de recriar o índice antigo, deixa 1 vigente por (evento, estágio): o mais recente fica, os demais viram
-- vigente=false (nada é apagado). Guarde a lista para poder religar:
--   create table app_private.bkp_scores_rollback_familia as
--   select id from public.event_scores s where vigente and exists (select 1 from public.event_scores t
--     where t.event_id=s.event_id and t.estagio is not distinct from s.estagio and t.vigente and t.created_at > s.created_at);
begin;
update public.event_scores s set vigente = false
 where vigente and exists (select 1 from public.event_scores t
   where t.event_id = s.event_id and t.estagio is not distinct from s.estagio and t.vigente
     and (t.created_at, t.id) > (s.created_at, s.id));
create unique index if not exists uq_event_scores_vigente on public.event_scores (event_id, estagio) where vigente;
drop index if exists public.uq_event_scores_vigente_familia;
commit;
