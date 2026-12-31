-- Trava de escopo da IA: a coleta de outra carteira só vale para o evento que ela criou.
create table t.chamada (empresa_id uuid, carteira_id uuid, event_id uuid, execucao_id uuid);
create trigger trg before insert on t.chamada for each row execute function app_private.valida_api_execucao();
insert into public.execucoes (id, id_execucao, inicio, empresa_id, carteira_id)
select x, 'coleta-'||x, now(), '4a8f5089-7662-4b38-a07b-907b76428a88', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' from unnest(array['00000000-0000-4000-8000-0000000000a1','00000000-0000-4000-8000-0000000000a2']::uuid[]) x;
update public.events set execucao_criacao_id = '00000000-0000-4000-8000-0000000000a1' where id_evento = 'tce-ok';
create function t.passa(p_ex uuid, p_ev text default 'tce-ok', p_emp uuid default '4a8f5089-7662-4b38-a07b-907b76428a88') returns text language plpgsql as $$
begin insert into t.chamada select p_emp, '914bc570-d828-49f2-88c6-8ac116275c8e', (select id from public.events where id_evento = p_ev), p_ex; return 'ok'; exception when others then return sqlerrm; end $$;
select t.chk('coleta de outra carteira que criou o evento é aceita', t.passa('00000000-0000-4000-8000-0000000000a1') = 'ok', t.passa('00000000-0000-4000-8000-0000000000a1'));
select t.chk('coleta alheia, outro evento e outra empresa continuam recusados', t.passa('00000000-0000-4000-8000-0000000000a2') = 'execucao_de_outra_carteira'
  and t.passa('00000000-0000-4000-8000-0000000000a1', 'tce-sem-prova') = 'execucao_de_outra_carteira' and t.passa('00000000-0000-4000-8000-0000000000a1', 'tce-ok', gen_random_uuid()) = 'evento_de_outra_empresa');
