-- Trechos já guardados chegam prontos à tela (20270131). Roda depois de 80_prova_licenciamento_testes.sql, no mesmo banco.
create function t.sug(p text) returns jsonb language sql as $$ select public.licenciamento_prova_abrir(t.eid(p)) -> 'sugestoes' $$;
create function t.evi(p_ev text, p_doc text, p_trecho text, p_pag text default 'p. 133') returns uuid language sql as $$
  insert into public.evidencias (event_id, documento_id, trecho_literal, pagina_secao, metodo_extracao, campo_sustentado, empresa_id)
  select d.event_id, d.id, p_trecho, p_pag, 'pdf_texto', 'documento_oficial', d.empresa_id from public.documentos d where d.event_id = t.eid(p_ev) and d.tipo = p_doc returning id $$;
create function t.ler(p_doc text, p text) returns text language sql as $$ select concat_ws('/', x ->> 'ocorrencia', x ->> 'sem_sugestao', x ->> 'tipo') from app_private.licenciamento_ler_trecho(p_doc, p) x $$;
select t.caso('sugestao','M1_licenciamento','classe 3','A-02',:'lic'), t.caso('sugestao-b','M1_licenciamento','classe 3','A-02',:'lic');
select t.docl('sugestao','parecer_tecnico'), t.docl('sugestao','relatorio_de_impacto_ambiental'), t.docl('sugestao','reportagem','https://www.otempo.com.br/'), t.docl('sugestao-b','parecer_tecnico');
create table t.ev81 as select t.evi('sugestao','parecer_tecnico',E'Constatou-se a supressão de  0,9901ha\n sem autorização prévia em 27/09/2019') a, t.evi('sugestao','relatorio_de_impacto_ambiental','Será necessária a supressão de 29,4002 hectares de vegetação','p. 42') b;
select t.evi('sugestao','parecer_tecnico','trecho curto'), t.evi('sugestao','parecer_tecnico','Trecho longo o bastante, mas sem a página',' '), t.evi('sugestao','reportagem','A empresa foi multada em R$ 319 milhões pelo dano'), t.evi('sugestao','parecer_tecnico','Constatou-se a supressão de 0,9901ha sem autorização prévia em 27/09/2019','p. 134'), t.evi('sugestao-b','parecer_tecnico','Trecho de outro caso, que não pode aparecer aqui');
create table t.antes81 as select (select count(*) from public.evidencias) v, (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select count(*) from public.event_scores) sc, (select count(*) from public.api_execucoes) ia, (select count(*) from public.admin_auditoria) au;
select t.chk('só trecho de documento que serve, com página e 20 caracteres, sem repetir', jsonb_array_length(t.sug('sugestao')) = 2, t.sug('sugestao')::text);
select t.chk('parecer: comprovado, com documento, página, medida e data do próprio texto', (select x ->> 'pagina' = 'p. 133' and x #>> '{leitura,ocorrencia}' = 'constatado' and x #>> '{leitura,tipo}' = 'ambiental' and x #> '{leitura,medidas}' = '["0,9901ha"]' and x #> '{leitura,datas}' = '["27/09/2019"]' and x ->> 'trecho' not like E'%\n%'
  from jsonb_array_elements(t.sug('sugestao')) x where x ->> 'evidencia_id' = (select a::text from t.ev81)), t.sug('sugestao')::text);
select t.chk('RIMA: previsão, nunca comprovado', (select x #>> '{leitura,ocorrencia}' = 'previsao' and x #> '{leitura,medidas}' = '["29,4002 hectares"]' from jsonb_array_elements(t.sug('sugestao')) x where x ->> 'evidencia_id' = (select b::text from t.ev81)), t.sug('sugestao')::text);
select t.chk('abrir a tela não grava nada', (select v = (select count(*) from public.evidencias) and ev = (select md5(string_agg(e::text, '|' order by id)) from public.events e) and sc = (select count(*) from public.event_scores) and ia = (select count(*) from public.api_execucoes) and au = (select count(*) from public.admin_auditoria) from t.antes81));
-- leitura do trecho: cada classe, conflito, negação e silêncio
select t.chk('leitura: ' || w.txt, t.ler(w.doc, w.txt) = w.quer, t.ler(w.doc, w.txt)) from (values
  ('parecer_tecnico','Há risco de contaminação do lençol freático na área','risco/ambiental'), ('parecer_tecnico','O rebaixamento poderá gerar risco às nascentes','risco/ambiental'),
  ('certificado_de_licenca','Fica autorizada a supressão de 8,547 hectares','autorizado/ambiental'), ('parecer_tecnico','Haverá supressão de vegetação nativa na área','previsao/ambiental'),
  ('parecer_tecnico','Não foi constatada contaminação do córrego','negacao/ambiental'), ('parecer_tecnico','Foi constatada a supressão e há risco de novo dano','sinais_em_conflito/ambiental'),
  ('estudo_de_impacto_ambiental','Constatou-se em campo a supressão anterior de vegetação','estudo_da_empresa/ambiental'), ('parecer_tecnico','O empreendimento está localizado no município de Itabirito','sem_sinal'),
  ('relatorio_de_impacto_ambiental','Há risco de assoreamento do córrego','estudo_da_empresa/ambiental'), ('parecer_tecnico','Será feita consulta às comunidades sobre a vegetação','sem_sinal'),
  ('noticia_oficial','O acordo prevê pagamento por danos causados pelo deslizamento','sem_sinal'),
  ('parecer_tecnico','Verificou-se que a área diretamente afetada está na APA Sul','sem_sinal')) w(doc, txt, quer);
-- marcar a sugestão reaproveita a evidência (o comando que grava vem antes do que confere, para a conferência enxergar o que foi gravado)
create table t.m81 (k text, j jsonb); create function t.nev() returns bigint language sql as $$ select (select count(*) from public.evidencias) - v from t.antes81 $$;
insert into t.m81 select 'coletor', t.marcar('sugestao','parecer_tecnico','Constatou-se a supressão de 0,9901ha sem autorização prévia em 27/09/2019', p_pag => 'p. 133');
select t.chk('marcar o trecho guardado usa a evidência do coletor, sem cópia, e pontua', (select t.pts(j) > 0 from t.m81 where k = 'coletor') and t.nev() = 0 and exists (select 1 from public.licenciamento_marcacoes where evidencia_id = (select a from t.ev81) and retirada_em is null), (select string_agg(j::text, ' ') from t.m81));
select t.chk('trecho marcado sai das sugestões', jsonb_array_length(t.sug('sugestao')) = 1);
insert into t.m81 select 'troca', t.marcar('sugestao','parecer_tecnico','Constatou-se a supressão de 0,9901ha sem autorização prévia em 27/09/2019', p_grau => 'moderado', p_pag => 'p. 133');
select t.chk('responder de novo o mesmo trecho troca a resposta, sem somar', t.nev() = 0 and (select count(*) = 1 and bool_and(grau = 'moderado') from public.licenciamento_marcacoes where event_id = t.eid('sugestao') and retirada_em is null));
insert into t.m81 select 'previsao', t.marcar('sugestao-b','parecer_tecnico','Trecho de outro caso, que não pode aparecer aqui','previsao', p_pag => 'p. 133');
select t.chk('previsão fica registrada e não pontua', (select t.pts(j) = 0 and j ? 'id' from t.m81 where k = 'previsao') and t.notas('sugestao-b') = 0);
select public.licenciamento_prova_retirar((select id from public.licenciamento_marcacoes where event_id = t.eid('sugestao') and retirada_em is null));
select t.chk('retirar a marcação mantém válida a evidência do coletor e avisa que já foi retirada', (select not coalesce(superseded, false) from public.evidencias where id = (select a from t.ev81))
  and (select (x ->> 'retirada_antes')::boolean from jsonb_array_elements(t.sug('sugestao')) x where x ->> 'evidencia_id' = (select a::text from t.ev81)));
insert into t.m81 select 'novo', t.marcar('sugestao','parecer_tecnico','Outro trecho que ninguém tinha guardado antes', 'risco');
select t.chk('trecho novo, digitado, ainda cria a própria evidência', t.nev() = 1);
insert into t.m81 select 'pagina', t.marcar('sugestao','relatorio_de_impacto_ambiental','Será necessária a supressão de 29,4002 hectares de vegetação','previsao', p_pag => 'p. 43');
select t.chk('página diferente da guardada também cria evidência própria, sem mexer na original', t.nev() = 2 and (select pagina_secao = 'p. 42' from public.evidencias where id = (select b from t.ev81)));
select t.chk('funções internas fechadas', not has_function_privilege('authenticated', 'app_private.licenciamento_sugestoes(uuid)', 'execute') and not has_function_privilege('authenticated', 'app_private.licenciamento_ler_trecho(text,text)', 'execute'));
