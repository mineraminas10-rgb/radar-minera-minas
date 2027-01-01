-- Dados fictícios. A1 = carteira de teste; o sufixo "ligada" = carteira com a chave.
\set A '''a0000000-0000-0000-0000-000000000000'''
\set A1 '''a1000000-0000-0000-0000-000000000000'''
create function t.robo() returns void language sql as $$ select set_config('t.uid', '', false), set_config('t.role', 'service_role', false) $$;
create function t.aut(p jsonb) returns jsonb language plpgsql as $$ begin return public.carteira_autonomia_salvar('a1000000-0000-0000-0000-000000000000', p); end $$;
create function t.plan() returns jsonb language plpgsql as $$ begin return public.producao_planejar('a1000000-0000-0000-0000-000000000000'); end $$;
create function t.out(p_id text, p_empresa text, p_tipo text, p_processo text, p_modulo text default 'M6_outorgas') returns uuid language plpgsql as $$
declare v uuid := t.ev(p_id, p_modulo, 3, p_processo); begin
  update public.events set empresa = p_empresa, tipo_evento = p_tipo, titulo_fato = coalesce(p_empresa, '') || ' — ' || p_tipo, url_oficial = 'https://orgao.exemplo.gov.br/1' where id = v; return v; end $$;
-- RAD-105 ------------------------------------------------------------------------------------------------------
select t.out('frag', '(titular não identificado)', 'indeterminado', 'ato-6e26c2b31154'), t.out('frag-vazio', null, 'indeterminado', null),
  t.out('com-portaria', '(titular não identificado)', 'indeterminado', 'portaria-00199'), t.out('com-decisao', '(titular não identificado)', 'concessao_outorga', 'ato-1a2b3c'),
  t.out('com-titular', 'Mineradora Exemplo Ltda.', 'indeterminado', 'ato-9f8e7d'), t.out('ato-real', 'Agropecuária Exemplo Ltda.', 'retificacao', 'portaria-00007');
create table t.foto_ev as select id, md5(e::text) h from public.events e; create table t.foto_ia as select id from public.api_execucoes; create table t.foto_nota as select id, md5(s::text) h from public.event_scores s;
select t.chk('pedaço de tabela não é elegível e diz o motivo', not (t.el(x) ->> 'elegivel')::boolean and t.el(x) -> 'flags' ? 'fragmento_de_documento', t.el(x)::text) from unnest(array['frag','frag-vazio']) x;
select t.chk('o motivo vai com um que a função publicada já barra', t.el('frag') #>> '{flags,descartado_por_regra_deterministica}' = 'true');
select t.chk('com portaria, decisão ou titular continua elegível: ' || x, (t.el(x) ->> 'elegivel')::boolean, t.el(x)::text) from unnest(array['com-portaria','com-decisao','com-titular','ato-real']) x;
select t.sou('00000000-0000-0000-0000-00000000000a');
select public.carteira_ia_salvar(:A1, 'm6', atualidade || '{"aceita_fragmento":true}', prompt) from public.carteira_ia where carteira_id = :A1 and modulo = 'm6' and vigente;
select t.chk('a carteira pode escolher aceitar', (t.el('frag') ->> 'elegivel')::boolean, t.el('frag')::text);
select public.carteira_ia_salvar(:A1, 'm6', atualidade || '{"aceita_fragmento":false}', prompt) from public.carteira_ia where carteira_id = :A1 and modulo = 'm6' and vigente;
select t.chk('e voltar a barrar', not (t.el('frag') ->> 'elegivel')::boolean);
select t.chk('valor que não é sim ou não é recusado', app_private.carteira_ia_erro(atualidade || '{"aceita_fragmento":"sim"}', prompt) like 'aceita_fragmento%') from public.carteira_ia where carteira_id = :A1 and modulo = 'm6' and vigente;
select t.chk('eventos e notas ficaram iguais', not exists (select 1 from public.events e join t.foto_ev f using (id) where md5(e::text) <> f.h) and not exists (select 1 from public.event_scores s join t.foto_nota f using (id) where md5(s::text) <> f.h));
-- RAD-107/108 --------------------------------------------------------------------------------------------------
insert into public.carteiras (id, nome, empresa_id) values ('a2000000-0000-0000-0000-000000000000', 'Outra carteira', :A) on conflict do nothing;
create function t.tarefa(p_ev text, p_cart uuid, p_quando timestamptz) returns uuid language plpgsql as $$
declare v uuid; e uuid := t.ev(p_ev, 'M6_outorgas', 3, null, 'em_apuracao', p_cart); begin
  insert into public.api_execucoes (empresa_id, carteira_id, event_id, operacao, status, metadata) values ('a0000000-0000-0000-0000-000000000000', p_cart, e, 'analise_editorial', 'erro', '{}') returning id into v;
  insert into public.reavaliacoes_pos_ia (api_execucao_id, event_id, empresa_id, carteira_id, evidencias_na_analise, situacao, motivo, criada_em) values (v, e, 'a0000000-0000-0000-0000-000000000000', p_cart, '{}', 'pendente', 'teste', p_quando); return v; end $$;
select t.tarefa('cal-' || i, :A1, now() - interval '1 day' + make_interval(mins => i)) from generate_series(1, 8) i;
create table t.foto_cal as select api_execucao_id id, md5(r::text) h from public.reavaliacoes_pos_ia r;
create function t.oito() returns boolean language sql as $$ select count(*) = 8 and bool_and(md5(r::text) = f.h) from t.foto_cal f join public.reavaliacoes_pos_ia r on r.api_execucao_id = f.id $$;
create function t.res1() returns jsonb language sql as $$ select public.reavaliacao_pos_ia_reservar('a0000000-0000-0000-0000-000000000000') $$;
select t.chk('sem carteira ligada, nada é reservado', t.res1() is null and t.oito());
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('quem não é master não liga', t.falha($$select public.reavaliacao_carteira_salvar('a1000000-0000-0000-0000-000000000000', 'ligada')$$) like 'só o master%');
select t.sou('00000000-0000-0000-0000-00000000000a');
select public.reavaliacao_carteira_salvar(:A1, 'ligada', 'teste');
select t.chk('carteira ligada: as oito anteriores continuam intactas e fora da reserva', t.res1() is null and t.oito());
create table t.chave as select * from public.reavaliacao_carteira where carteira_id = :A1 and vigente;
select public.reavaliacao_carteira_salvar(:A1, 'ligada', 'de novo');
select t.chk('salvar de novo sem mudar não move a data de início', (select count(*) = 1 from public.reavaliacao_carteira where carteira_id = :A1) and (select r.valido_desde = c.valido_desde from public.reavaliacao_carteira r join t.chave c using (id)));
select t.tarefa('nova-fora', 'a2000000-0000-0000-0000-000000000000', now());
select t.chk('tarefa nova de carteira desligada não entra', t.res1() is null);
create table t.nova as select t.tarefa('nova', :A1, clock_timestamp()) id;
create table t.res_nova as select t.res1() j;
select t.chk('a tarefa nova da carteira ligada é a única reservada', (select j ->> 'api_execucao_id' = (select id::text from t.nova) and (j ->> 'tentativas')::int = 1 from t.res_nova) and t.oito(), (select j::text from t.res_nova));
select t.chk('a segunda leitura não reserva de novo', t.res1() is null);
select public.reavaliacao_carteira_salvar(:A1, 'desligada', 'parar'); select t.tarefa('nova-2', :A1, clock_timestamp());
select t.chk('desligar para na hora e guarda o histórico', t.res1() is null and (select count(*) = 2 from public.reavaliacao_carteira where carteira_id = :A1) and t.oito());
select public.reavaliacao_carteira_salvar(:A1, 'ligada', 'religar');
select t.chk('religar vale daquele momento em diante', t.res1() is null and t.oito());
select t.chk('visitante não lê a chave nem as rodadas', not has_table_privilege('anon', 'public.reavaliacao_carteira', 'select') and not has_table_privilege('anon', 'public.producao_rodadas', 'select') and not has_function_privilege('anon', 'public.reavaliacao_carteira_salvar(uuid,text,text)', 'execute'));
select t.sou('00000000-0000-0000-0000-00000000000b'); delete from public.usuario_empresas where usuario_id = '00000000-0000-0000-0000-00000000000b' and empresa_id = :A;
set role authenticated; select t.chk('outra empresa não vê a chave', (select count(*) from public.reavaliacao_carteira) = 0); reset role;
-- desdobramento de processo acompanhado, em evento que tem uma das oito em aberto
insert into public.sources (id, nome, url_base, empresa_id) values ('af100000-0000-0000-0000-000000000000', 'Fonte x', 'https://orgao.exemplo.gov.br', :A) on conflict do nothing;
insert into public.carteira_fontes (carteira_id, source_id, empresa_id) values (:A1, 'af100000-0000-0000-0000-000000000000', :A) on conflict do nothing;
create table t.regra as with r as (insert into public.regras_evento (nome, fonte_id, tipo_evento, versao, carteira_id, config_json, ativo, status_homologacao) values ('Régua x', 'af100000-0000-0000-0000-000000000000', 'x', 1, :A1, '{"schema":"radar-regra/1","chave":"regua-x","adaptador":"x"}', true, 'homologada') returning id) select id from r;
update public.events set regra_evento_id = (select id from t.regra), regra_evento_versao = 1 where id_evento = 'cal-1';
create function t.pede() returns uuid language plpgsql as $$ declare e uuid := (select id from public.events where id_evento = 'cal-1'); begin
  perform app_private.acompanhamento_pedir_reavaliacao(e, gen_random_uuid()); return (select tarefa_id from public.reavaliacoes_acompanhamento where event_id = e and concluida_em is null); end $$;
select t.sou('00000000-0000-0000-0000-00000000000a'); select public.reavaliacao_carteira_salvar(:A1, 'desligada', 'x');
create table t.d0 as select t.pede() id;
select t.chk('chave desligada: abre só a reavaliação editorial, sem tarefa parada e sem tocar nas oito', (select id is null from t.d0) and t.oito() and (select count(*) = 1 from public.reavaliacoes_acompanhamento));
select public.reavaliacao_carteira_salvar(:A1, 'ligada', 'x');
create table t.d1 as select t.pede() id;
select t.chk('chave ligada: cria tarefa própria e não reaproveita a antiga', (select id is not null and id not in (select id from t.foto_cal) from t.d1) and t.oito());
create table t.d2 as select t.pede() id;
select t.chk('o ato seguinte entra na mesma tarefa', (select d1.id = d2.id from t.d1, t.d2));
select t.chk('e essa tarefa é reservada', t.res1() ->> 'api_execucao_id' = (select id::text from t.d1) and t.oito());
-- RAD-031/101/057 ----------------------------------------------------------------------------------------------
select t.sou('00000000-0000-0000-0000-00000000000a'); select t.aut('{"modo":"simulacao"}'); update public.carteira_autonomia set valido_desde = now() + interval '1 hour' where false;
create function t.item(n int) returns jsonb language sql as $$ select public.producao_prontidao('a1000000-0000-0000-0000-000000000000') -> 'itens' -> (n - 1) $$;
select t.robo(); create table t.p1 as select t.plan() j; create table t.p2 as select t.plan() j;
select t.chk('duas rodadas no mesmo dia são um dia só, com a conta das rodadas', (select count(*) = 1 and max(rodadas) = 2 from public.producao_rodadas where carteira_id = :A1), (select jsonb_agg(z)::text from public.producao_rodadas z));
insert into public.producao_rodadas (carteira_id, dia, modo, empresa_id) select :A1, t.hoje() - i, 'simulacao', :A from generate_series(1, 2) i;
select t.sou('00000000-0000-0000-0000-00000000000a');
-- leitura(dias atrás, hora, coletor, resultado) da carteira A1
create function t.leu(d int, h int, c text, s text) returns void language sql as $$ insert into public.execucoes (id_execucao, inicio, ambiente, versao_coletor, status_final, empresa_id, carteira_id)
  select gen_random_uuid()::text, ((t.hoje() - d) + make_time(h, 0, 0)) at time zone 'America/Sao_Paulo', 'piloto', c, s, 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000' $$;
create function t.vale(d int) returns boolean language sql as $$ select app_private.producao_dia_valido('a1000000-0000-0000-0000-000000000000', t.hoje() - d) $$;
delete from public.execucoes where carteira_id = :A1;
select t.chk('três dias de rodada sem nenhuma leitura não valem', not (t.item(4) ->> 'ok')::boolean and t.item(4) ->> 'detalhe' like '%0 dias valem, de 3%', t.item(4)::text);
select t.leu(0, 6, 'm8-x', 'concluída'), t.leu(1, 6, 'm8-x', 'concluída'), t.leu(2, 6, 'm8-x', 'falha');
select t.chk('dia em que a fonte falhou não conta', t.vale(0) and t.vale(1) and not t.vale(2) and not (t.item(4) ->> 'ok')::boolean, t.item(4)::text);
select t.leu(2, 8, 'casos-prioritarios-v1', 'concluída'), t.leu(2, 9, 'gravacao-assistida-v1', 'concluída');
select t.chk('busca de casos e trabalho de uma pessoa não provam a leitura da fonte', not t.vale(2));
select t.leu(2, 10, 'm8-x', 'parcial');
select t.chk('leitura parcial não conta', not t.vale(2));
select t.leu(2, 15, 'm8-x', 'concluída');
select t.chk('a reserva da tarde que leu bem recupera o dia', t.vale(2));
select t.leu(2, 6, 'm6-y', 'falha');
select t.chk('um coletor que ficou sem leitura derruba o dia, mesmo com outro bom', not t.vale(2));
insert into public.producao_dias_abonados (carteira_id, dia, motivo, decidido_por) values (:A1, t.hoje() - 2, 'fonte desligada', 'editora'), (:A1, t.hoje() - 30, 'dia sem rodada', 'editora');
select t.chk('dia abonado conta, e a lista diz que foi abono', t.vale(2) and (t.item(4) ->> 'ok')::boolean and t.item(4) ->> 'detalhe' like '%3 dias valem, de 3 com rodada; abonados: 1', t.item(4)::text);
select t.chk('abono vale só naquele dia e carteira, e só o sistema lê a lista', not t.vale(3) and not has_table_privilege('authenticated', 'public.producao_dias_abonados', 'select') and not has_table_privilege('anon', 'public.producao_dias_abonados', 'insert'));
delete from public.producao_dias_abonados;
select t.chk('sem o abono, volta a não contar', not t.vale(2));
select t.leu(2, 16, 'm6-y', 'concluída');
select t.chk('três dias de simulação valem mesmo sem fato novo', (t.item(4) ->> 'ok')::boolean, t.item(4)::text);
insert into public.operacao_incidentes (empresa_id, carteira_id, tipo, alvo, gravidade, resumo) values (:A, :A1, 'estoque_baixo', 'x', 'alta', 'estoque 0 de 10');
select t.chk('estoque baixo é mostrado, mas não impede', (t.item(7) ->> 'ok')::boolean and t.item(7) ->> 'detalhe' like '%estoque 0 de 10%', t.item(7)::text);
insert into public.operacao_incidentes (empresa_id, carteira_id, tipo, alvo, gravidade, resumo) values (:A, :A1, 'fonte_sem_leitura', 'y', 'alta', 'fonte parada');
select t.chk('fonte parada continua impedindo', not (t.item(7) ->> 'ok')::boolean, t.item(7)::text);
create function t.quem(p_id text) returns text language sql as $$ select coalesce(j ->> 'motivo', j ->> 'responsavel') from (select app_private.producao_avaliar(e.id, a, now() - interval '9 days') j from public.events e join public.carteira_autonomia a on a.carteira_id = e.carteira_id and a.vigente where e.id_evento = p_id) q $$;
insert into public.event_scores (event_id, score_normalizado, prioridade, versao_score, vigente, empresa_id) select id, 70, 'B', 'CRIT-V2.0', true, :A from public.events where id_evento in ('ato-real','frag');
select t.chk('outorga real vai para a IA', t.quem('ato-real') = 'ia', t.quem('ato-real'));
select t.chk('pedaço de tabela não vira tarefa', t.quem('frag') = 'fato_incompleto', t.quem('frag'));
-- a elegibilidade de M1/M5/M7 exige prova documental que esta réplica não tem: aqui ela responde sim, para provar só o desvio
alter function public.ia_elegibilidade_evento_para_ia(uuid) rename to elig_real;
create function public.ia_elegibilidade_evento_para_ia(p uuid) returns jsonb language sql stable as $$ select '{"elegivel":true,"flags":{},"ia_sucesso_previo":false,"atualidade":{"classe":"fato_novo"}}'::jsonb $$;
select t.out('lic-' || m, 'Mineradora Exemplo', 'licenca', 'p-' || m, m) from unnest(array['M1_licenciamento','M5_audiencias_eia_rima','M7_copam_cmi']) m;
insert into public.event_scores (event_id, score_normalizado, prioridade, versao_score, vigente, empresa_id) select id, 70, 'B', 'CRIT-V2.0', true, :A from public.events where id_evento like 'lic-%';
select t.chk('licenciamento, audiência e Copam vão para uma pessoa: ' || m, t.quem('lic-' || m) = 'pessoa', t.quem('lic-' || m)) from unnest(array['M1_licenciamento','M5_audiencias_eia_rima','M7_copam_cmi']) m;
select t.chk('nenhuma chamada de IA foi feita', not exists (select 1 from public.api_execucoes where status in ('pendente','sucesso') and id not in (select id from t.foto_ia)));
