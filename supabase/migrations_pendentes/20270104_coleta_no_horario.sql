-- PENDENTE: não aplicada. Exige 20270103_indicadores_operacao.sql. Desfaz com 20270104_coleta_no_horario_rollback.sql.
--
-- Coleta diária na hora certa. O agendamento do GitHub não garante horário (de 22 a 29/12/2026 começou de 6 a 10 horas
-- depois). Aqui o relógio é o do banco: às 6h de Brasília ele pede ao GitHub para começar a MESMA rodada diária.
--   sem a chave no cofre (Vault, nome radar_github_disparo) nada é chamado
--   um pedido por dia; se o GitHub não aceitar, tenta de novo às 6h10 e às 6h25, no máximo três vezes
--   se as três falharem, abre um problema; o agendamento do GitHub continua como reserva
-- A chave é lida na hora do pedido e nunca é gravada em tabela nossa nem devolvida por função.
begin;
create extension if not exists pg_cron;
create extension if not exists pg_net;
create table if not exists app_private.coleta_disparos (
  dia date not null,
  tentativa int not null check (tentativa between 1 and 3),
  pedido bigint,
  em timestamptz not null default clock_timestamp(),
  resposta int,
  erro text,
  primary key (dia, tentativa)
);
revoke all on app_private.coleta_disparos from public, anon, authenticated;

-- anota o que o GitHub respondeu; a resposta do pg_net some em algumas horas
create or replace function app_private.coleta_conferir_resposta(p_dia date) returns boolean language plpgsql security definer set search_path to 'pg_catalog' as $f$
begin
  update app_private.coleta_disparos d set resposta = r.status_code, erro = case when r.status_code between 200 and 299 then null else left(coalesce(r.error_msg, 'HTTP ' || r.status_code), 200) end
    from net._http_response r where d.dia = p_dia and d.resposta is null and r.id = d.pedido;
  return exists (select 1 from app_private.coleta_disparos where dia = p_dia and resposta between 200 and 299);
end $f$;

create or replace function app_private.coleta_disparar(p_agora timestamptz default clock_timestamp()) returns text language plpgsql security definer set search_path to 'pg_catalog' as $f$
declare v_dia date := (p_agora at time zone 'America/Sao_Paulo')::date; v_chave text; n int; v_pedido bigint;
begin
  perform pg_advisory_xact_lock(hashtextextended('coleta_disparar', 0));
  select decrypted_secret into v_chave from vault.decrypted_secrets where name = 'radar_github_disparo';
  if coalesce(v_chave, '') = '' then return 'sem_chave'; end if;
  if app_private.coleta_conferir_resposta(v_dia) then return 'ja_pedida'; end if;
  -- pedido recente ainda sem resposta: espera, para não começar duas rodadas
  if exists (select 1 from app_private.coleta_disparos where dia = v_dia and resposta is null and erro is null and em > p_agora - interval '3 minutes') then return 'aguardando_resposta'; end if;
  select count(*) into n from app_private.coleta_disparos where dia = v_dia;
  if n >= 3 then return 'tentativas_esgotadas'; end if;
  select net.http_post(
    url := 'https://api.github.com/repos/mineraminas10-rgb/radar-minera-minas/actions/workflows/radar_diario.yml/dispatches',
    body := jsonb_build_object('ref', 'main', 'inputs', jsonb_build_object('ambiente', 'piloto')),
    headers := jsonb_build_object('Accept', 'application/vnd.github+json', 'Authorization', 'Bearer ' || v_chave, 'Content-Type', 'application/json', 'User-Agent', 'radar-coleta', 'X-GitHub-Api-Version', '2022-11-28'),
    timeout_milliseconds := 20000) into v_pedido;
  insert into app_private.coleta_disparos (dia, tentativa, pedido, em) values (v_dia, n + 1, v_pedido, p_agora);
  return 'pedida';
end $f$;

-- depois da última tentativa: nenhuma falha em silêncio. Só avisa quando a chave existe, isto é, quando o horário fixo está em uso
create or replace function app_private.coleta_avisar(p_agora timestamptz default clock_timestamp()) returns text language plpgsql security definer set search_path to 'pg_catalog' as $f$
declare v_dia date := (p_agora at time zone 'America/Sao_Paulo')::date; v_ok boolean; v_erro text;
begin
  if not exists (select 1 from vault.decrypted_secrets where name = 'radar_github_disparo' and coalesce(decrypted_secret, '') <> '') then return 'sem_chave'; end if;
  v_ok := app_private.coleta_conferir_resposta(v_dia);
  if v_ok then
    update public.operacao_incidentes set encerrado_em = p_agora, prova_da_volta = jsonb_build_object('dia', v_dia, 'medida', 'o GitHub aceitou o pedido da coleta') where tipo = 'coleta_com_falha' and alvo = 'radar_diario' and encerrado_em is null;
    return 'em_dia';
  end if;
  select erro into v_erro from app_private.coleta_disparos where dia = v_dia order by tentativa desc limit 1;
  update public.operacao_incidentes set ocorrencias = ocorrencias + 1, visto_em = p_agora, detalhe = jsonb_build_object('dia', v_dia, 'erro', v_erro) where tipo = 'coleta_com_falha' and alvo = 'radar_diario' and encerrado_em is null;
  if not found then
    insert into public.operacao_incidentes (empresa_id, tipo, alvo, gravidade, resumo, detalhe)
      select distinct c.empresa_id, 'coleta_com_falha', 'radar_diario', 'alta', 'A coleta das 6h não começou na hora: o GitHub recusou o pedido. Confira a validade da chave.', jsonb_build_object('dia', v_dia, 'erro', v_erro)
        from public.execucoes c where c.inicio > p_agora - interval '10 days';
  end if;
  return 'avisado';
end $f$;
revoke all on function app_private.coleta_conferir_resposta(date), app_private.coleta_disparar(timestamptz), app_private.coleta_avisar(timestamptz) from public, anon, authenticated, service_role;

-- horário em UTC: 9h = 6h de Brasília (sem horário de verão). Repetir o nome troca o agendamento, não duplica
select cron.schedule('radar-coleta-6h', '0,10,25 9 * * *', 'select app_private.coleta_disparar()');
select cron.schedule('radar-coleta-6h-aviso', '35 9 * * *', 'select app_private.coleta_avisar()');
commit;
