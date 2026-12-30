-- A relevância decide, o tema orienta. Usa a carteira a2 como o 30_elegivel.sql a deixou.
select t.sou('00000000-0000-0000-0000-00000000000a');
create function t.falta(p_nome text) returns jsonb language sql as $$ select x from jsonb_array_elements(t.ele() -> 'buscar_mais') x where x ->> 'nome' = p_nome $$;
create function t.nota(p_id text, p_prio text, p_n numeric) returns void language sql as $$
  update public.event_scores set vigente = false where event_id = (select id from public.events where id_evento = p_id);
  insert into public.event_scores (event_id, score_normalizado, prioridade, versao_score, vigente, empresa_id) select id, p_n, p_prio::public.prioridade_editorial, 'T2', true, empresa_id from public.events where id_evento = p_id $$;
create function t.prova(p_re text) returns void language sql as $$
  insert into public.evidencias (event_id, trecho_literal, empresa_id) select id, 'trecho', empresa_id from public.events where id_evento ~ p_re $$;
update public.events set status_editorial = 'arquivado' where carteira_id = 'a2000000-0000-0000-0000-000000000000';
update public.carteira_temas set estoque_minimo = null, participacao_maxima = null where carteira_id = 'a2000000-0000-0000-0000-000000000000';
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"estoque_minimo": 10, "producao_diaria": 4, "janela_dias": 21, "max_participacao_tema": 40, "min_temas_estoque": null, "prioridade_obrigatoria": null, "criterios_estoque": {"prioridades": ["A","B"]}}');
select t.pronta('r' || n, 'Barragem relevante ' || n) from generate_series(1, 10) n;
select t.prova('^r[0-9]+$');
select t.nota('r' || n, 'A', 80 + n) from generate_series(1, 10) n;
create temp table antes_re as select md5(string_agg(e::text, '' order by e.id)) h, (select md5(string_agg(s::text, '' order by s.id)) from public.event_scores s) s from public.events e;
select t.chk('dez relevantes do mesmo tema valem as dez: nenhuma sai por concentração', (t.ele() ->> 'elegivel')::int = 10 and t.ele() ->> 'situacao' = 'abastecida' and t.ele() -> 'motivos' = '{}', t.ele()::text);
select t.chk('a concentração aparece como aviso, com o limite da carteira', t.ele() #>> '{concentracao,0,tema}' = 'Barragens' and (t.ele() #>> '{concentracao,0,participacao}')::int = 100 and (t.ele() #>> '{concentracao,0,referencia}')::numeric = 40, (t.ele() -> 'concentracao')::text);
select t.chk('os outros temas continuam vigiados e pedem busca', t.falta('Outorgas') is not null and t.falta('Cavernas') is not null and t.falta('Ferrovias') is not null and t.falta('Barragens') is null, (t.ele() -> 'buscar_mais')::text);
update public.carteira_temas set participacao_maxima = 100 where chave = 'barragem' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
select t.chk('o limite do aviso é da carteira e do tema', t.ele() -> 'concentracao' = '[]');
update public.carteira_temas set participacao_maxima = null, estoque_minimo = 1 where chave = 'barragem' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
update public.carteira_temas set estoque_minimo = 1 where chave = 'caverna' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
update public.execucoes set inicio = now() where id_execucao = 'EX-CAV';
select t.chk('tema vazio com a fonte lida não tira a carteira de abastecida', t.div() ->> 'situacao' = 'abastecida' and (t.div() ->> 'atendida')::boolean and (t.div() ->> 'concentrada')::boolean and t.def('caverna') ->> 'causa' = 'sem_fato_novo', t.div()::text);
select t.chk('fonte lida sem fato relevante: procurar mais, sem chamar de falha', t.falta('Cavernas') ->> 'causa' = 'ausencia_de_fato_relevante' and t.falta('Cavernas') ->> 'acao' = 'procurar_mais', t.falta('Cavernas')::text);
update public.execucoes set inicio = now() - interval '80 hours' where id_execucao = 'EX-CAV';
select t.chk('a mesma falta com leitura atrasada é falha de coleta e deixa lacuna', t.falta('Cavernas') ->> 'causa' = 'falha_de_coleta' and t.falta('Cavernas') ->> 'acao' = 'ler_a_fonte' and t.div() ->> 'situacao' = 'com_lacunas' and not (t.div() ->> 'atendida')::boolean, t.falta('Cavernas')::text);
select t.pronta('r20', 'Caverna sem relevância', 'em_apuracao', ''), t.pronta('r21', 'Caverna morna'); select t.prova('^r2[01]$'); select t.nota('r20', 'D', 10), t.nota('r21', 'C', 40);
select t.chk('matéria fraca não entra para cobrir tema vazio', t.mot('r21') = '["abaixo_da_prioridade"]' and (t.ele() ->> 'elegivel')::int = 10 and t.falta('Cavernas') is not null, (t.ele() -> 'prontas')::text);
select t.chk('candidata fraca do acervo não esconde que a leitura atrasou', t.def('caverna') ->> 'causa' = 'repor_do_acervo' or t.falta('Cavernas') ->> 'causa' = 'falha_de_coleta', t.falta('Cavernas')::text);
-- ordem: o mais relevante primeiro, mesmo no tema que já tem mais
select t.pronta('r30', 'Barragem grave', 'em_apuracao', ''), t.pronta('r31', 'Ferrovia comum', 'em_apuracao', 'texto pronto'), t.pronta('r32', 'Ferrovia empate', 'em_apuracao', ''), t.pronta('r33', 'Barragem empate', 'em_apuracao', '');
select t.prova('^r3[0-3]$'); select t.nota('r30', 'A', 95), t.nota('r31', 'B', 62), t.nota('r32', 'B', 70), t.nota('r33', 'B', 70);
select t.chk('acervo: relevância antes do tema menos coberto e do texto pronto; o tema só desempata', (select array_agg(x ->> 'id_evento' order by o) from jsonb_array_elements(public.carteira_reabastecimento('a2000000-0000-0000-0000-000000000000', 50) -> 'itens') with ordinality i(x, o) where x ->> 'id_evento' ~ '^r') = array['r30','r32','r33','r31','r20'], public.carteira_reabastecimento('a2000000-0000-0000-0000-000000000000', 50)::text);
select t.chk('repor com: o mais relevante primeiro', t.ele() #>> '{repor_com,0,id_evento}' = 'r30' and t.ele() #>> '{repor_com,3,id_evento}' = 'r31', (t.ele() -> 'repor_com')::text);
select t.chk('sugestão do tema também vai pela relevância, não por quem já tem texto', (select x #>> '{sugestoes,0,id_evento}' from jsonb_array_elements(t.div() -> 'temas') x where x ->> 'chave' = 'ferrovia') = 'r32');
-- abaixo do mínimo: a causa
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"estoque_minimo": 30}');
select t.chk('abaixo do mínimo com fonte sem leitura: falha de coleta', t.ele() ->> 'situacao' = 'abaixo_com_falha_de_coleta' and (t.ele() ->> 'faltam')::int = 20, t.ele()::text);
update public.carteira_temas set situacao = 'suspenso' where chave in ('outorga','ferrovia') and carteira_id = 'a2000000-0000-0000-0000-000000000000';
update public.execucoes set inicio = now() where id_execucao = 'EX-CAV';
select t.chk('abaixo do mínimo com fatos que servem esperando revisão', t.ele() ->> 'situacao' = 'abaixo_com_fatos_a_revisar', t.ele()::text);
update public.events set status_editorial = 'arquivado' where id_evento ~ '^r3[0-3]$';
select t.chk('abaixo do mínimo com tudo lido: ausência de fato relevante, aceita', t.ele() ->> 'situacao' = 'abaixo_sem_fato_relevante' and (t.ele() ->> 'candidatas_elegiveis')::int = 0, t.ele()::text);
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"criterios_estoque": {"prioridades": ["A","B"], "cobertura_minima_tema": 0}}');
select t.chk('a carteira pode desligar o pedido de busca', t.ele() -> 'buscar_mais' = '[]' and t.ele() #>> '{criterios,cobertura_minima_tema}' = '0', (t.ele() -> 'criterios')::text);
select t.chk('valor que não é número é recusado', t.falha($$select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"criterios_estoque": {"cobertura_minima_tema": "muito"}}')$$) like '%número inteiro%');
select t.chk('carteira de outra empresa não herda nada disto', (public.carteira_estoque_elegivel('a1000000-0000-0000-0000-000000000000') #>> '{criterios,cobertura_minima_tema}') = '1');
select t.chk('medir não mexeu em matéria nem em nota já gravada', (select count(*) from public.events where id_evento ~ '^r([1-9]|10)$' and status_editorial::text = 'pronto_para_publicar' and pre_release = 'texto') = 10 and (select h is not null and s is not null from antes_re));
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('outra empresa continua sem ler', t.falha($$select public.carteira_estoque_elegivel('a2000000-0000-0000-0000-000000000000')$$) is not null and t.falha($$select public.carteira_reabastecimento('a2000000-0000-0000-0000-000000000000')$$) is not null);
