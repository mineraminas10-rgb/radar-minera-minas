create schema cron; create schema net; create schema vault;
create table cron.job (jobid serial, jobname text unique, schedule text, command text);
create function cron.schedule(a text, b text, c text) returns bigint language sql as $$ insert into cron.job (jobname, schedule, command) values (a, b, c) on conflict (jobname) do update set schedule = excluded.schedule returning jobid::bigint $$;
create function cron.unschedule(a text) returns boolean language sql as $$ delete from cron.job where jobname = a returning true $$;
create table net.chamadas (id bigserial, url text, body jsonb, headers jsonb);
create table net._http_response (id bigint, status_code int, error_msg text);
create function net.http_post(url text, body jsonb, headers jsonb, timeout_milliseconds int) returns bigint language sql as $$ insert into net.chamadas (url, body, headers) values (url, body, headers) returning id $$;
create table vault.decrypted_secrets (name text, decrypted_secret text);
create function public.insere(a bigint, b int) returns boolean language sql as $$ insert into net._http_response values (a, b, null) returning true $$;
