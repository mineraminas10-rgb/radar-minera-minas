-- Desfaz 20270104_coleta_no_horario.sql. A coleta volta a depender só do agendamento do GitHub. Problemas já registrados ficam.
-- Para só pausar: select cron.alter_job((select jobid from cron.job where jobname = 'radar-coleta-6h'), active := false);
begin;
select cron.unschedule(jobname) from cron.job where jobname in ('radar-coleta-6h','radar-coleta-6h-aviso');
drop function if exists app_private.coleta_avisar(timestamptz), app_private.coleta_disparar(timestamptz), app_private.coleta_conferir_resposta(date);
drop table if exists app_private.coleta_disparos;
update public.operacao_incidentes set encerrado_em = now(), prova_da_volta = jsonb_build_object('medida', 'horário fixo desligado') where tipo = 'coleta_com_falha' and alvo = 'radar_diario' and encerrado_em is null;
commit;
-- pg_cron e pg_net ficam instaladas: outra rotina pode usar. A chave se apaga no cofre: delete from vault.secrets where name = 'radar_github_disparo';
