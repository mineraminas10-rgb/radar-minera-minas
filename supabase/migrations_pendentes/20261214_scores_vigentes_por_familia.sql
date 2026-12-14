-- Score e criticidade convivem: 1 score vigente por (evento, estágio, FAMÍLIA de versão), não mais por (evento, estágio).
-- Motivo (diagnóstico de 14/12/2026): o score do coletor (SCORE-M8-*, SCORE-M9A-*) e a criticidade (CRIT-*) são
-- ambos 'preliminar'; o índice antigo recusava a criticidade => 77 eventos M8 e 237 M9A sem criticidade vigente.
-- Família = versao_score sem o sufixo de versão: 'SCORE-M8-V1.0' -> 'SCORE-M8'; 'CRIT-V1.3' -> 'CRIT';
-- 'editorial-v1' -> 'editorial'. O novo índice é mais FROUXO que o antigo, então os dados atuais já o satisfazem.
-- Reverter: 20261214_scores_vigentes_por_familia_rollback.sql
begin;
create unique index if not exists uq_event_scores_vigente_familia
  on public.event_scores (event_id, estagio, (regexp_replace(versao_score, '-[vV][0-9.]+$', '')))
  where vigente;
drop index if exists public.uq_event_scores_vigente;
commit;
