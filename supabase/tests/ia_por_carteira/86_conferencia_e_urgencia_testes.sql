-- Conferência, nexo, antecedente e urgência (20270138). Usa os casos t24-N de 85_24_trechos_testes.sql, no mesmo banco. O dia é 31/12/2026.
select set_config('radar.agora', '2026-12-31 12:00:00-03', false);
create function t.liga(p_modo text, p_dias text default '365') returns text language plpgsql as $$ begin
  perform public.regras_editoriais_salvar('3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'previa', (select config || jsonb_build_object('prova_impacto', jsonb_build_object('modo', p_modo, 'antecedente_dias', p_dias::int)) from public.regras_editoriais_carteira where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and vigente)); return null;
exception when check_violation then return sqlerrm; end $$;
create function t.m(p_n int) returns uuid language sql as $$ select id from public.licenciamento_marcacoes where event_id = t.eid('t24-' || p_n) and retirada_em is null order by marcada_em limit 1 $$;
create function t.e(p_n int, p_trecho text default null) returns uuid language sql as $$ select id from public.evidencias where event_id = t.eid('t24-' || p_n) and trecho_literal like coalesce(p_trecho, (select trecho from t.t24 where n = p_n)) order by created_at limit 1 $$;
create function t.conf(p_n int, p_c text, p_nexo uuid default null, p_cons text default null, p_desd uuid default null) returns jsonb language plpgsql as $$ begin return public.licenciamento_prova_conferir(t.m(p_n), p_c, p_nexo, p_cons, p_desd); exception when others then return jsonb_build_object('erro', sqlerrm); end $$;
create function t.ab(p_n int) returns jsonb language sql as $$ select public.licenciamento_prova_abrir(t.eid('t24-' || p_n)) $$;
create function t.ret(p_n int) returns jsonb language sql as $$ select t.ab(p_n) #> '{nota,retidas,0,motivos}' $$;
create function t.marca24(p_n int, p_oc text default 'constatado') returns jsonb language sql as $$ select t.marcar('t24-' || p_n, doc, trecho, p_oc, p_pag => pagina) from t.t24 where n = p_n $$;

-- desligada: tudo como antes
create table t.m86 (k text, j jsonb);
insert into t.m86 select 'antes', t.marca24(24);
select t.chk('desligada: marcar pontua como hoje, sem campo novo', (select t.pts(j) = 65 and not (j -> 'nota') ? 'retidas' from t.m86 where k = 'antes') and not t.ab(24) ? 'conferencia' and not t.ab(24) ? 'urgencia' and not (t.ab(24) #> '{marcacoes,0}') ? 'conferencia', t.ab(24)::text);
select t.chk('desligada: conferir é recusado', t.conf(24, 'conferida') ->> 'erro' like '%desligada nesta carteira');
create table t.notas86 as select (select md5(string_agg(s::text, '|' order by id)) from public.event_scores s) sc, (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select count(*) from public.api_execucoes) ia;
-- prévia: mostra o que reteria e não muda a nota
select t.chk('configuração inválida é recusada', t.liga('auto') like '%desligada, previa ou ligada' and t.liga('previa', '0') like '%1 a 9999');
select t.liga('previa');
select t.chk('prévia: a nota não muda, e a tela diz o que ficaria retido', t.pts(t.ab(24)) = 65 and t.ret(24) = '["conferencia_pendente","sem_nexo","antecedente"]', t.ab(24)::text);
insert into t.m86 select 'previa', t.conf(24, 'conferida', t.e(24), 'nao_comprovada');
select t.chk('prévia: conferir guarda a resposta e não grava nota', (select t.pts(j) = 65 and j #>> '{nota,gravada}' = 'false' from t.m86 where k = 'previa') and t.ret(24) = '["antecedente"]' and (select sc = (select md5(string_agg(s::text, '|' order by id)) from public.event_scores s) from t.notas86), t.ab(24)::text);
select t.chk('a conferência fica na auditoria, com o antes e o depois', (select count(*) = 1 and bool_and(valor_anterior ->> 'conferencia' is null and valor_novo ->> 'conferencia' = 'conferida') from public.admin_auditoria where acao = 'licenciamento_prova_conferir'));

-- ligada
select t.liga('ligada');
insert into t.m86 select '3', t.marca24(3) union all select '13', t.marca24(13) union all select '20', t.marca24(20);
select t.chk('marcação sem conferência não pontua', t.pts(t.ab(3)) = 0 and t.pts(t.ab(13)) = 0 and t.pts(t.ab(20)) = 0);
insert into t.m86 select 'c13', t.conf(13, 'fonte_inacessivel');
select t.chk('trecho 13: fonte inacessível fica pendente e não pontua', t.pts(t.ab(13)) = 0 and t.ret(13) @> '["fonte_inacessivel"]' and t.ab(13) #>> '{marcacoes,0,conferencia}' = 'fonte_inacessivel', t.ab(13)::text);
insert into t.m86 select 'c3', t.conf(3, 'conferida');
select t.chk('trecho 3: o fato fica registrado, sem autoria e sem ponto', t.pts(t.ab(3)) = 0 and t.ab(3) #>> '{marcacoes,0,ocorrencia}' = 'constatado' and t.ret(3) = '["sem_nexo","antecedente"]', t.ab(3)::text);
insert into t.m86 select 'c20', t.conf(20, 'conferida', null, 'comprovada');
select t.chk('trecho 20: a notícia oficial comprova o fato e a consequência, mas falta o vínculo', t.ab(20) #>> '{marcacoes,0,consequencia}' = 'comprovada' and t.pts(t.ab(20)) = 0 and t.ret(20) @> '["sem_nexo"]', t.ab(20)::text);
select t.chk('a notícia não serve para provar o responsável', t.conf(20, 'conferida', t.e(20)) ->> 'erro' like '%notícia e estudo da empresa não servem');
select t.chk('trecho 24: sem desdobramento, o fato de 2019 é antecedente e não pontua', t.pts(t.ab(24)) = 0 and t.ret(24) = '["antecedente"]', t.ab(24)::text);
select t.chk('o próprio trecho, trecho antigo ou de outro caso não prova desdobramento', t.conf(24, 'conferida', t.e(24), null, t.e(24)) ->> 'erro' like '%com data atual' and t.conf(24, 'conferida', t.e(24), null, t.e(3)) ->> 'erro' like '%com data atual'
  and t.conf(24, 'conferida', t.e(24), null, t.evi('t24-24','parecer_tecnico','A área foi embargada pela fiscalização em 10/03/2020','p. 16')) ->> 'erro' like '%com data atual');
select t.evi('t24-24','parecer_tecnico','Em 19/11/2026 a licença corretiva regularizou a supressão feita sem autorização','p. 17');
insert into t.m86 select 'c24', t.conf(24, 'conferida', t.e(24), 'nao_comprovada', t.e(24, '%corretiva regularizou%'));
select t.chk('trecho 24: com documento, vínculo e desdobramento, volta a pontuar; consequência não muda a conta', t.pts(t.ab(24)) = 65 and t.ab(24) #> '{nota,retidas}' = '[]', t.ab(24)::text);
select t.evi('t24-3','parecer_tecnico','Há risco de contaminação da nascente que abastece a comunidade','p. 9');
select t.chk('antiguidade não apaga a relevância: o fato antigo fica registrado e a prioridade de apuração do caso não muda', t.ab(3) #>> '{marcacoes,0,ocorrencia}' = 'constatado' and t.ab(3) #>> '{prioridade_apuracao,nivel}' = 'alta', t.ab(3)::text);
select t.liga('ligada', '9999');
select t.chk('o prazo do antecedente é da carteira', t.ret(3) = '["sem_nexo"]', t.ret(3)::text);
select t.liga('ligada');
select t.chk('datas: ano de norma, de processo e quantidade não contam', app_private.licenciamento_data_do_trecho('conforme o Decreto 44.844, de 25 de junho de 2008, e o auto 211582/2019, de 2000 pessoas') is null
  and app_private.licenciamento_data_do_trecho('entre os anos de 2012 e 2016, evidenciando a conversão') = '2016-12-31' and app_private.licenciamento_data_do_trecho('No dia 27/09/2019 e em 99/99/2025') = '2019-09-27');
select t.chk('24 trechos: só 2, 3, 9, 20 e 24 falam de data com mais de um ano', (select array_agg(n order by n) from t.t24 where app_private.licenciamento_trecho_antigo(trecho, '{"antecedente_dias": 365}')) = '{2,3,9,20,24}', (select string_agg(n || ':' || app_private.licenciamento_data_do_trecho(trecho), ' ') from t.t24));
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('quem não é master não confere', t.conf(24, 'pendente') ->> 'erro' like 'só o master%');
select t.sou('00000000-0000-0000-0000-00000000000a');

-- marcação e nota anteriores à ligação não mudam
select t.chk('marcação feita antes de ligar, sem conferência, vale como antes', app_private.licenciamento_retencao(m.id, app_private.prova_impacto_config(m.event_id)) = '{}' and t.pts(public.licenciamento_prova_abrir(m.event_id)) = 95)
  from public.licenciamento_marcacoes m where m.event_id = t.eid('turmalina') and m.retirada_em is null and m.grau = 'grave';

-- urgência
update public.events set tipo_evento = 'audiencia_publica_licenciamento', data_publicacao = '2026-11-18', data_evento = '2027-01-01' where id = t.eid('t24-7');
update public.events set tipo_evento = 'audiencia_publica_licenciamento', data_publicacao = '2026-12-30', data_evento = '2027-02-12' where id = t.eid('t24-18');
update public.events set tipo_evento = 'audiencia_publica_licenciamento', data_publicacao = '2026-12-30', data_evento = null where id = t.eid('t24-23');
select t.chk('trecho 7: o prazo é o publicado pela Semad, 01/01/2027, e não a soma de 45 dias, que daria outro dia', t.ab(7) -> 'urgencia' = '{"tipo": "pedido_de_audiencia", "data": "2027-01-01", "dias": 1, "proximo": true}' and date '2026-11-18' + 45 <> date '2027-01-01' and t.pts(t.ab(7)) = 0, t.ab(7)::text);
select t.chk('trecho 18: o prazo aparece, sem mudar a nota', (t.ab(18) #>> '{urgencia,data}') = '2027-02-12' and t.pts(t.ab(18)) = 0 and t.notas('t24-18') = 0, t.ab(18)::text);
select t.chk('sem data publicada não há prazo: nada é calculado', t.ab(23) -> 'urgencia' = 'null'::jsonb and t.ab(1) -> 'urgencia' = 'null'::jsonb, t.ab(23)::text);
update public.events set data_evento = data_publicacao where id = t.eid('t24-23');
select t.chk('caso antigo, em que a data do evento repete a da publicação: não vira prazo', t.ab(23) -> 'urgencia' = 'null'::jsonb);
select t.chk('nenhuma chamada de IA, e os casos fora do teste ficam iguais', (select ia = (select count(*) from public.api_execucoes) from t.notas86));
select t.liga('desligada');
select t.chk('desligar devolve a tela de hoje', not t.ab(24) ? 'conferencia' and t.pts(t.ab(3)) = 65);
