-- Andamento por processo num caso com vários (20270133). Roda depois de 21_situacao_sugerida_testes.sql, no mesmo banco. Dados de teste.
select t.eu('sim', 'sim'), t.dia('2027-01-05');
create function t.plan(p text, p_campo text, p_txt text, p_seg int, p_resumo text default null) returns uuid language sql as $$
  insert into public.evidencias (event_id, trecho_literal, campo_sustentado, metodo_extracao, resumo_extraido, created_at) values (t.id(p), p_txt, p_campo, case when p_campo = 'novidade' then 'nativo' else 'planilha_scm' end, p_resumo, '2026-12-01 10:00-03'::timestamptz + make_interval(secs => p_seg)) returning id $$;
create function t.pp(p text) returns text language sql stable as $$ select string_agg(coalesce(x ->> 'processo', '?') || '=' || (x ->> 'andamento'), ' ; ' order by x ->> 'processo' nulls last) from jsonb_array_elements(t.and(p) -> 'processos') x $$;
select t.ev('v-anm', 60, null, '830.201/2024; 830.202/2024; 830.203/2024; 830.204/2024'), t.ev('v-novo', 60, null, '830.301/2024; 830.302/2024'), t.ev('v-fora', 60, null, '830.401/2024; 830.402/2024');
-- a planilha grava, por ato, primeiro o processo e depois o texto do ato
select t.plan('v-anm','processo','830.201/2024',1), t.plan('v-anm','processo','830.202/2024',11), t.plan('v-anm','processo','830.203/2024',21), t.plan('v-anm','processo','830.204/2024',31);
select t.marco('v-anm','publicacao','2026-11-01','Exigência publicada',null,t.plan('v-anm','evento_tipo','Exigência publicada',2));
select t.marco('v-anm','decisao','2026-11-02','Alvará nulo',null,t.plan('v-anm','evento_tipo','Alvará nulo',12));
select t.marco('v-anm','publicacao','2026-11-09','Nega anuência 830.204/2024-FULANO',null,t.plan('v-anm','evento_tipo','Nega anuência 830.204/2024-FULANO',32));
select t.marco('v-anm','documento','2026-11-03','Cessão de 830.201/2024 para 830.202/2024',null,t.plan('v-anm','evento_tipo','Cessão de 830.201/2024 para 830.202/2024',23));
create table t.fila_v as select id, public.fila_item(id) as j from public.events; create table t.tl_v as select md5(string_agg(x::text, '|' order by id)) h from public.timeline_processual x;
select t.chk('um andamento por processo: texto e planilha concordam; com dois números no texto, vale a planilha', t.pp('v-anm') = '830.201/2024=Exigência publicada ; 830.202/2024=Alvará nulo ; 830.203/2024=Cessão de 830.201/2024 para 830.202/2024 ; 830.204/2024=Nega anuência 830.204/2024-FULANO', t.pp('v-anm'));
select t.chk('o caso continua um só, com a linha do tempo inteira', (select count(*) = 1 from public.events where id_evento = 'v-anm') and (select count(*) = 4 from public.timeline_processual where event_id = t.id('v-anm')) and (select h = (select md5(string_agg(x::text, '|' order by id)) from public.timeline_processual x) from t.tl_v));
select t.conf('v-anm', '830.202/2024', '2026-11-02');
select t.chk('conferir um processo não conta como conferência dos outros', (select count(*) filter (where x ->> 'conferencia' = 'ja_conferido') = 1 and count(*) filter (where x ->> 'conferencia' = 'sem_conferencia') = 3 from jsonb_array_elements(t.and('v-anm') -> 'processos') x));
select t.plan('v-novo','processo','830.301/2024',1);
select t.marco('v-novo','decisao','2026-12-05','Ato novo',null,t.plan('v-novo','novidade','Ato novo',50,'Processo 830.302/2024'));
select t.chk('ato novo usa o processo anotado pelo coletor', t.pp('v-novo') = '830.302/2024=Ato novo', t.pp('v-novo'));
select t.marco('v-novo','decisao','2026-12-06','Ato antigo sem anotação',null,t.plan('v-novo','novidade','Ato antigo sem anotação',60));
select t.chk('ato sem prova do processo não herda o da planilha: fica sem atribuição', t.pp('v-novo') = '830.302/2024=Ato novo ; ?=Ato antigo sem anotação', t.pp('v-novo'));
select t.plan('v-fora','processo','830.999/2024',1); select t.marco('v-fora','decisao','2026-12-05','Ato de número fora da lista',null,t.plan('v-fora','evento_tipo','Ato de número fora da lista',2));
select t.chk('processo do ato que não está na lista do caso é mostrado e avisado', (select x ->> 'processo' = '830.999/2024' and (x ->> 'fora_da_lista')::boolean and x ->> 'atribuicao' = 'nao_confirmada' from (select t.and('v-fora') #> '{processos,0}' x) z) and not (t.and('v-anm') #>> '{processos,0,fora_da_lista}')::boolean);
select t.chk('atribuição com prova sai confirmada; sem prova, não confirmada', (select bool_and(x ->> 'atribuicao' = 'confirmada') from jsonb_array_elements(t.and('v-anm') -> 'processos') x)
  and (select array_agg(x ->> 'atribuicao' order by x ->> 'processo' nulls last) = array['confirmada','nao_confirmada'] from jsonb_array_elements(t.and('v-novo') -> 'processos') x));
select t.ev('v-conf', 60, null, '830.501/2024; 830.502/2024'), t.ev('v-um', 60, null, '830.601/2024'); select t.plan('v-conf','processo','830.501/2024',1);
select t.marco('v-conf','decisao','2026-12-05','Alvará de 830.502/2024 anulado',null,t.plan('v-conf','evento_tipo','Alvará de 830.502/2024 anulado',2)), t.marco('v-um','decisao','2026-12-05','Ato sem número');
select t.chk('texto e planilha discordam: nenhum dos dois é escolhido', (select jsonb_array_length(j -> 'processos') = 1 and x ->> 'processo' is null and (x ->> 'conflito')::boolean and x ->> 'atribuicao' = 'nao_confirmada' from (select t.and('v-conf') j) q, lateral (select j #> '{processos,0}' x) y), t.and('v-conf')::text);
select t.chk('caso com um só processo segue confirmado', t.and('v-um') #>> '{processos,0,processo}' = '830.601/2024' and t.and('v-um') #>> '{processos,0,atribuicao}' = 'confirmada');
select t.chk('processo acompanhado não ganha aviso de fora da lista', (select bool_and(not (x ->> 'fora_da_lista')::boolean) from jsonb_array_elements(t.and('tr') -> 'processos') x));
select t.chk('fila e modo da regra não mudam', (select bool_and(public.fila_item(id) = j) from t.fila_v where id <> t.id('v-novo') and id <> t.id('v-fora')) and (select bool_and(modo = 'previa') from public.regras_editoriais_carteira where vigente));
select t.chk('a função interna fica fechada', not has_function_privilege('authenticated', 'app_private.processo_do_marco(uuid)', 'execute'));
