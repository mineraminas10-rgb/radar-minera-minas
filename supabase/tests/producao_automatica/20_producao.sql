\set A1 '''a1000000-0000-0000-0000-000000000000'''
\set A2 '''a2000000-0000-0000-0000-000000000000'''
-- começa limpo: os orçamentos do teste anterior deixam de valer
update public.ia_orcamentos set vigente = false; delete from public.api_execucoes; delete from public.empresa_api_config;
create function t.aut(p jsonb, p_cart uuid default 'a1000000-0000-0000-0000-000000000000') returns jsonb language plpgsql as $$ begin return public.carteira_autonomia_salvar(p_cart, p); end $$;
create function t.robo() returns void language sql as $$ select set_config('t.uid', '', false), set_config('t.role', 'service_role', false) $$;
create function t.plan(p_cart uuid default 'a1000000-0000-0000-0000-000000000000') returns jsonb language plpgsql as $$ begin return public.producao_planejar(p_cart); end $$;
create function t.novo(p_id text, p_prio text, p_resumo text default null, p_modulo text default 'M6_outorgas', p_dias int default 2, p_url text default 'https://orgao.exemplo.gov.br/1', p_prova boolean default true, p_titulo text default null, p_processo text default null, p_nota numeric default 50) returns uuid language plpgsql as $$
declare v uuid;
begin
  insert into public.events (id_evento, titulo_fato, resumo_factual, tipo_evento, status_editorial, empresa_id, carteira_id, modulo, data_evento, url_oficial, processo, municipio)
  values (p_id, coalesce(p_titulo, 'Fato ' || p_id), p_resumo, 'outorga', 'em_apuracao', 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', p_modulo::public.modulo_semad, t.hoje() - p_dias, p_url, p_processo, 'Itabira') returning id into v;
  if p_prova then insert into public.evidencias (event_id, trecho_literal, empresa_id, campo_sustentado) values (v, 'trecho', 'a0000000-0000-0000-0000-000000000000', 'x'); end if;
  if p_prio is not null then insert into public.event_scores (event_id, score_normalizado, prioridade, versao_score, vigente, empresa_id) values (v, p_nota, p_prio::public.prioridade_editorial, 'CRIT-V2.0', true, 'a0000000-0000-0000-0000-000000000000'); end if;
  return v;
end $$;
create function t.fila(p text) returns public.producao_tarefas language sql as $$ select x from public.producao_tarefas x join public.events e on e.id = x.event_id where e.id_evento = p order by x.created_at desc limit 1 $$;
create function t.motivo(p_id text) returns text language sql as $$ select app_private.producao_avaliar(e.id, a, a.valido_desde) ->> 'motivo' from public.events e join public.carteira_autonomia a on a.carteira_id = e.carteira_id and a.vigente where e.id_evento = p_id $$;
\set LONGO '''A Semad publicou a outorga de uso de água para a mineradora em Itabira, com vazão de 120 metros cúbicos por hora e validade de dez anos, segundo o ato oficial.'''
create table t.acervo as select id, md5(e::text) h from public.events e; create table t.notas as select id, md5(s::text) h from public.event_scores s;

select t.robo();
select t.chk('sem configuração a carteira está desligada', t.plan() ->> 'situacao' = 'desligada');
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.aut('{"modo":"simulacao","max_tarefas_dia":50,"max_ia_dia":50}');
select t.robo(); select t.plan();
select t.chk('ligar não puxa o acervo: nenhum evento antigo vira tarefa', (select count(*) from public.producao_tarefas) = 0 and (select count(*) from public.events) > 20, t.plan()::text);
select pg_sleep(0.01);
select t.novo('n-simples', 'A', :LONGO), t.novo('n-ia', 'B'), t.novo('n-d', 'D', :LONGO), t.novo('n-semnota', null, :LONGO), t.novo('n-semprova', 'A', :LONGO, 'M6_outorgas', 2, 'https://x', false),
       t.novo('n-semlink', 'A', :LONGO, 'M6_outorgas', 2, null), t.novo('n-antigo', 'A', :LONGO, 'M6_outorgas', 60), t.novo('n-sem-ia', 'B', 'curto', 'M7_copam_cmi');
select t.novo('n-vazio', 'A', :LONGO, 'M6_outorgas', 2, 'https://x', true, '(titular não identificado) — indeterminado');
select t.novo('n-dup1', 'B', :LONGO, 'M6_outorgas', 3, 'https://x', true, 'Mesmo fato', 'P-9'), pg_sleep(0.01); select t.novo('n-dup2', 'A', :LONGO, 'M6_outorgas', 3, 'https://y', true, 'Mesmo Fato', 'P-9');
create temp table antes_sim as select (select count(*) from public.producao_tarefas) q;
select t.chk('simular não grava nada', (public.producao_simular(:A1, '{}', now() - interval '1 hour') ->> 'fatos')::int >= 10 and (select count(*) from public.producao_tarefas) = 0);
select t.plan();
select t.chk('motivo de cada um que ficou de fora', t.motivo('n-d') = 'faixa_d_so_com_pessoa' and t.motivo('n-semnota') = 'sem_nota' and t.motivo('n-semprova') = 'sem_prova' and t.motivo('n-semlink') = 'sem_fonte' and t.motivo('n-antigo') = 'ato_antigo' and t.motivo('n-dup2') = 'duplicado',
  concat_ws(',', t.motivo('n-d'), t.motivo('n-semnota'), t.motivo('n-semprova'), t.motivo('n-semlink'), t.motivo('n-antigo'), t.motivo('n-dup2')));
select t.chk('registro sem titular identificado não vira matéria', t.motivo('n-vazio') = 'fato_incompleto', t.motivo('n-vazio'));
select t.chk('sem nota só entra se a carteira aceitar, e fica no fim da ordem', (public.producao_simular(:A1, '{"aceita_sem_nota":true}', now() - interval '1 hour') #>> '{ficaram_fora,sem_nota}') is null and (public.producao_simular(:A1, '{}', now() - interval '1 hour') #>> '{ficaram_fora,sem_nota}')::int = 1, public.producao_simular(:A1, '{"aceita_sem_nota":true}', now() - interval '1 hour')::text);
select t.chk('o mais barato que resolve: texto dos dados, IA ou pessoa', (t.fila('n-simples')).responsavel = 'texto_simples' and (t.fila('n-ia')).responsavel = 'ia' and (t.fila('n-sem-ia')).responsavel = 'pessoa', (t.fila('n-sem-ia'))::text);
select t.chk('a tarefa traz tudo o que o pedido precisa', (select bool_and(tarefa.fato ->> 'titulo' is not null and cardinality(tarefa.evidencias) > 0 and tarefa.motivo <> '' and tarefa.criterio_aceite <> '' and tarefa.prazo > now() and tarefa.versao_regras ? 'autonomia' and tarefa.versao_regras ? 'score') from public.producao_tarefas tarefa));
select t.chk('em simulação nada fica para executar e nenhum texto é gravado', (select bool_and(situacao = 'simulada') from public.producao_tarefas) and public.producao_reservar(:A1, 'ia') is null and (select count(*) from public.events where id_evento like 'n-%' and pre_release is not null) = 0);
create temp table q1 as select count(*) q from public.producao_tarefas; select t.plan();
select t.chk('rodar de novo não repete tarefa', (select count(*) from public.producao_tarefas) = (select q from q1) and t.motivo('n-ia') = 'ja_tem_tarefa');

-- piloto
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"modo":"piloto","max_tarefas_dia":4,"max_ia_dia":2}'); select t.robo(); select t.plan();
select t.chk('passar da simulação ao piloto recomeça do zero: o que passou antes não entra', (select count(*) from public.producao_tarefas where modo = 'piloto') = 0);
select pg_sleep(0.01); select t.novo('p1', 'C', null, 'M6_outorgas', 2, 'https://x', true, null, null, 40), t.novo('p2', 'A', null, 'M6_outorgas', 2, 'https://x', true, null, null, 90), t.novo('p3', 'B', null, 'M6_outorgas', 2, 'https://x', true, null, null, 70), t.novo('p4', 'B', :LONGO), t.novo('p5', 'C', :LONGO), t.novo('p6', 'C', :LONGO);
select t.plan();
select t.chk('limite de IA e de tarefas do dia respeitados, pelo mais relevante', (t.fila('p2')).responsavel = 'ia' and (t.fila('p3')).responsavel = 'ia' and t.fila('p1') is null and (select count(*) from public.producao_tarefas where modo = 'piloto') = 4, (select string_agg(fato ->> 'id_evento', ',') from public.producao_tarefas where modo = 'piloto'));
select t.chk('quem passou do limite espera a próxima rodada, sem se perder', t.motivo('p1') is null and (t.plan() #>> '{ficaram_fora,limite_do_dia}')::int = 2, t.plan()::text);
create temp table r1 as select public.producao_reservar(:A1, 'texto_simples') j;
select public.producao_texto_simples((select (j ->> 'id')::uuid from r1));
select t.chk('texto simples vai para o editor sem mudar status nem revisão', (select e.pre_release like 'Título: %Fonte: %sem IA%' and e.status_editorial::text = 'em_apuracao' and e.revisao_humana = 'Pendente' from public.events e where e.id = (select (j ->> 'event_id')::uuid from r1)) and (select situacao from public.producao_tarefas where id = (select (j ->> 'id')::uuid from r1)) = 'aguardando_editor', (select pre_release from public.events where id = (select (j ->> 'event_id')::uuid from r1)));
create temp table r2 as select public.producao_reservar(:A1, 'texto_simples') j;
update public.events set pre_release = 'texto da pessoa' where id = (select (j ->> 'event_id')::uuid from r2);
select t.chk('se o editor escreveu antes, o texto dele fica', public.producao_texto_simples((select (j ->> 'id')::uuid from r2)) ->> 'situacao' = 'recusada' and (select pre_release from public.events where id = (select (j ->> 'event_id')::uuid from r2)) = 'texto da pessoa');
-- IA: trava do banco
create function t.auto(p_tarefa uuid, p_ev uuid, p_extra jsonb default '{}') returns uuid language sql as $$
  insert into public.api_execucoes (empresa_id, carteira_id, event_id, operacao, modelo, metadata) values ('a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', p_ev, 'analise_editorial', 'modelo-x',
    '{"origem":"automatica","reserva":{"usd":0.01,"tokens":10}}'::jsonb || jsonb_build_object('tarefa_id', p_tarefa) || p_extra) returning id $$;
select t.chk('chamada automática sem tarefa é recusada', t.falha($$select t.auto(null, null)$$) like 'automatica_nao_autorizada:tarefa%');
select t.chk('tarefa que ainda está na fila não autoriza chamada', t.falha(format('select t.auto(%L, %L)', (t.fila('p2')).id, (t.fila('p2')).event_id)) like 'automatica_nao_autorizada:tarefa%');
create temp table r3 as select public.producao_reservar(:A1, 'ia') j;
select t.chk('a IA pega primeiro o mais relevante', (select j #>> '{fato,id_evento}' from r3) = 'p2', (select j::text from r3));
select public.producao_encerrar((t.fila('p2')).id, 'na_fila', '{"motivo":"orcamento"}');
select t.chk('chamada que nem saiu devolve a tarefa inteira para a fila', (t.fila('p2')).situacao = 'na_fila' and (t.fila('p2')).tentativas = 0);
select public.producao_reservar(:A1, 'ia');
select t.chk('reservada, mas sem teto de gasto: não sai', t.falha(format('select t.auto(%L, %L)', (t.fila('p2')).id, (t.fila('p2')).event_id)) like 'orcamento_ausente%', t.falha(format('select t.auto(%L, %L)', (t.fila('p2')).id, (t.fila('p2')).event_id)));
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.orc('{"escopo":"global","limite_dia_usd":1,"limite_mes_usd":10}'), t.orc('{"escopo":"empresa","empresa_id":"a0000000-0000-0000-0000-000000000000","limite_dia_usd":1,"limite_mes_usd":5}'), t.orc('{"escopo":"carteira","carteira_id":"a1000000-0000-0000-0000-000000000000","limite_dia_usd":1,"limite_mes_usd":2}');
select t.robo();
select t.chk('tarefa de um evento não serve para outro', t.falha(format('select t.auto(%L, %L)', (t.fila('p2')).id, (t.fila('p3')).event_id)) like 'automatica_nao_autorizada:tarefa%');
create temp table x1 as select t.auto((t.fila('p2')).id, (t.fila('p2')).event_id) id;
select t.chk('com tarefa e teto, sai uma vez só', t.falha(format('select t.auto(%L, %L)', (t.fila('p2')).id, (t.fila('p2')).event_id)) like 'automatica_nao_autorizada:limite_da_tarefa%');
select t.chk('depois que a chamada saiu, a tarefa não volta para a fila', t.falha(format('select public.producao_encerrar(%L, ''na_fila'')', (t.fila('p2')).id)) like 'a chamada já saiu%');
select t.chk('não se declara entregue sem resposta validada', t.falha(format('select public.producao_encerrar(%L, ''aguardando_editor'', ''{}'', %L)', (t.fila('p2')).id, (select id from x1))) like 'sem resposta validada%');
update public.api_execucoes set status = 'sucesso', custo_estimado_usd = 0.001, total_tokens = 900 where id = (select id from x1);
select t.chk('entregue ao editor com a chamada ligada à tarefa', public.producao_encerrar((t.fila('p2')).id, 'aguardando_editor', '{}', (select id from x1)) ->> 'situacao' = 'aguardando_editor');
select t.chk('caso já analisado não volta para a IA', t.motivo('p2') = 'ja_tem_tarefa' and (select app_private.producao_avaliar(e.id, a, a.valido_desde) ->> 'motivo' from public.events e, (select * from public.carteira_autonomia where vigente) a where e.id_evento = 'n-ia') is not null);
-- queda no meio: a resposta chegou, a rotina morreu
create temp table r4 as select public.producao_reservar(:A1, 'ia') j; create temp table x2 as select t.auto((t.fila('p3')).id, (t.fila('p3')).event_id) id;
update public.api_execucoes set status = 'sucesso', custo_estimado_usd = 0.001 where id = (select id from x2); update public.producao_tarefas set reservada_ate = now() - interval '1 minute' where id = (t.fila('p3')).id;
select t.chk('retomada: aproveita a resposta que chegou, sem chamar de novo', public.producao_reservar(:A1, 'ia') is null and (t.fila('p3')).situacao = 'aguardando_editor' and (t.fila('p3')).api_execucao_id = (select id from x2));
-- ato novo em caso antigo
insert into public.evidencias (event_id, trecho_literal, empresa_id, campo_sustentado, created_at) select id, 'decisão nova', empresa_id, 'novidade_material', now() from public.events where id_evento = 'n-ia';
insert into public.evidencias (event_id, trecho_literal, empresa_id, campo_sustentado, created_at) select id, 'mesma coisa', empresa_id, 'qualquer', now() from public.events where id_evento = 'n-sem-ia';
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"max_tarefas_dia":50,"max_ia_dia":50}'); select t.robo(); select t.plan();
select t.chk('caso antigo só volta com ato novo provado', (t.fila('n-ia')).modo = 'piloto' and ((t.fila('n-ia')).fato ->> 'novo_ato')::boolean and (t.fila('n-sem-ia')).modo = 'simulacao', (t.fila('n-ia'))::text);
select t.chk('ajustar limite não muda o ponto de partida', (select valido_desde from public.carteira_autonomia where vigente and carteira_id = :A1) = (select min(valido_desde) from public.carteira_autonomia where modo = 'piloto' and carteira_id = :A1));
-- especialista: só o complexo, um só, e ninguém é chamado
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('especialista sem motivo, aceite, prazo ou condição é recusado', t.falha($$select t.aut('{"especialistas":[{"papel":"contexto"}]}')$$) is not null and t.falha($$select t.aut('{"especialistas":[{"papel":"contexto","motivo":"caso com muitos atos","aceite":"linha do tempo com prova","prazo_horas":24,"limite_usd":0.1,"limite_chamadas":2,"quando":{}}]}')$$) like '%quando%');
select t.aut('{"especialistas":[{"papel":"contexto","motivo":"processo com vários atos: falta a história do caso","aceite":"linha do tempo com prova de cada ato","prazo_horas":24,"limite_usd":0.1,"limite_chamadas":2,"quando":{"prioridades":["A","B"],"atos_do_mesmo_processo":2}},{"papel":"verificacao","motivo":"caso forte com uma prova só","aceite":"segunda fonte oficial ou registro de que não há","prazo_horas":12,"limite_usd":0,"limite_chamadas":0,"quando":{"prioridades":["A"],"evidencias_ate":1}}]}');
select t.robo(); select pg_sleep(0.01);
select t.novo('c1', 'B', :LONGO, 'M7_copam_cmi', 9, 'https://x', true, null, 'PROC-1'), t.novo('c2', 'C', :LONGO, 'M7_copam_cmi', 5, 'https://x', true, null, 'PROC-1'), t.novo('c3', 'A', :LONGO, 'M7_copam_cmi', 1, 'https://x', true, null, 'PROC-1'), t.novo('c4', 'A', :LONGO), t.novo('c5', 'B', :LONGO);
select t.plan();
select t.chk('fato simples não vai para especialista', (t.fila('c5')).responsavel = 'texto_simples' and (t.fila('c2')).responsavel = 'texto_simples');
select t.chk('caso complexo vai para um especialista só, o certo', (t.fila('c3')).papel = 'contexto' and (t.fila('c1')).papel = 'contexto' and (t.fila('c4')).papel = 'verificacao' and (select max(n) from (select count(*) n from public.producao_tarefas where modo = 'piloto' group by event_id) q) = 1);
select t.chk('a tarefa do especialista leva limite, prazo e aceite; a rotina não a executa', (t.fila('c3')).limite_usd = 0.1 and (t.fila('c3')).limite_chamadas = 2 and (t.fila('c3')).criterio_aceite like 'linha do tempo%' and t.falha($$select public.producao_reservar('a1000000-0000-0000-0000-000000000000', 'especialista')$$) like '%não executa%');
select t.chk('duplicado não é delegado', (select count(*) from public.producao_tarefas x join public.events e on e.id = x.event_id where e.id_evento = 'n-dup2') = 0);
select t.chk('o pedido não muda depois de criado e tarefa encerrada não reabre', t.falha($$update public.producao_tarefas set motivo = 'outro'$$) like '%não muda%' and t.falha(format('update public.producao_tarefas set situacao = ''na_fila'' where id = %L', (t.fila('p2')).id)) like '%não reabre%' and t.falha('delete from public.producao_tarefas') is not null);
-- freio
create temp table f as select public.producao_reservar(:A1, 'texto_simples') ->> 'id' id from generate_series(1, 3);
select public.producao_encerrar(id::uuid, 'falhou', '{"motivo":"teste"}') from f where id is not null;
select t.chk('três falhas seguidas param a carteira', t.plan() ->> 'motivo' = 'falhas_seguidas' and public.producao_reservar(:A1, 'texto_simples') is null, t.plan()::text);
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"observacao":"corrigido"}'); select t.robo();
select t.chk('salvar de novo retoma', t.plan() ->> 'situacao' = 'planejada');
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"min_avaliadas":1,"max_rejeicao_pct":50}'); select t.novo('g1', 'B', :LONGO); select t.robo(); select t.plan();
create temp table g as select public.producao_reservar(:A1, 'texto_simples') j; select public.producao_texto_simples((select (j ->> 'id')::uuid from g)); update public.events set status_editorial = 'descartado' where id = (select (j ->> 'event_id')::uuid from g);
select t.chk('editor recusando demais também para', t.plan() ->> 'motivo' = 'editor_recusou_demais', (select j::text from g) || t.plan()::text);
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.novo('z1', 'B', :LONGO); select t.aut('{"min_avaliadas":10}'); select t.robo(); select t.plan();
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"modo":"desligado"}'); select t.robo();
select t.chk('desligar esvazia a fila e para tudo', (select count(*) from public.producao_tarefas where situacao = 'na_fila') = 0 and (t.fila('z1')).situacao = 'cancelada' and t.plan() ->> 'situacao' = 'desligada', (t.fila('z1'))::text);
-- acesso e preservação
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('outra empresa não configura, não simula e não vê a fila', t.falha($$select t.aut('{"modo":"piloto"}')$$) like 'só o master%' and t.falha($$select public.producao_simular('a1000000-0000-0000-0000-000000000000')$$) is not null and t.falha($$select t.plan()$$) like 'só a rotina%');
set role authenticated; select t.chk('nem lendo as tabelas', (select count(*) from public.producao_tarefas) = 0 and (select count(*) from public.carteira_autonomia) = 0); reset role;
select t.chk('o acervo e as notas de antes não mudaram em nada', not exists (select 1 from t.acervo x join public.events e using (id) where md5(e::text) <> x.h) and not exists (select 1 from t.notas x left join public.event_scores s using (id) where s.id is null or md5(s::text) <> x.h));
select t.sou('00000000-0000-0000-0000-00000000000a');
