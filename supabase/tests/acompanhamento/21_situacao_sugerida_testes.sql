-- Sugestão do último andamento (20270132). Roda depois de 10_testes.sql, no mesmo banco. Dados de teste.
select t.eu('sim', 'sim'), t.dia('2027-01-05');
create function t.and(p text) returns jsonb language sql stable as $$ select public.apuracao_editorial_abrir(t.id(p)) -> 'andamentos' $$;
create function t.marco(p text, p_tipo text, p_dia date, p_txt text, p_url text default null, p_ev uuid default null) returns uuid language sql as $$
  insert into public.timeline_processual (event_id, tipo_marco, data_marco, trecho_literal, url_documento, evidencia_id, empresa_id) select id, p_tipo, p_dia, p_txt, p_url, p_ev, empresa_id from public.events where id = t.id(p) returning id $$;
select t.ev('s-anm', 60, null, '830.123/2020'), t.ev('s-vazio', 60, null, '830.124/2020'), t.ev('s-varios', 60, null, '830.125/2020 e 830.126/2020'), t.ev('s-doc', 60, null, '830.127/2020'), t.ev('s-sem', 60, null, null);
insert into public.sources (id, nome, url_base) values ('00000000-0000-4000-8000-0000000000f1', 'ANM', 'https://dados.anm.gov.br/');
update public.events set fonte_id = '00000000-0000-4000-8000-0000000000f1', situacao_processual = 'Em análise', prazo_relevante = ' ' where id in (t.id('s-anm'), t.id('s-varios'));
select t.chk('sem marco: lista vazia, sem inventar andamento', t.and('s-vazio') = '{"processos": [], "anotado": {}}');
select t.marco('s-anm', 'documento', '2026-11-10', 'Relatório de pesquisa entregue'), t.marco('s-anm', 'publicacao', '2026-12-20', 'Exigência publicada'), t.marco('s-anm', 'vencimento', '2027-02-18', 'Prazo da exigência'), t.marco('s-anm', 'publicacao', '2027-03-01', 'Data futura'), t.marco('s-anm', 'publicacao', null, 'Sem data');
select t.chk('traz o último marco datado que já aconteceu, com processo e prazo futuro', (select jsonb_array_length(j -> 'processos') = 1 and p ->> 'andamento' = 'Exigência publicada' and p ->> 'data' = '2026-12-20' and p ->> 'processo' = '830.123/2020' and p ->> 'prazo' = '2027-02-18' from (select t.and('s-anm') j) x, lateral (select j #> '{processos,0}' p) y), t.and('s-anm')::text);
select t.chk('sem link do ato, usa a página da fonte e diz que é só isso', (select p ->> 'url' = 'https://dados.anm.gov.br/' and p ->> 'url_origem' = 'fonte' from (select t.and('s-anm') #> '{processos,0}' p) x));
select t.chk('andamento nunca vem com vigência nem vira conferência', not (t.and('s-anm') #> '{processos,0}') ? 'vigencia' and t.and('s-anm') #>> '{processos,0,conferencia}' = 'sem_conferencia' and public.apuracao_editorial_abrir(t.id('s-anm')) #>> '{situacao,codigo}' = 'sem_conferencia' and not exists (select 1 from public.apuracao_editorial where event_id = t.id('s-anm')));
select t.chk('o que o caso já tinha anotado vai à parte; campo em branco não aparece', t.and('s-anm') -> 'anotado' = '{"situacao": "Em análise"}');
select t.conf('s-anm', '830123/2020', '2026-12-20');
select t.chk('conferido até esse andamento: reconhece o mesmo processo escrito de outro jeito', t.and('s-anm') #>> '{processos,0,conferencia}' = 'ja_conferido');
select t.marco('s-anm', 'decisao', '2027-01-04', 'Decisão nova', 'https://sei.anm.gov.br/ato');
select t.chk('andamento posterior à conferência é avisado, com o link do próprio ato; a situação conferida não muda', (select p ->> 'conferencia' = 'andamento_novo' and p ->> 'url_origem' = 'ato' and p ->> 'andamento' = 'Decisão nova' from (select t.and('s-anm') #> '{processos,0}' p) x) and public.apuracao_editorial_abrir(t.id('s-anm')) #>> '{situacao,codigo}' = 'em_dia');
select t.marco('s-varios', 'publicacao', '2026-12-01', 'Publicação sem dizer de qual processo');
select t.chk('caso com vários processos: não atribui o andamento a nenhum deles', (select p ->> 'processo' is null and (p ->> 'varios_processos')::boolean from (select t.and('s-varios') #> '{processos,0}' p) x));
with d as (insert into public.documentos (event_id, url) values (t.id('s-doc'), 'https://doc.gov.br/a.pdf') returning id), v as (update public.evidencias set documento_id = (select id from d) where event_id = t.id('s-doc') returning id) select t.marco('s-doc', 'documento', '2026-12-02', 'Parecer juntado', null, (select id from v));
create table t.fila_s as select id, public.fila_item(id) as j from public.events;
select t.chk('link do documento da evidência vale antes da página da fonte', t.and('s-doc') #>> '{processos,0,url}' = 'https://doc.gov.br/a.pdf');
select t.chk('caso acompanhado: um andamento por processo, só com ato não retirado', (select count(*) >= 1 and count(*) = count(distinct app_private.processo_chave(p ->> 'processo')) from jsonb_array_elements(t.and('tr') -> 'processos') p), t.and('tr')::text);
select t.chk('caso sem processo não quebra', t.and('s-sem') = '{"processos": [], "anotado": {}}');
select t.chk('a regra continua em prévia e a fila fica idêntica', (select bool_and(modo = 'previa') from public.regras_editoriais_carteira where vigente) and (select bool_and(public.fila_item(id) = j) from t.fila_s));
select t.eu('nao', 'nao'); select t.chk('quem não edita o caso não lê', t.falha($q$select public.apuracao_editorial_abrir(t.id('s-anm'))$q$) like '%sem permissão%');
select t.chk('a função interna fica fechada', not has_function_privilege('authenticated', 'app_private.editorial_andamentos(uuid)', 'execute'));
