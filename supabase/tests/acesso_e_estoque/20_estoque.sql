-- Estoque mínimo com diversidade de temas. Carteira a2 (empresa A) começa vazia.
create function t.div() returns jsonb language sql as $$ select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000') $$;
create function t.avisa(p text) returns boolean language sql as $$ select exists (select 1 from jsonb_array_elements(t.div() -> 'alertas') a where a ->> 'tipo' = p) $$;
create function t.def(p_chave text) returns jsonb language sql as $$ select x from jsonb_array_elements(t.div() -> 'deficits') x where x ->> 'chave' = p_chave $$;
create function t.pronta(p_id text, p_titulo text, p_status text default 'pronto_para_publicar', p_texto text default 'texto') returns void language sql as $$
  insert into public.events (id_evento, titulo_fato, status_editorial, pre_release, empresa_id, carteira_id, modulo, fonte_id, data_evento)
  select p_id, p_titulo, p_status::public.status_editorial, p_texto, 'a0000000-0000-0000-0000-000000000000', 'a2000000-0000-0000-0000-000000000000', 'M7_copam_cmi', 'af000000-0000-0000-0000-000000000000', current_date $$;
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('sem configuração não há mínimo universal de temas', t.div() -> 'min_temas_estoque' = 'null' and t.div() -> 'deficits' = '[]' and not t.avisa('estoque_pouco_diverso'), t.div()::text);
select t.chk('carteira vazia avisa que faltam 10 e não cria nada', (t.div() ->> 'faltam')::int = 10 and t.avisa('estoque_abaixo_da_meta') and t.div() ->> 'situacao' = 'abaixo_da_quantidade');
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, prioridade, situacao, criterios) select 'a2000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000', c, n, p, 'ativo', jsonb_build_object('termos', jsonb_build_array(c))
  from (values ('barragem','Barragens',1), ('outorga','Outorgas',2), ('caverna','Cavernas',3), ('ferrovia','Ferrovias',4)) x(c, n, p);
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, prioridade, situacao, criterios, tema_pai_id) select carteira_id, empresa_id, 'rejeito', 'Rejeito', 3, 'ativo', '{"termos":["rejeito"]}', id from public.carteira_temas where chave = 'barragem' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
create temp table antes_ev as select md5(string_agg(e::text, '' order by e.id)) h from public.events e where id_evento not like 'd%';
select t.pronta('d' || n, 'Barragem ' || n) from generate_series(1, 9) n;
select t.pronta('d10', 'Rejeito novo');
select t.chk('dez matérias sem configuração não contam como carteira abastecida', t.div() ->> 'situacao' = 'sem_configuracao' and not (t.div() ->> 'atendida')::boolean and t.avisa('estoque_sem_configuracao'), t.div()::text);
select t.chk('estoque concentrado avisa mesmo sem configuração', t.avisa('estoque_concentrado'));
select t.chk('subtema conta no tema principal', (select (x ->> 'prontas')::int from jsonb_array_elements(t.div() -> 'temas') x where x ->> 'chave' = 'barragem') = 10, t.div()::text);
update public.carteira_temas set estoque_minimo = 2 where chave = 'outorga' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
update public.carteira_temas set estoque_minimo = 1 where chave = 'caverna' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
select t.chk('dez matérias com lacuna de tema: quantidade atendida, carteira não', (t.div() ->> 'faltam')::int = 0 and t.div() ->> 'situacao' = 'com_lacunas' and not (t.div() ->> 'atendida')::boolean, t.div()::text);
select t.chk('déficits seguem a prioridade do tema e só os temas que a carteira pediu', (select array_agg(x ->> 'chave' || ':' || (x ->> 'faltam')) from jsonb_array_elements(t.div() -> 'deficits') x) = array['outorga:2','caverna:1'], (t.div() -> 'deficits')::text);
select t.chk('sem regra ligada a causa é falta de monitoramento, não falta de fato', t.def('outorga') ->> 'causa' = 'sem_monitoramento', t.def('outorga')::text);
select t.pronta('d18', 'Outorga em apuração', 'em_apuracao', '');
insert into public.evidencias (event_id, trecho_literal, empresa_id) select id, 'trecho', empresa_id from public.events where id_evento = 'd18';
select t.chk('havendo fato com prova no acervo, ele é a sugestão de reposição', t.def('outorga') ->> 'causa' = 'repor_do_acervo' and t.def('outorga') #>> '{sugestoes,0,id_evento}' = 'd18' and t.def('outorga') #>> '{sugestoes,0,acao}' = 'enviar_para_ia_assistida', t.def('outorga')::text);
-- a fonte de cavernas foi lida agora e não trouxe nada
insert into public.carteira_fontes (carteira_id, source_id) values ('a2000000-0000-0000-0000-000000000000', 'af000000-0000-0000-0000-000000000000') on conflict do nothing;
insert into public.regras_evento (nome, fonte_id, carteira_id, tipo_evento, config_json) values ('Regra caverna', 'af000000-0000-0000-0000-000000000000', 'a2000000-0000-0000-0000-000000000000', 'x', '{"schema":"radar-regra/1","chave":"regra-caverna","adaptador":"json-listagem","temas":["caverna"]}');
insert into public.execucoes (id_execucao, inicio, status_final, empresa_id, carteira_id, totais) select 'EX-CAV', now(), 'concluída', 'a0000000-0000-0000-0000-000000000000', 'a2000000-0000-0000-0000-000000000000', jsonb_build_object('regra', jsonb_build_object('id', id)) from public.regras_evento where nome = 'Regra caverna';
select t.chk('fonte lida no prazo e sem fato: aí sim é "sem fato novo"', t.def('caverna') ->> 'causa' = 'sem_fato_novo' and t.def('caverna') ->> 'ultima_verificacao' is not null, t.def('caverna')::text);
select t.chk('o registro do dia guarda os dois déficits e a causa', (select (x ->> 'registrados')::int = 2 and (x ->> 'sem_fato_novo')::int = 1 from public.carteira_estoque_registrar('a2000000-0000-0000-0000-000000000000', 'conferido') x));
select t.chk('a causa e a observação ficam gravadas', (select causa = 'sem_fato_novo' and faltam = 1 and observacao = 'conferido' from public.carteira_estoque_registros r join public.carteira_temas c on c.id = r.tema_id where c.chave = 'caverna'));
select public.carteira_estoque_registrar('a2000000-0000-0000-0000-000000000000');
select t.chk('repetir no mesmo dia não duplica nem apaga a observação', (select count(*) = 2 and count(observacao) = 2 from public.carteira_estoque_registros));
update public.execucoes set inicio = now() - interval '80 hours' where id_execucao = 'EX-CAV';
select t.chk('leitura fora do prazo do tema não vale como "sem fato novo"', t.def('caverna') ->> 'causa' = 'leitura_atrasada', t.def('caverna')::text);
select t.pronta('d11', 'Outorga negada'), t.pronta('d12', 'Caverna em risco'), t.pronta('d19', 'Outorga suspensa');
select t.chk('sem lacunas mas acima do teto de um tema: concentrada', t.div() ->> 'situacao' = 'concentrada' and not (t.div() ->> 'atendida')::boolean, t.div()::text);
update public.carteira_temas set participacao_maxima = 90 where chave = 'barragem' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
select t.chk('o teto próprio do tema vale no lugar do teto da carteira', t.div() ->> 'situacao' = 'abastecida' and (t.div() ->> 'atendida')::boolean and not t.avisa('estoque_concentrado'), t.div()::text);
select t.pronta('d13', 'Ferrovia repetida'), t.pronta('d14', 'FERROVIA repetida'), t.pronta('d15', 'Ferrovia publicada', 'publicado'), t.pronta('d16', 'Ferrovia sem texto', 'pronto_para_publicar', ' '), t.pronta('d17', 'Assunto solto');
select t.chk('repetida conta uma vez; publicada e sem texto não contam', (t.div() ->> 'estoque')::int = 15 and (select (x ->> 'prontas')::int from jsonb_array_elements(t.div() -> 'temas') x where x ->> 'chave' = 'ferrovia') = 1, t.div()::text);
select t.chk('o total bate com carteira_indicadores', (t.div() ->> 'estoque')::int = (public.carteira_indicadores('a2000000-0000-0000-0000-000000000000') ->> 'estoque')::int);
select t.chk('matéria sem tema aparece à parte', (t.div() ->> 'sem_tema')::int = 1);
update public.events set pre_release = '' where id_evento in ('d13','d14','d12');
update public.carteira_temas set estoque_minimo = null where chave = 'caverna' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"producao_diaria": 4, "prioridade_obrigatoria": 3}');
select t.chk('prioridade obrigatória cobra uma matéria dos temas até ela, e só deles', t.def('caverna') ->> 'faltam' = '1' and t.def('ferrovia') is null, (t.div() -> 'deficits')::text);
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"prioridade_obrigatoria": null, "min_temas_estoque": 8}');
select t.chk('variedade: não exige mais temas do que a carteira tem e aponta os vazios por prioridade', (t.div() ->> 'min_temas_estoque')::int = 4 and t.avisa('estoque_pouco_diverso')
  and (select array_agg(x ->> 'chave' || ':' || (x ->> 'motivo')) from jsonb_array_elements(t.div() -> 'deficits') x) = array['caverna:variedade','ferrovia:variedade'], (t.div() -> 'deficits')::text);
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"estoque_minimo": 20}');
select t.chk('o que não foi informado passa de uma versão para a outra; o que foi esvaziado fica vazio', (select producao_diaria = 4 and min_temas_estoque = 8 and estoque_minimo = 20 and prioridade_obrigatoria is null from public.carteira_metas where vigente and carteira_id = 'a2000000-0000-0000-0000-000000000000'));
select t.chk('configuração de uma carteira não vale para outra', (public.carteira_estoque_diversidade('a1000000-0000-0000-0000-000000000000') -> 'min_temas_estoque') = 'null' and public.carteira_estoque_diversidade('a1000000-0000-0000-0000-000000000000') ->> 'configurada' = 'false');
select t.chk('valor fora do limite é recusado', t.falha($$select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"min_temas_estoque": 0}')$$) is not null);
select t.chk('medir e registrar não mexeu em nenhum evento', (select h from antes_ev) = (select md5(string_agg(e::text, '' order by e.id)) from public.events e where id_evento not like 'd%'));
select t.sou('00000000-0000-0000-0000-00000000000b');
set role authenticated;
select t.chk('outra empresa não lê a diversidade, não registra e não vê registros', t.falha($$select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000')$$) like '%sem acesso%'
  and t.falha($$select public.carteira_estoque_registrar('a2000000-0000-0000-0000-000000000000')$$) like '%sem acesso%' and (select count(*) from public.carteira_estoque_registros) = 0);
select t.chk('ninguém grava registro por fora da função', t.falha($$insert into public.carteira_estoque_registros (dia) values (current_date)$$) like '%permission%');
reset role; set role anon;
select t.chk('sem login não executa', t.falha($$select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000')$$) like '%permission%' and t.falha($$select public.carteira_estoque_registrar('a2000000-0000-0000-0000-000000000000')$$) like '%permission%');
reset role;
