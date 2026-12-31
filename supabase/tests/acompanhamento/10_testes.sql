-- Acompanhamento de processos. O caso das terras raras usa atos públicos lidos em 31/12/2026 (TCE-MG, TJMG, DJEN e imprensa).
create function t.id(p text) returns uuid language sql stable as $$ select id from public.events where id_evento = p $$;
create function t.eu(p_editor text, p_master text) returns void language sql as $$ select set_config('t.uid', '00000000-0000-4000-8000-0000000000aa', false), set_config('t.editor', p_editor, false), set_config('t.master', p_master, false) $$;
create function t.cfg(p_ch text, p_v jsonb) returns void language sql as $$ select public.regras_editoriais_salvar('914bc570-d828-49f2-88c6-8ac116275c8e', 'previa', (select jsonb_set(config, string_to_array('acompanhamento,' || p_ch, ','), p_v) from public.regras_editoriais_carteira where carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e' and vigente)) $$;
create function t.dia(p text) returns void language sql as $$ select set_config('radar.agora', p || ' 12:00-03', false) $$;
create function t.proc(p_ev text, p_n text) returns uuid language sql stable as $$ select id from public.processos_acompanhados where event_id = t.id(p_ev) and chave = app_private.processo_chave(p_n) $$;
create function t.ato(p_ev text, p_n text, p jsonb) returns uuid language sql as $$ select (public.acompanhamento_ato(t.proc(p_ev, p_n), jsonb_build_object('tipo', 'decisao', 'url', 'https://doc.br/1') || p) ->> 'ato_id')::uuid $$;
create function t.vig(p_ev text, p uuid) returns text language sql stable as $$ select concat_ws('/', y ->> 'existencia', y ->> 'vigencia', y ->> 'ultima_vigencia_conhecida', y #>> '{efeito,situacao}') from jsonb_array_elements(app_private.acompanhamento_linha(t.id(p_ev))) y where y ->> 'id' = p::text $$;
create function t.conf(p_ev text, p_n text, p_data date, p jsonb default '{}') returns jsonb language sql as $$ select public.apuracao_editorial_registrar(t.id(p_ev), 'situacao', 'último andamento lido nos autos', 'https://autos.br/1', p_data, jsonb_build_object('processo', p_n, 'fonte', 'autos', 'vigencia', 'vigente') || p) $$;
create table t.atos (k text primary key, id uuid);

select t.eu('sim', 'sim');
select t.chk('nasce desligado só nas carteiras pertinentes; Descoberta e a outra empresa ficam fora', (select count(*) filter (where config ? 'acompanhamento') = 2 and bool_and(not coalesce((config #>> '{acompanhamento,ativo}')::boolean, false)) from public.regras_editoriais_carteira where vigente));
select t.chk('a regra de situação atual continua com os mesmos parâmetros e modo', (select bool_and(config #>> '{situacao,dias}' = '7' and modo = 'previa') from public.regras_editoriais_carteira where vigente));
select t.chk('a fila inteira fica idêntica', (select bool_and(public.fila_item(id) = j) from t.fila_antes));
select t.ev('tr', 60, null, '1.217.836 e 1.217.846');
update public.evidencias set trecho_literal = 'O Tribunal de Contas determinou a suspensão cautelar dos processos de licenciamento. Representação 1.217.836. Investimento de R$ 2.500.000 e de R$ 1.355.123,00.' where event_id = t.id('tr');
select t.chk('desligado: nada é sugerido, lido ou gravado', public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88') ->> 'eventos' = '0' and public.acompanhamento_a_ler('4a8f5089-7662-4b38-a07b-907b76428a88') = '[]'
  and t.falha($q$select public.acompanhamento_incluir(t.id('tr'), 'TCE-MG', '1.217.836')$q$) like '%desligado%');
select t.chk('desligado, a avaliação já pode ser ensaiada', (public.acompanhamento_abrir(t.id('tr')) #>> '{avaliacao,precisa}')::boolean);
select t.chk('acha os dois processos do TCE e não confunde valor em reais', (select array_agg(x ->> 'processo' order by x ->> 'processo') from jsonb_array_elements(public.acompanhamento_abrir(t.id('tr')) #> '{avaliacao,processos}') x) = array['1.217.836','1.217.846']);
select t.chk('órgão sai do número: TJMG, TRF6, STF (manual) e ANM (coletor que já existe)', (select string_agg(orgao || ':' || leitura, ' ' order by orgao) from app_private.processos_no_texto('2865143-21.2026.8.13.0000, 6000123-11.2026.4.06.3800, 0001234-55.2026.1.00.0000 e 832.301/2007'))
  = 'ANM:coletor_existente STF:manual TJMG:djen TRF6:djen');
select t.chk('configuração inválida é recusada', t.falha($q$select t.cfg('intervalo_dias,nota_a', '0')$q$) like '%intervalo_dias.nota_a%' and t.falha($q$select t.cfg('sinais', '[]')$q$) like '%sinais%' and t.falha($q$select t.cfg('outra', '1')$q$) like '%desconhecida%');

-- histórico não entra; o que chega depois entra
update public.events set created_at = now() - interval '40 days' where id_evento <> 'x'; update public.evidencias set created_at = now() - interval '40 days';
select t.cfg('ativo', 'true');
select t.chk('ligado: nada do histórico é avaliado', public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88') ->> 'eventos' = '0');
insert into public.evidencias (event_id, trecho_literal, created_at) values (t.id('tr'), 'Liminar suspende a decisão do Tribunal de Contas no processo 2865143-21.2026.8.13.0000.', now() + interval '1 second');
create table t.rod as select public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88') as j;
select t.chk('prova nova no caso: sugere os três processos, sem acompanhar sozinho', (select j ->> 'sugeridos' = '3' from t.rod) and (select bool_and(estado = 'sugerido') from public.processos_acompanhados));
select t.chk('rodar de novo não duplica', (public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88') ->> 'sugeridos') = '0');
select t.ev('sem-numero', 50, null, null); update public.evidencias set trecho_literal = 'A Justiça concedeu liminar e a obra parou.', created_at = now() + interval '1 second' where event_id = t.id('sem-numero'); update public.events set created_at = now() + interval '1 second' where id_evento = 'sem-numero';
select t.chk('ato que pode mudar sem número: vira pendência, não acompanhamento', public.acompanhamento_abrir(t.id('sem-numero')) -> 'pendencias' ->> 0 like 'localizar o número%' and not exists (select 1 from public.processos_acompanhados where event_id = t.id('sem-numero')));
select t.ev('banal', 70, null, null); select t.chk('fato sem ato que possa mudar não pede acompanhamento, mesmo com nota alta', not (public.acompanhamento_abrir(t.id('banal')) #>> '{avaliacao,precisa}')::boolean);

select public.acompanhamento_decidir(t.proc('tr', x), 'acompanhando') from unnest(array['1.217.836','1.217.846','2865143-21.2026.8.13.0000']) x;
select public.acompanhamento_incluir(t.id('tr'), 'TJMG', '2865122-45.2026.8.13.0000', 'https://consulta.tjmg.jus.br/');
select t.chk('processos de dois órgãos no mesmo dossiê; o DJEN lê só os judiciais', (select count(*) from public.processos_acompanhados where event_id = t.id('tr') and estado = 'acompanhando') = 4 and jsonb_array_length(public.acompanhamento_a_ler('4a8f5089-7662-4b38-a07b-907b76428a88')) = 2);

-- linha do tempo do caso, no dia de cada ato
select t.dia('2026-12-15');
insert into t.atos select 'tce_caldeira', t.ato('tr', '1.217.836', '{"data":"2026-12-10","texto":"TCE suspende cautelarmente o licenciamento do Caldeira","fonte":"documento_oficial","provisorio":true}');
insert into t.atos select 'tce_colossus', t.ato('tr', '1.217.846', '{"data":"2026-12-10","texto":"TCE suspende cautelarmente o licenciamento do Colossus","fonte":"documento_oficial","provisorio":true}');
select t.chk('sem conferência, a decisão existe mas não é dada como vigente', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/nao_confirmada/vigente/sem_prova');
select t.conf('tr', p, '2026-12-15', '{"provisoria":true}') from unnest(array['1.217.836','1.217.846','2865143-21.2026.8.13.0000','2865122-45.2026.8.13.0000']) p;
select t.chk('com os quatro processos conferidos, vale como vigente; efeito continua sem prova', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/vigente/vigente/sem_prova');
select t.dia('2026-12-21');
insert into t.atos select 'nega', t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data', '2026-12-18', 'texto', 'Imprensa: TJMG nega a liminar da Viridis', 'fonte', 'imprensa', 'relacao', 'confirma', 'atinge', (select id from t.atos where k = 'tce_colossus')));
insert into t.atos select 'sinal', t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data', '2026-12-21', 'texto', 'Imprensa: plantão do TJMG libera o licenciamento do Colossus', 'fonte', 'imprensa', 'relacao', 'suspende', 'atinge', (select id from t.atos where k = 'tce_colossus')));
select t.chk('a imprensa abre a dúvida, mas não muda a vigência', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/a_confirmar/sem_prova' and t.vig('tr', (select id from t.atos where k = 'sinal')) = 'sinalizada/a_confirmar/sem_prova');
select t.chk('o sinal vira pendência de documento primário', (select count(*) from jsonb_array_elements_text(public.acompanhamento_abrir(t.id('tr')) -> 'pendencias') x where x like 'confirmar no documento%libera%') = 1);
select t.chk('sinal não confirma outro sinal nem prova efeito', t.falha($q$select t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data','2026-12-21','texto','outra notícia do caso','fonte','imprensa','confirma_sinal',(select id from t.atos where k='sinal')))$q$) like '%só os autos%'
  and t.falha($q$select t.ato('tr', '2865122-45.2026.8.13.0000', '{"data":"2026-12-21","texto":"outra notícia do caso","fonte":"imprensa","efeito":"voltou","efeito_url":"https://x.br"}')$q$) like '%efeito concreto%');
insert into t.atos select 'lim_viridis', t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data', '2026-12-21', 'texto', 'Autos: concedida a medida liminar', 'fonte', 'autos', 'provisorio', true, 'relacao', 'suspende', 'atinge', (select id from t.atos where k = 'tce_colossus'), 'confirma_sinal', (select id from t.atos where k = 'sinal')));
insert into t.atos select 'lim_meteoric', t.ato('tr', '2865143-21.2026.8.13.0000', jsonb_build_object('data', '2026-12-18', 'texto', 'Autos: concedida a medida liminar', 'fonte', 'autos', 'provisorio', true, 'relacao', 'suspende', 'atinge', (select id from t.atos where k = 'tce_caldeira')));
select t.chk('confirmado nos autos, mas a conferência de 15/12 venceu: não confirmada, última conhecida suspensa', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/nao_confirmada/suspensa/sem_prova');
select t.dia('2026-12-31');
select t.conf('tr', p, '2026-12-23', '{"provisoria":true}') from unnest(array['1.217.836','1.217.846','2865143-21.2026.8.13.0000','2865122-45.2026.8.13.0000']) p;
select t.chk('conferido em 31/12: cautelar suspensa e liminar vigente', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/suspensa/suspensa/sem_prova' and t.vig('tr', (select id from t.atos where k = 'lim_viridis')) = 'comprovada/vigente/vigente/sem_prova');
select t.chk('duas mudanças em 30 dias: conferir em 1 dia', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-01 12:00-03' and public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,processos,0,motivo}' = 'situação instável');
select t.cfg('instabilidade,dias', '9');
select t.chk('a periodicidade muda pela carteira: sem a regra de instabilidade, vale a nota B (2 dias)', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-02 12:00-03');
select t.cfg('intervalo_dias,nota_b', '6'); select t.chk('decisão provisória segue a regra de situação atual (3 dias)', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-03 12:00-03');
insert into t.atos select 'cai', t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data', '2026-12-31', 'texto', 'Hipótese de teste: órgão colegiado revoga a liminar', 'fonte', 'autos', 'relacao', 'revoga', 'atinge', (select id from t.atos where k = 'lim_viridis')));
select t.chk('se a liminar cair, a cautelar volta a valer só naquele projeto', t.vig('tr', (select id from t.atos where k = 'lim_viridis')) = 'comprovada/revogada/revogada/sem_prova' and t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/vigente/vigente/sem_prova' and t.vig('tr', (select id from t.atos where k = 'tce_caldeira')) like 'comprovada/suspensa/%');
select t.chk('ato de que outro depende não sai sozinho', t.falha($q$select public.acompanhamento_ato_retirar((select id from t.atos where k = 'lim_viridis'), 'erro de leitura')$q$) like '%outro ato depende%');
select public.acompanhamento_ato_retirar((select id from t.atos where k = 'cai'), 'era hipótese de teste');
select t.chk('retirar guarda o registro e o motivo', (select retirado_motivo is not null from public.atos_acompanhados where timeline_id = (select id from t.atos where k = 'cai')) and t.vig('tr', (select id from t.atos where k = 'lim_viridis')) like 'comprovada/vigente/%');
select set_config('radar.agora', '2026-12-31 13:00-03', false);
select t.conf('tr', '1.217.836', '2026-12-31', '{"fonte":"imprensa"}');
select t.chk('um processo conferido só pela imprensa derruba a confirmação do dossiê inteiro', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/nao_confirmada/suspensa/sem_prova');
select t.chk('ato atingido precisa existir antes no mesmo dossiê', t.falha($q$select t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data','2026-12-01','texto','ato anterior ao atingido','fonte','autos','relacao','suspende','atinge',(select id from t.atos where k='tce_colossus')))$q$) like '%não pode ser posterior%');
insert into public.timeline_processual (id, event_id, tipo_marco, data_marco, trecho_literal, url_documento) values ('00000000-0000-4000-8000-0000000000f1', t.id('tr'), 'decisao', '2026-12-30', 'publicação lida no DJEN', 'https://djen.br/1');
select public.acompanhamento_ato(t.proc('tr', '2865143-21.2026.8.13.0000'), '{"timeline_id":"00000000-0000-4000-8000-0000000000f1","fonte":"documento_oficial"}');
select t.chk('marco já lido pelo Radar é classificado, sem criar outro', (select count(*) from public.timeline_processual where trecho_literal = 'publicação lida no DJEN') = 1 and t.vig('tr', '00000000-0000-4000-8000-0000000000f1') is not null);

-- acontecimento posterior: mesmo dossiê
select t.ev('depois', 40, null, '2865122-45.2026.8.13.0000'); update public.events set created_at = now() + interval '2 seconds' where id_evento = 'depois';
update t.rod set j = public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88');
select t.chk('fato novo do mesmo processo se liga ao dossiê, sem abrir outro', (select j ->> 'ligados_ao_dossie' = '1' from t.rod) and not exists (select 1 from public.processos_acompanhados where event_id = t.id('depois'))
  and (select event_relacionado_id = t.id('tr') from public.eventos_relacionados));

-- leitura automática
select public.acompanhamento_lido(t.proc('tr', '2865143-21.2026.8.13.0000')), public.acompanhamento_lido(t.proc('tr', '2865122-45.2026.8.13.0000'), 'acesso negado');
select t.chk('leitura que falhou volta para a fila e aparece no dossiê; a boa espera o próximo dia', jsonb_array_length(public.acompanhamento_a_ler('4a8f5089-7662-4b38-a07b-907b76428a88')) = 1 and public.acompanhamento_abrir(t.id('tr')) -> 'agenda' @> '{"processos":[{"falha":"acesso negado"}]}');
select t.chk('ler o DJEN não conta como conferência', not (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,confirmada}')::boolean);
select t.dia('2027-01-01'); select t.chk('no dia seguinte os dois são lidos', jsonb_array_length(public.acompanhamento_a_ler('4a8f5089-7662-4b38-a07b-907b76428a88')) = 2);
select t.chk('agenda da carteira lista o dossiê', (select jsonb_array_length(public.acompanhamento_agenda('914bc570-d828-49f2-88c6-8ac116275c8e')) = 1));
select t.chk('encerrar exige motivo', t.falha($q$select public.acompanhamento_decidir(t.proc('tr', '1.217.836'), 'encerrado')$q$) like '%por que%');
select t.eu('nao', 'nao'); select t.chk('quem não edita o caso não lê nem grava', t.falha($q$select public.acompanhamento_abrir(t.id('tr'))$q$) like '%sem permissão%' and t.falha($q$select public.acompanhamento_decidir(t.proc('tr', '1.217.836'), 'recusado', 'motivo qualquer')$q$) like '%sem permissão%');
select t.chk('tabelas e rotina fechadas; só o serviço roda a rotina', not has_table_privilege('authenticated', 'public.atos_acompanhados', 'select') and not has_function_privilege('authenticated', 'public.acompanhamento_sugerir(uuid,int)', 'execute') and has_function_privilege('service_role', 'public.acompanhamento_sugerir(uuid,int)', 'execute') and not has_function_privilege('anon', 'public.acompanhamento_abrir(uuid)', 'execute'));
select set_config('radar.agora', '', false);
select t.chk('nenhuma nota, status ou prioridade mudou', (select bool_and(public.fila_item(id) = j) from t.fila_antes) and not exists (select 1 from public.events where status_editorial <> 'em_apuracao'));
