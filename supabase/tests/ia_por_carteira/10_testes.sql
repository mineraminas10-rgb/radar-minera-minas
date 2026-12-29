-- sementes --------------------------------------------------------------------------------------------------
delete from public.carteira_ia where carteira_id = 'a3000000-0000-0000-0000-000000000000';
select t.chk('uma configuração por carteira e módulo que já tem evento', (select array_agg(modulo order by modulo) = '{m6,m8,m9a}' from public.carteira_ia where carteira_id = 'a1000000-0000-0000-0000-000000000000'));
select t.chk('carteira sem evento desses módulos não ganha configuração', not exists (select 1 from public.carteira_ia where carteira_id in ('a2000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000000')));

-- classes ---------------------------------------------------------------------------------------------------
select t.chk('ato recente sem história é fato novo', t.classe('m6-novo') = 'fato_novo');
select t.chk('no último dia da janela ainda é fato novo', t.classe('m6-limite') = 'fato_novo');
select t.chk('um dia depois da janela é histórico', t.classe('m6-velho') = 'historico');
select t.chk('ato recente em processo já conhecido é desdobramento', t.classe('m6-reaberta-2') = 'desdobramento' and t.el('m6-reaberta-2') #>> '{atualidade,data_anterior}' = (t.hoje() - 300)::text);
select t.chk('o primeiro evento do processo continua histórico', t.classe('m6-reaberta-1') = 'historico');
select t.chk('mesmo processo em outra empresa não conta como história', t.classe('m6-outro-processo') = 'fato_novo');
select t.chk('dois registros da mesma semana são um fato só', t.classe('m6-mesma-semana-2') = 'fato_novo');
select t.chk('processo em branco não liga eventos', t.classe('m6-processo-vazio-2') = 'fato_novo');
select t.chk('caso antigo sem ato recente é histórico', t.classe('m9-antigo') = 'historico');
select t.chk('caso antigo com decisão recente é desdobramento', t.classe('m9-reativado') = 'desdobramento' and t.el('m9-reativado') #>> '{atualidade,origem}' = 'marco:decisao');
select t.chk('marco de rotina não renova o caso', t.classe('m9-rotina') = 'historico');
select t.chk('novidade material renova mesmo sendo marco de documento', t.classe('m9-novidade') = 'desdobramento');
select t.chk('marco com data futura não conta', t.classe('m9-futuro') = 'historico');
select t.chk('publicação três dias depois da decisão continua fato novo', t.classe('m9-publicacao') = 'fato_novo');
select t.chk('sem data do ato vale a data de publicação', t.classe('m6-sem-data') = 'fato_novo' and t.el('m6-sem-data') #>> '{atualidade,origem}' = 'data_publicacao');
select t.chk('só data futura é sem data', t.classe('m6-futuro') = 'sem_data' and t.el('m6-futuro') #>> '{flags,sem_data_do_fato}' = 'true');
select t.chk('m8 recente e m8 antigo', t.classe('m8-novo') = 'fato_novo' and t.classe('m8-velho') = 'historico');

-- elegibilidade ---------------------------------------------------------------------------------------------
select t.chk('fato novo e desdobramento seguem elegíveis', (t.el('m6-novo') ->> 'elegivel')::boolean and (t.el('m9-reativado') ->> 'elegivel')::boolean and (t.el('m8-novo') ->> 'elegivel')::boolean);
select t.chk('histórico fica fora do lote, com o motivo', not (t.el('m9-antigo') ->> 'elegivel')::boolean and t.el('m9-antigo') -> 'flags' = '{"fato_historico": true}');
select t.chk('m8 e m9 não escapam da trava de atualidade', not (t.el('m8-velho') ->> 'elegivel')::boolean);
select t.chk('os outros motivos continuam valendo', (t.el('m6-descartado') -> 'flags') ? 'fora_de_escopo' and not (t.el('m6-descartado') ->> 'elegivel')::boolean);
select t.chk('evento sem carteira é recusado', t.el('sem-carteira') -> 'flags' ? 'atualidade_sem_configuracao');
select t.chk('carteira sem configuração é recusada', t.el('sem-config') -> 'flags' ? 'atualidade_sem_configuracao');
select t.chk('módulo fora da IA sai como antes', t.el('m7') = (select j from t.elig where id_evento = 'm7'));
select t.chk('a atualidade só acrescenta motivo, nunca retira', not exists (select 1 from t.elig x join public.events e using (id_evento) where not (public.ia_elegibilidade_evento_para_ia(e.id) -> 'flags') @> (x.j -> 'flags')));
select t.chk('tirando flags, elegivel e atualidade, a resposta é a de antes', not exists (select 1 from t.elig x join public.events e using (id_evento) where (public.ia_elegibilidade_evento_para_ia(e.id) - array['flags','elegivel','atualidade']) <> (x.j - array['flags','elegivel','atualidade'])));
select t.chk('a consulta em lote usa a mesma regra', (select count(*) filter (where (x ->> 'elegivel')::boolean) = 0 and count(*) = 2 from jsonb_array_elements(public.ia_elegibilidade_eventos_para_ia(array(select id from public.events where id_evento in ('m6-velho', 'm9-antigo')))) x));
select t.chk('evento inexistente', public.ia_elegibilidade_evento_para_ia(gen_random_uuid()) ->> 'encontrado' = 'false');

-- alterar pela carteira -------------------------------------------------------------------------------------
select t.sou('00000000-0000-0000-0000-00000000000a');
set role authenticated;
create temp table v as select atualidade a, prompt p from public.carteira_ia where modulo = 'm6' and vigente;
select t.chk('simular conta sem gravar', (select public.carteira_ia_simular('a1000000-0000-0000-0000-000000000000', 'm6', a || '{"dias_fato_novo": 365}') #>> '{classes,historico}' = '0' from v) and (select count(*) = 1 from public.carteira_ia where modulo = 'm6'));
select t.chk('salvar igual não cria versão', (select (public.carteira_ia_salvar('a1000000-0000-0000-0000-000000000000', 'm6', a, p) ->> 'versao')::int = 1 from v));
select public.carteira_ia_salvar('a1000000-0000-0000-0000-000000000000', 'm6', a || '{"dias_fato_novo": 8, "classes": ["fato_novo"]}', p, 'teste') from v;
select t.chk('nova versão vale e a anterior fica guardada', (select count(*) = 2 and count(*) filter (where vigente) = 1 and max(versao) filter (where vigente) = 2 from public.carteira_ia where modulo = 'm6'));
reset role;
select t.chk('a janela nova vale na hora', t.classe('m6-novo') = 'historico' and t.el('m6-processo-vazio-2') ->> 'elegivel' = 'true' and t.el('m6-novo') #>> '{atualidade,config_versao}' = '2');
select t.chk('classe que a carteira não quer é recusada com motivo próprio', t.el('m6-reaberta-2') -> 'flags' ? 'classe_fora_da_carteira');
select t.chk('mudar m6 não mexe em m9a', t.classe('m9-reativado') = 'desdobramento');
update public.events set processo = 'x' where false;
select t.chk('versão gravada não é editada', t.falha($$update public.carteira_ia set prompt = prompt || '{"orientacao": "outro texto bem diferente"}'$$) like '%nova versão%');
select t.chk('mudança fica na auditoria', (select count(*) from public.admin_auditoria where entidade = 'carteira_ia') >= 5);

-- validação -------------------------------------------------------------------------------------------------
create function t.erro(p_a jsonb, p_p jsonb default '{}') returns text language sql as $$ select app_private.carteira_ia_erro(a || p_a, p || p_p) from v $$;
select t.chk('configuração atual é válida', t.erro('{}') is null);
select t.chk('recusa dias fora do limite', t.erro('{"dias_fato_novo": 0}') is not null and t.erro('{"dias_desdobramento": 731}') is not null and t.erro('{"dias_mesmo_fato": 91}') is not null);
select t.chk('recusa dia quebrado, texto e nulo', t.erro('{"dias_fato_novo": 1.5}') is not null and t.erro('{"dias_fato_novo": "7"}') is not null and t.erro('{"dias_fato_novo": null}') is not null);
select t.chk('recusa classe e parâmetro desconhecidos', t.erro('{"classes": ["agenda"]}') is not null and t.erro('{"classes": []}') is not null and t.erro('{"x": 1}') is not null);
select t.chk('recusa prompt vazio, desconhecido ou com chaves duplas', t.erro('{}', '{"criterios": "  "}') is not null and t.erro('{}', '{"y": "z"}') is not null and t.erro('{}', '{"criterios": "texto com {{orientacao}} dentro"}') is not null);
select t.chk('recusa abordagem sem os rótulos que a tela lê', t.erro('{}', '{"abordagem": "escreva um texto qualquer sobre o caso"}') like '%rótulos%');

-- acesso ----------------------------------------------------------------------------------------------------
select t.sou('00000000-0000-0000-0000-00000000000b');
grant select on v to authenticated;
set role authenticated;
select t.chk('quem é de outra empresa não lê a configuração', (select count(*) from public.carteira_ia) = 0);
select t.chk('quem é de outra empresa não simula', t.falha($$select public.carteira_ia_simular('a1000000-0000-0000-0000-000000000000', 'm6', (select a from v))$$) like '%sem acesso%');
select t.chk('só o master salva', t.falha($$select public.carteira_ia_salvar('a1000000-0000-0000-0000-000000000000', 'm6', (select a from v), (select p from v))$$) like '%só o master%');
select t.chk('ninguém grava direto na tabela', t.falha($$insert into public.carteira_ia (carteira_id, empresa_id, modulo, versao, atualidade, prompt) select 'b1000000-0000-0000-0000-000000000000', 'b0000000-0000-0000-0000-000000000000', 'm6', 1, a, p from v$$) like '%permission denied%');
select t.chk('o navegador não chama a elegibilidade', t.falha($$select public.ia_elegibilidade_evento_para_ia(gen_random_uuid())$$) like '%permission denied%' and t.falha($$select public.ia_elegibilidade_evento_base(gen_random_uuid())$$) like '%permission denied%');
reset role;
set role anon;
select t.chk('sem login não lê nem simula', t.falha('select 1 from public.carteira_ia') like '%permission denied%' and t.falha($$select public.carteira_ia_simular(gen_random_uuid(), 'm6', '{}')$$) like '%permission denied%');
reset role;
set role service_role;
select t.chk('o servidor lê a configuração e a elegibilidade', (select count(*) from public.carteira_ia where vigente) = 3 and public.ia_elegibilidade_evento_para_ia((select id from public.events where id_evento = 'm8-novo')) ->> 'elegivel' = 'true');
reset role;

-- nada histórico mudou --------------------------------------------------------------------------------------
select t.chk('nenhum evento nem execução de IA foi alterado', (select ev = (select md5(string_agg(e::text, '' order by id)) from public.events e) and ia = (select md5(string_agg(a::text, '' order by id)) from public.api_execucoes a) from t.antes));
