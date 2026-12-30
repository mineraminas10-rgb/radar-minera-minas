\set A '''a0000000-0000-0000-0000-000000000000'''
\set A1 '''a1000000-0000-0000-0000-000000000000'''
\set A2 '''a2000000-0000-0000-0000-000000000000'''
\set B1 '''b1000000-0000-0000-0000-000000000000'''
delete from public.api_execucoes;
do $$ begin alter table public.api_execucoes disable trigger trg_zy_producao; exception when undefined_object then null; end $$;   -- aqui só o orçamento; a trava da tarefa é testada em 20_producao.sql
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('sem orçamento, a chamada feita por uma pessoa segue como hoje', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', null)$$) is null);
select t.chk('sem orçamento, a chamada automática é recusada e diz o que falta', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.01, '{"origem":"automatica"}')$$) like 'orcamento_ausente:global, empresa, carteira%', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.01, '{"origem":"automatica"}')$$));
delete from public.api_execucoes;
select t.orc('{"escopo":"global","limite_dia_usd":1,"limite_mes_usd":10}'), t.orc(jsonb_build_object('escopo','empresa','empresa_id',:A,'limite_dia_usd',0.5,'limite_mes_usd',5)), t.orc(jsonb_build_object('escopo','carteira','carteira_id',:A1,'limite_dia_usd',0.2,'limite_mes_usd',2,'limite_dia_chamadas',3));
select t.ch(:A1, 0.05, '{"origem":"automatica"}');
select t.chk('com os três tetos a automática passa e guarda quais tetos valeram', (select jsonb_array_length(metadata -> 'orcamentos') from public.api_execucoes) = 3, (select metadata::text from public.api_execucoes limit 1));
select t.chk('com teto, chamada sem estimativa de custo não sai', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', null)$$) like 'custo_sem_estimativa:%');
select t.chk('o que está em andamento já conta: a reserva fecha o teto da carteira', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.16)$$) like 'orcamento_excedido:carteira:dia_usd%', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.16)$$));
select t.chk('a outra carteira da empresa tem o próprio espaço', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.16)$$) is null);
select t.chk('a soma das carteiras não passa do teto da empresa', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.30)$$) like 'orcamento_excedido:empresa:dia_usd%');
select t.chk('a outra empresa não gasta desta', t.falha($$select t.ch('b1000000-0000-0000-0000-000000000000', 0.30)$$) is null);
select t.chk('nem todas juntas passam do global', t.falha($$select t.ch('b1000000-0000-0000-0000-000000000000', 0.50)$$) like 'orcamento_excedido:global:dia_usd%');
update public.api_execucoes set status = 'sucesso', custo_estimado_usd = 0.001, total_tokens = 900, metadata = '{"x":1}' where carteira_id = :A1;
select t.chk('os tetos que valeram continuam registrados depois da resposta', (select jsonb_array_length(metadata -> 'orcamentos') from public.api_execucoes where carteira_id = :A1 limit 1) = 3);
select t.chk('terminada a chamada, vale o custo real e a sobra volta', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.16)$$) is null);
update public.api_execucoes set status = 'erro', custo_estimado_usd = null where carteira_id = :A1 and status = 'pendente';
select t.chk('chamada que caiu sem custo conhecido continua contando pela reserva', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.10)$$) like 'orcamento_excedido:carteira:dia_usd%');
select t.ch(:A1, 0.001);
select t.chk('limite de quantidade de chamadas por dia', t.falha($$select t.ch('a1000000-0000-0000-0000-000000000000', 0.001)$$) like 'orcamento_excedido:carteira:dia_chamadas%');
insert into public.api_execucoes (empresa_id, carteira_id, operacao, status, metadata) values (:A, :A1, 'analise_editorial', 'bloqueado_limite', '{}'), (:A, :A1, 'analise_editorial', 'reutilizado', '{}');
select t.chk('recusa e resposta reaproveitada não gastam nem são barradas', (select count(*) from public.api_execucoes where status in ('bloqueado_limite','reutilizado')) = 2 and (select (x #>> '{usado,dia_chamadas}')::int from jsonb_array_elements(public.ia_orcamento_painel()) x where x ->> 'escopo' = 'carteira') = 3, public.ia_orcamento_painel()::text);
-- ontem e mês passado
update public.api_execucoes set created_at = now() - interval '40 days';
select t.chk('gasto de outro mês não conta', (select bool_and((x #>> '{usado,mes_usd}')::numeric = 0) from jsonb_array_elements(public.ia_orcamento_painel()) x));
delete from public.api_execucoes;
-- agente, função e modelo
select t.orc('{"escopo":"agente","chave":"noe","limite_dia_chamadas":1}'), t.orc('{"escopo":"funcao","chave":"analise_editorial","limite_dia_usd":0.05}'), t.orc('{"escopo":"modelo","chave":"modelo-caro","limite_dia_usd":0}');
select t.ch(:A2, 0.01, '{"agente":"noe"}');
select t.chk('teto do agente', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.01, '{"agente":"noe"}')$$) like 'orcamento_excedido:agente:dia_chamadas%' and t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.01, '{"agente":"outro"}')$$) is null);
select t.chk('teto da função', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.04)$$) like 'orcamento_excedido:funcao:dia_usd%' and t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.04, '{}', null, 'classificacao')$$) is null);
select t.chk('modelo com limite zero fica proibido, pelo nome pedido', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.0001, '{"modelo_pedido":"modelo-caro"}')$$) like 'orcamento_excedido:modelo:dia_usd%');
-- repetição
select t.ch(:A2, 0.001, '{}', 'h1');
select t.chk('a mesma chamada em andamento não sai duas vezes', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.001, '{}', 'h1')$$) = 'chamada_identica_em_andamento');
update public.api_execucoes set created_at = now() - interval '20 minutes' where hash_chamada = 'h1';
select t.chk('uma que ficou presa não trava para sempre', t.falha($$select t.ch('a2000000-0000-0000-0000-000000000000', 0.001, '{}', 'h1')$$) is null);
-- limite antigo da empresa, agora sem corrida
insert into public.empresa_api_config (empresa_id, limite_diario_usd) values ('b0000000-0000-0000-0000-000000000000', 0.02);
select t.chk('o limite que a empresa já tinha vale na mesma conferência', t.falha($$select t.ch('b1000000-0000-0000-0000-000000000000', 0.03, '{}', null, 'x')$$) like 'orcamento_excedido:empresa_api_config:dia_usd%');
-- cadastro
select t.orc('{"escopo":"global","limite_dia_usd":2,"limite_mes_usd":20}');
select t.chk('novo valor é nova versão; a anterior fica no histórico', (select versao from public.ia_orcamentos where escopo = 'global' and vigente) = 2 and (select count(*) from public.ia_orcamentos where escopo = 'global') = 2 and (select count(*) from public.ia_orcamentos where escopo = 'global' and vigente) = 1);
select t.chk('versão gravada não muda nem some', t.falha('update public.ia_orcamentos set limite_dia_usd = 99') is not null and t.falha('delete from public.ia_orcamentos') is not null);
select t.chk('orçamento sem nenhum limite, escopo errado e campo desconhecido são recusados', t.falha($$select t.orc('{"escopo":"global"}')$$) is not null and t.falha($$select t.orc('{"escopo":"empresa","limite_dia_usd":1}')$$) is not null and t.falha($$select t.orc('{"escopo":"global","limite":1}')$$) like '%desconhecido%');
select t.chk('carteira de outra empresa é recusada', t.falha($$select t.orc('{"escopo":"carteira","empresa_id":"b0000000-0000-0000-0000-000000000000","carteira_id":"a1000000-0000-0000-0000-000000000000","limite_dia_usd":1}')$$) like '%não encontrada%');
select t.chk('painel avisa antes de acabar', (select count(*) from jsonb_array_elements(public.ia_orcamento_painel()) x where x ->> 'situacao' = 'esgotado') >= 2, public.ia_orcamento_painel()::text);
select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('quem não é master não grava nem vê custo', t.falha($$select t.orc('{"escopo":"global","limite_dia_usd":9}')$$) like 'só o master%' and t.falha('select public.ia_orcamento_painel()') like 'só o master%');
set role authenticated; select t.chk('nem lendo a tabela', (select count(*) from public.ia_orcamentos) = 0); reset role;
select t.sou('00000000-0000-0000-0000-00000000000a');
do $$ begin alter table public.api_execucoes enable trigger trg_zy_producao; exception when undefined_object then null; end $$;
