-- Prioridade de apuração (20270136). Roda depois de 82_cinco_situacoes_testes.sql, no mesmo banco.
\set c4 '''3e5f6f8a-6a73-4404-8188-aaf21331b5aa'''
create function t.pri(p text) returns jsonb language sql as $$ select public.licenciamento_prova_abrir(t.eid(p)) -> 'prioridade_apuracao' $$;
create function t.ajusta(p_ch text, p_v jsonb) returns void language sql as $$ select public.regras_editoriais_salvar('3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'previa', (select jsonb_set(config, string_to_array('prioridade_apuracao,' || p_ch, ','), p_v) from public.regras_editoriais_carteira where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and vigente)) $$;
create function t.recusa(p_ch text, p_v jsonb) returns text language plpgsql as $$ begin perform t.ajusta(p_ch, p_v); return null; exception when check_violation then return sqlerrm; end $$;
select t.chk('nasce desligada, em versão nova, sem mudar o resto nem o modo', (select count(*) = 1 and bool_and(config #>> '{prioridade_apuracao,modo}' = 'desligada' and modo = 'previa' and versao = 2 and config #>> '{situacao,dias}' = '7') from public.regras_editoriais_carteira where carteira_id = :c4 and vigente));
select t.caso('pri','M1_licenciamento','classe 3','A-02',:'lic'), t.caso('pri2','M1_licenciamento','classe 3','A-02',:'lic'), t.caso('pri3','M1_licenciamento','classe 3','A-02',:'lic'), t.caso('pri4','M1_licenciamento','classe 3','A-02',:'lic');
select t.docl('pri','parecer_tecnico'), t.docl('pri2','parecer_tecnico'), t.docl('pri3','parecer_tecnico'), t.docl('pri4','parecer_tecnico');
select t.marcar('pri','parecer_tecnico','Há risco de contaminação da captação que abastece a comunidade','risco');
select t.chk('desligada: a tela não recebe sinal', t.pri('pri') = 'null'::jsonb or t.pri('pri') is null);
create table t.foto83 as select (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select md5(string_agg(s::text, '|' order by id)) from public.event_scores s) sc, (select count(*) from public.api_execucoes) ia;
select t.ajusta('modo', '"previa"');
select t.chk('risco marcado com pessoas e água: alta, confirmada, com motivo e trecho', (select j ->> 'nivel' = 'alta' and (j ->> 'confirmada')::boolean and j ->> 'modo' = 'previa' and j #> '{itens,0,motivos}' @> '[{"nome":"pessoas_expostas"},{"nome":"agua"}]' and j #>> '{itens,0,origem}' = 'marcado' from t.pri('pri') j), t.pri('pri')::text);
select t.chk('o sinal não dá nota: a conta segue zero, a apurar', (select j #>> '{nota,pontos}' = '0' and j #>> '{nota,situacao}' = 'a_apurar' from public.licenciamento_prova_abrir(t.eid('pri')) j));
select t.chk('sem trecho classificado: evidência insuficiente, nunca baixa', (select j ->> 'situacao' = 'evidencia_insuficiente' and j ->> 'nivel' is null from t.pri('pri2') j), t.pri('pri2')::text);
select t.marcar('pri2','parecer_tecnico','Moradores alegam contaminação da nascente','alegacao'), t.marcar('pri2','parecer_tecnico','Foi constatada a contaminação da nascente da comunidade','constatado');
select t.chk('alegação e impacto ocorrido não viram sinal', t.pri('pri2') ->> 'situacao' = 'evidencia_insuficiente', t.pri('pri2')::text);
select t.marcar('pri2','parecer_tecnico','Fica autorizada a operação nas condições já vigentes','autorizado');
select t.chk('autorização de rotina: classificada, sem motivo, sem nível', (select j ->> 'situacao' = 'sem_motivo' and j ->> 'nivel' is null from t.pri('pri2') j), t.pri('pri2')::text);
select t.marcar('pri2','parecer_tecnico','Há risco de ruído, sem nascentes e sem afetar moradores no entorno','risco');
select t.chk('termo negado não vira motivo', t.pri('pri2') ->> 'situacao' = 'sem_motivo', t.pri('pri2')::text);
select t.marcar('pri2','parecer_tecnico','Há risco de rompimento da barragem vizinha','risco','nao'), t.marcar('pri2','parecer_tecnico','Há risco antigo de rompimento da barragem','risco','sim',false);
select t.chk('outro empreendimento ou sem novidade não entra', t.pri('pri2') ->> 'situacao' = 'sem_motivo', t.pri('pri2')::text);
-- supressão
select t.marcar('pri3','parecer_tecnico','Está prevista a supressão de 1.234,5 hectares na área do projeto','previsao');
select t.chk('hectare sozinho é informado e não sinaliza: não há área mínima', (select j ->> 'nivel' is null and j #>> '{itens,0,supressao,hectares}' = '1234.5' and j #>> '{itens,0,supressao,contam}' = '0' from t.pri('pri3') j), t.pri('pri3')::text);
select t.marcar('pri3','parecer_tecnico','Está prevista a supressão de 0,9 ha em Mata Atlântica, com efeito cumulativo na bacia','previsao');
select t.chk('área pequena com dois fatores sinaliza', (select j ->> 'nivel' = 'media' and j -> 'itens' @> '[{"motivos":[{"nome":"supressao"}]}]' from t.pri('pri3') j), t.pri('pri3')::text);
select t.ajusta('supressao,fatores_para_sinalizar', '3');
select t.chk('o mínimo de fatores é da carteira', t.pri('pri3') ->> 'nivel' is null, t.pri('pri3')::text);
select t.ajusta('supressao,referencia_ha', '0.5');
select t.chk('com referência da carteira, a extensão passa a contar', t.pri('pri3') ->> 'nivel' = 'media', t.pri('pri3')::text);
select t.ajusta('tipos,previsao', '[{"nome":"x","rotulo":"x","nivel":"baixa","termos":["área do projeto"]}]');
select t.chk('os motivos também são da carteira', t.pri('pri3') -> 'itens' @> '[{"motivos":[{"nome":"x","nivel":"baixa"}]}]', t.pri('pri3')::text);
select t.chk('números: 0,9901ha, 8.5 ha e 12 %', app_private.licenciamento_maior_medida('supressão de 0,9901ha', 'hectares?\M|ha\M') = 0.9901 and app_private.licenciamento_maior_medida('8.5 ha e 2 ha', 'hectares?\M|ha\M') = 8.5 and app_private.licenciamento_maior_medida('perda de 12 % da área', '%') = 12);
-- sugestão ainda sem resposta
select t.evi('pri4','parecer_tecnico','Há risco de contaminação do lençol freático pela pilha'), t.evi('pri4','parecer_tecnico','A equipe analisou os documentos apresentados no processo');
select t.chk('trecho sugerido entra como a confirmar, e o que não tem sinal fica sem classificação', (select j ->> 'nivel' = 'alta' and j ->> 'confirmada' = 'false' and j #>> '{itens,0,origem}' = 'sugerido' and j #>> '{itens,0,a_confirmar}' = 'true' and j ->> 'sem_classificacao' = '1' and j ->> 'classificados' = '1' from t.pri('pri4') j), t.pri('pri4')::text);
-- configuração
select t.chk('nível A a D é recusado', t.recusa('supressao,nivel', '"A"') like '%alta, media ou baixa' and t.recusa('tipos,risco', '[{"nome":"x","rotulo":"x","nivel":"A","termos":["abc"]}]') like '%A a D%');
select t.chk('impacto ocorrido e alegação são recusados na configuração', t.recusa('tipos,constatado', '[]') like '%aceita só%' and t.recusa('tipos,alegacao', '[]') like '%aceita só%');
select t.chk('modo, termo curto e referência inválida são recusados', t.recusa('modo', '"auto"') is not null and t.recusa('supressao,social', '["a"]') is not null and t.recusa('supressao,referencia_ha', '-1') is not null);
select t.chk('nenhum evento, nota ou chamada de IA mudou', (select ev = (select md5(string_agg(e::text, '|' order by id)) from public.events e) and ia = (select count(*) from public.api_execucoes) from t.foto83)
  and not exists (select 1 from public.event_scores where event_id in (t.eid('pri'), t.eid('pri3'))));
