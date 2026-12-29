-- Quem pode o quê, antes e depois (:fase).
select set_config('t.fase', :'fase', false), set_config('t.uid', '', false);
create or replace function t.quer(p_nome text, p_seguro boolean) returns void language plpgsql as $$ begin
  if current_setting('t.fase') = 'antes' then perform t.chk('ANTES, falha reproduzida: ' || p_nome, not p_seguro); else perform t.chk('DEPOIS: ' || p_nome, p_seguro); end if; end $$;
set role anon;
select t.quer('sem login não lê nome de empresa', coalesce(t.falha('select nome from public.empresas') like '%permission%', false));
select t.quer('sem login não consulta exceção de revisão', coalesce(t.falha($$select public.fila_excecao_revisao_ativa('ab000000-0000-0000-0000-000000000000')$$) like '%permission%', false));
select t.quer('sem login não consulta bloqueios da fila', coalesce(t.falha($$select public.fila_bloqueios_por_evento('ab000000-0000-0000-0000-000000000000','','','','','{}','{}')$$) like '%permission%', false));
reset role;
select t.quer('gatilhos de regra sem execução anônima', not (select bool_or(has_function_privilege('anon', 'public.' || f || '()', 'execute')) from unnest(array['trg_regra_evento_carteira_herda_e_valida','trg_regra_evento_versao_imutavel','trg_regra_evento_auditoria']) f));
select t.chk(:'fase' || ': service_role mantém as duas funções', has_function_privilege('service_role', 'public.fila_excecao_revisao_ativa(uuid)', 'execute') and has_function_privilege('service_role', 'public.fila_bloqueios_por_evento(uuid,text,text,text,text,jsonb,jsonb)', 'execute'));
select t.sou('00000000-0000-0000-0000-00000000000c');
set role authenticated;
select t.chk(:'fase' || ': admin logado continua lendo a própria empresa, e só ela', (select array_agg(id::text) from public.empresas) = array['a0000000-0000-0000-0000-000000000000']);
select t.chk(:'fase' || ': a trava de publicação continua funcionando para quem está logado', t.falha($$update public.events set status_editorial = 'publicado' where id = 'ab000000-0000-0000-0000-000000000000'$$) like '%sem_revisao_humana%');
with x as (update public.events set titulo_fato = titulo_fato where id = 'ab000000-0000-0000-0000-000000000000' returning 1) select t.chk(:'fase' || ': editar evento segue permitido', (select count(*) from x) = 1);
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk(:'fase' || ': master lê as duas empresas', (select count(*) from public.empresas) = 2);
reset role;
with x as (update public.regras_evento set nome = nome returning 1) select t.chk(:'fase' || ': os gatilhos de regra seguem disparando', (select count(*) from x) > 0);
