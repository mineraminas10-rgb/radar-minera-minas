-- cron, net e vault são réplicas: nada sai do banco e nenhuma chave é de verdade
\set D '2027-01-05'
create function t.robo() returns void language sql as $$ select set_config('t.uid', '', false), set_config('t.role', 'service_role', false) $$;
select t.chk('sem chave no cofre, nada é chamado', app_private.coleta_disparar(:'D'::date + time '09:00' at time zone 'utc') = 'sem_chave' and (select count(*) from net.chamadas) = 0);
select t.chk('sem chave, também não avisa', app_private.coleta_avisar() = 'sem_chave');
insert into vault.decrypted_secrets values ('radar_github_disparo', 'chave-falsa');
create temp table r1 as select app_private.coleta_disparar('2027-01-05 09:00+00') x;
select t.chk('às 6h pede a rodada diária', (select x from r1) = 'pedida' and (select url like '%/radar_diario.yml/dispatches' and body ->> 'ref' = 'main' and headers ->> 'Authorization' = 'Bearer chave-falsa' from net.chamadas));
select t.chk('segundos depois não pede de novo', app_private.coleta_disparar('2027-01-05 09:01+00') = 'aguardando_resposta');
insert into net._http_response values (1, 204, null);
select t.chk('aceito, as outras tentativas não chamam', app_private.coleta_disparar('2027-01-05 09:10+00') = 'ja_pedida' and app_private.coleta_disparar('2027-01-05 09:25+00') = 'ja_pedida' and (select count(*) from net.chamadas) = 1);
select t.chk('dia seguinte pede outra vez', app_private.coleta_disparar('2027-01-06 09:00+00') = 'pedida');
insert into net._http_response values (2, 401, null);
select t.chk('recusado, tenta às 6h10 e às 6h25', app_private.coleta_disparar('2027-01-06 09:10+00') = 'pedida' and (insere(3, 500)) and app_private.coleta_disparar('2027-01-06 09:25+00') = 'pedida' and insere(4, 401));
select t.chk('para na terceira', app_private.coleta_disparar('2027-01-06 09:30+00') = 'tentativas_esgotadas');
select app_private.coleta_avisar('2027-01-06 09:35+00'); select app_private.coleta_avisar('2027-01-06 09:36+00');
select t.chk('avisa uma vez só por empresa', (select count(*) = count(distinct empresa_id) and count(*) > 0 and min(ocorrencias) = 2 and bool_and(detalhe ->> 'erro' = 'HTTP 401') from public.operacao_incidentes where alvo = 'radar_diario'));
select t.robo(); select public.operacao_incidentes_conferir('a0000000-0000-0000-0000-000000000000');
select t.chk('a conferência diária não fecha esse aviso sem prova', (select bool_and(encerrado_em is null) from public.operacao_incidentes where alvo = 'radar_diario'));
select app_private.coleta_disparar('2027-01-07 09:00+00'); select insere(5, 204);
select app_private.coleta_avisar('2027-01-07 09:35+00');
select t.chk('voltou a funcionar, o aviso fecha com a prova', (select bool_and(prova_da_volta ->> 'dia' = '2027-01-07') from public.operacao_incidentes where alvo = 'radar_diario'));
select t.chk('o dia é o de Brasília: 23h30 de 07/01 ainda é dia 7', app_private.coleta_disparar('2027-01-08 02:30+00') = 'ja_pedida');
select t.chk('a chave não fica em tabela nossa', (select bool_and(d::text not like '%chave-falsa%') from app_private.coleta_disparos d) and (select bool_and(i::text not like '%chave-falsa%') from public.operacao_incidentes i));
select t.chk('ninguém de fora dispara', not has_function_privilege('anon', 'app_private.coleta_disparar(timestamptz)', 'execute') and not has_function_privilege('authenticated', 'app_private.coleta_disparar(timestamptz)', 'execute'));
select t.chk('dois horários, sem duplicar ao reaplicar', (select count(*) from cron.job) = 2);
