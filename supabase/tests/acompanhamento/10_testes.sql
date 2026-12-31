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
select t.ev('banal', 70, null, null); select t.chk('sem processo nem ato que possa mudar, nota alta não pede acompanhamento', not (public.acompanhamento_abrir(t.id('banal')) #>> '{avaliacao,precisa}')::boolean);
-- 1. a nota não é critério exclusivo
create function t.motivos(p text) returns text language sql stable as $$ select (x ->> 'precisa') || ':' || coalesce((select string_agg(m ->> 'tipo', ',') from jsonb_array_elements(x -> 'motivos') m), '') from (select public.acompanhamento_abrir(t.id(p)) -> 'avaliacao' as x) z $$;
select t.ev('m-critico', 15, 'CRITICO', '832.301/2007'), t.ev('m-potencial', 10, 'POTENCIAL_ALTA_PENDENTE_EVIDENCIA', '832.302/2007'), t.ev('m-risco', 5, null, '832.303/2007'), t.ev('m-so-nota', 75, null, '832.304/2007'), t.ev('m-prioridade', 20, null, '832.305/2007'), t.ev('m-nota-altissima', 98, null, '832.307/2007'), t.ev('m-prior-baixa', 98, null, '832.308/2007'), t.ev('m-resposta-ruim', 98, null, '832.309/2007'), t.ev('m-sem-nota', null, null, '832.306/2007');
update public.evidencias set trecho_literal = 'Há sinais de contaminação do córrego.' where event_id in (t.id('m-risco'), t.id('m-sem-nota'));
create table t.ia as with n as (insert into public.api_execucoes (event_id, operacao, status, data_inicio, resposta_texto)
  select t.id(x.e), 'analise_editorial', x.s, now() - x.ha, x.r from (values
    ('m-prioridade', 'sucesso', interval '2 days', '{"avaliacao_editorial":{"texto":"Prioridade de apuração: baixa. Análise antiga."}}'),
    ('m-prioridade', 'sucesso', interval '1 day', '{"avaliacao_editorial":{"texto":"Prioridade de apuração: alta. Há prazo curto e pessoas afetadas."}}'),
    ('m-prior-baixa', 'sucesso', interval '1 day', '{"avaliacao_editorial":{"texto":"Prioridade de apuração: baixa. Fato já esclarecido, sem prioridade de apuração: alta."}}'),
    ('m-prior-baixa', 'erro', interval '1 hour', '{"avaliacao_editorial":{"texto":"Prioridade de apuração: alta. Chamada que falhou."}}'),
    ('m-resposta-ruim', 'sucesso', interval '1 day', 'Prioridade de apuração: alta. Resposta que não é a estrutura esperada')) x(e, s, ha, r) returning id) select id from n;
select t.chk('nota baixa ou ausente não impede: criticidade, relevância potencial, risco e prioridade pedem acompanhamento', (select string_agg(t.motivos(x), ' ' order by x) from unnest(array['m-critico','m-potencial','m-risco','m-sem-nota']) x) = 'true:criticidade true:relevancia_potencial true:risco true:risco'
  and t.motivos('m-prioridade') = 'true:prioridade_de_apuracao', (select string_agg(t.motivos(x), ' ' order by x) from unnest(array['m-critico','m-potencial','m-risco','m-sem-nota','m-prioridade']) x));
select t.chk('nota alta sozinha só reforça, não põe o processo na lista', t.motivos('m-so-nota') = 'false:nota', t.motivos('m-so-nota'));
-- 2. a prioridade editorial A vem da nota; ela não pode virar prioridade de apuração por tabela
select t.chk('nota 98, prioridade editorial A, com processo e nenhum outro sinal: não pede acompanhamento', public.fila_item(t.id('m-nota-altissima')) #>> '{prioridade_editorial,codigo}' = 'A' and t.motivos('m-nota-altissima') = 'false:nota',
  (public.fila_item(t.id('m-nota-altissima')) #>> '{prioridade_editorial,codigo}') || ' ' || t.motivos('m-nota-altissima'));
update public.events set created_at = now() + interval '1 second' where id_evento in ('m-nota-altissima', 'm-critico');
select public.acompanhamento_sugerir('4a8f5089-7662-4b38-a07b-907b76428a88');
select t.chk('a rotina passa pelos dois casos: nota 98 não gera nem sugestão, criticidade com nota 15 gera sugestão', not exists (select 1 from public.processos_acompanhados where event_id = t.id('m-nota-altissima'))
  and (select string_agg(estado, ',') = 'sugerido' from public.processos_acompanhados where event_id = t.id('m-critico')));
select t.chk('nota 98 com prioridade de apuração baixa, chamada com erro ou resposta ilegível: também não pede', t.motivos('m-prior-baixa') || ' ' || t.motivos('m-resposta-ruim') = 'false:nota false:nota', t.motivos('m-prior-baixa') || ' ' || t.motivos('m-resposta-ruim'));
select t.chk('a configuração recusa a prioridade editorial como critério', t.falha($q$select t.cfg('criterios,prioridades', '["A"]')$q$) like '%vem da nota%');
select t.cfg('criterios,riscos', '["dano ao córrego"]'); select t.chk('os critérios são da carteira', t.motivos('m-risco') = 'false:'); select t.cfg('criterios,riscos', '["contamina"]');
select t.chk('durante o piloto, inclusão automática é recusada', t.falha($q$select t.cfg('iniciar', '"automatico"')$q$) like '%uma pessoa aprova%');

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
select t.chk('movimentação de alta relevância na janela: conferir em 1 dia', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-01 12:00-03' and public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,processos,0,motivo}' = 'movimentação de relevância alta');
select t.cfg('movimentacao,alta', '9');
select t.chk('a periodicidade muda pela carteira: sem esse encurtamento, vale a nota B (2 dias)', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-02 12:00-03');
select t.cfg('intervalo_dias,nota_b', '6'); select t.chk('decisão provisória segue a regra de situação atual (3 dias)', (public.acompanhamento_abrir(t.id('tr')) #>> '{agenda,conferir_ate}')::timestamptz = '2027-01-03 12:00-03');
insert into t.atos select 'cai', t.ato('tr', '2865122-45.2026.8.13.0000', jsonb_build_object('data', '2026-12-31', 'texto', 'Hipótese de teste: órgão colegiado revoga a liminar', 'fonte', 'autos', 'relacao', 'revoga', 'atinge', (select id from t.atos where k = 'lim_viridis')));
select t.chk('se a liminar cair, a cautelar NÃO volta sozinha: fica a confirmar, com a última situação provada', t.vig('tr', (select id from t.atos where k = 'lim_viridis')) = 'comprovada/revogada/revogada/sem_prova' and t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/a_confirmar/suspensa/sem_prova' and t.vig('tr', (select id from t.atos where k = 'tce_caldeira')) like 'comprovada/suspensa/%',
  t.vig('tr', (select id from t.atos where k = 'tce_colossus')));
select t.chk('e vira pendência de prova', exists (select 1 from jsonb_array_elements_text(public.acompanhamento_abrir(t.id('tr')) -> 'pendencias') x where x like 'comprovar em documento se a decisão voltou%Colossus%'));
create function t.rest(p jsonb) returns uuid language sql as $$ select t.ato('tr', '1.217.846', jsonb_build_object('data', '2026-12-31', 'texto', 'Hipótese de teste: a cautelar volta a produzir efeitos', 'relacao', 'restabelece', 'atinge', (select id from t.atos where k = 'tce_colossus')) || p) $$;
select t.chk('restabelecer exige abrangência, efeitos e link do documento', t.falha($q$select t.rest('{"fonte":"autos"}')$q$) like '%abrangência, efeitos e link%' and t.falha($q$select t.rest('{"fonte":"autos","abrangencia":"projeto Colossus"}')$q$) like '%abrangência, efeitos e link%');
insert into t.atos select 'rest_imprensa', t.rest('{"fonte":"imprensa"}');
select t.chk('imprensa dizendo que voltou só sinaliza', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/a_confirmar/sem_prova');
insert into t.atos select 'rest', t.rest(jsonb_build_object('fonte', 'documento_oficial', 'abrangencia', 'projeto Colossus, até o julgamento', 'efeito', 'licenciamento volta a ficar suspenso', 'efeito_url', 'https://doc.br/2', 'confirma_sinal', (select id from t.atos where k = 'rest_imprensa')));
select t.chk('com documento, a cautelar volta a valer só naquele projeto', t.vig('tr', (select id from t.atos where k = 'tce_colossus')) = 'comprovada/vigente/vigente/sem_prova' and t.vig('tr', (select id from t.atos where k = 'tce_caldeira')) like 'comprovada/suspensa/%');
select public.acompanhamento_ato_retirar((select id from t.atos where k = x), 'era hipótese de teste') from unnest(array['rest','rest_imprensa']) x;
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

-- 3. frequência pela relevância, não pela quantidade
select t.dia('2027-01-01'); select t.ev('freq', 45, null, '5000001-11.2026.8.13.0000'); select public.acompanhamento_incluir(t.id('freq'), 'TJMG', '5000001-11.2026.8.13.0000');
select t.conf('freq', '5000001-11.2026.8.13.0000', '2026-11-01');
create function t.freq() returns text language sql stable as $$ select concat_ws('/', x #>> '{movimentacao,nivel}', x #>> '{movimentacao,total}', ((x ->> 'conferir_ate')::timestamptz - app_private.editorial_agora())) from (select public.acompanhamento_abrir(t.id('freq')) -> 'agenda' as x) z $$;
select t.cfg('movimentacao,alta', '1'); select t.ato('freq', '5000001-11.2026.8.13.0000', jsonb_build_object('tipo', 'publicacao', 'data', '2026-12-30', 'texto', 'expediente número ' || n, 'fonte', 'autos')) from generate_series(1, 12) n;
select t.chk('doze publicações de expediente não encurtam o prazo nem pedem reavaliação', t.freq() = 'baixa/12/5 days' and public.acompanhamento_abrir(t.id('freq')) -> 'reavaliacoes' = '[]', t.freq());
select t.ato('freq', '5000001-11.2026.8.13.0000', '{"data":"2026-12-30","texto":"decisão liminar concedida","fonte":"autos","provisorio":true}');
select t.chk('uma decisão provisória encurta para 1 dia', t.freq() = 'alta/13/1 day', t.freq());
select t.cfg('leitura_dias', '7'); select public.acompanhamento_lido(t.proc('freq', '5000001-11.2026.8.13.0000')); select t.dia('2027-01-02');
select t.chk('a leitura automática também acelera pela relevância', exists (select 1 from jsonb_array_elements(public.acompanhamento_a_ler('4a8f5089-7662-4b38-a07b-907b76428a88')) x where x ->> 'event_id' = t.id('freq')::text));
insert into public.timeline_processual (event_id, tipo_marco, data_marco, trecho_literal, created_at) values (t.id('freq'), 'decisao', '2027-01-02', 'Decisão lida no DJEN', '2027-01-02 13:00-03');
select t.chk('publicação lida e não classificada aparece como pendência', exists (select 1 from jsonb_array_elements_text(public.acompanhamento_abrir(t.id('freq')) -> 'pendencias') x where x like 'classificar a publicação nova de 02/01/2027%'));
select t.dia('2027-01-01');

-- 4. reavaliação
select t.chk('desdobramentos comprovados abrem uma só reavaliação por caso; sem régua ligada, sem recálculo de nota', (select count(*) = 1 and bool_and(tarefa_id is null and cardinality(atos) >= 4) from public.reavaliacoes_acompanhamento where event_id = t.id('tr') and concluida_em is null));
select t.chk('sinal de imprensa não pede reavaliação', not exists (select 1 from public.reavaliacoes_acompanhamento z join public.atos_acompanhados a on a.timeline_id = any(z.atos) where a.fonte = 'imprensa'));
select t.chk('concluir exige dizer o que foi decidido', t.falha($q$select public.acompanhamento_reavaliar((select id from public.reavaliacoes_acompanhamento where event_id = t.id('tr')), '')$q$) like '%diga o que%');
select public.acompanhamento_reavaliar((select id from public.reavaliacoes_acompanhamento where event_id = t.id('tr')), 'texto revisto; relevância mantida');
select t.ato('tr', '1.217.836', '{"tipo":"julgamento","data":"2027-01-01","texto":"Hipótese: julgamento do mérito","fonte":"autos"}');
select t.chk('concluída, guarda decisão e resultado; o ato seguinte abre outra', (select count(*) = 2 and count(*) filter (where resultado = 'nota_mantida' and nota_anterior = 60) = 1 and count(*) filter (where concluida_em is null) = 1 from public.reavaliacoes_acompanhamento where event_id = t.id('tr')));

-- 8. isolamento entre empresas
select t.cfg('ativo', 'true');
select public.regras_editoriais_salvar('00000000-0000-4000-8000-0000000000c2', 'previa', (select jsonb_set(config, '{acompanhamento,ativo}', 'true') from public.regras_editoriais_carteira where carteira_id = '00000000-0000-4000-8000-0000000000c2' and vigente));
select t.ev('poder-mesmo', 50, null, '2865122-45.2026.8.13.0000', '00000000-0000-4000-8000-0000000000c2'); update public.evidencias set trecho_literal = 'liminar suspende o contrato', created_at = now() + interval '3 seconds' where event_id = t.id('poder-mesmo');
create table t.poder as select public.acompanhamento_sugerir('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83') as j;
select t.chk('o mesmo processo em outra empresa vira sugestão própria, sem ligação com o dossiê da primeira', (select j ->> 'ligados_ao_dossie' = '0' and j ->> 'sugeridos' = '1' from t.poder) and (select empresa_id = 'c1206378-5d2e-4e9a-ac0a-3e1d7f49da83' from public.processos_acompanhados where event_id = t.id('poder-mesmo')), (select j::text from t.poder));
select t.chk('a rotina de uma empresa não lê processo de outra', public.acompanhamento_a_ler('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83') = '[]');
select public.acompanhamento_decidir(t.proc('poder-mesmo', '2865122-45.2026.8.13.0000'), 'acompanhando');
select t.chk('ato de um dossiê não atinge decisão de dossiê de outra empresa', t.falha($q$select t.ato('poder-mesmo', '2865122-45.2026.8.13.0000', jsonb_build_object('data','2027-01-01','texto','tentativa entre empresas','fonte','autos','relacao','suspende','atinge',(select id from t.atos where k='tce_colossus')))$q$) like '%deste dossiê%');
-- 6. automático só fora do piloto, por escolha do master
select public.regras_editoriais_salvar('00000000-0000-4000-8000-0000000000c2', 'previa', (select jsonb_set(jsonb_set(config, '{acompanhamento,piloto}', 'false'), '{acompanhamento,iniciar}', '"automatico"') from public.regras_editoriais_carteira where carteira_id = '00000000-0000-4000-8000-0000000000c2' and vigente));
select t.ev('poder-auto', 50, null, '5000002-22.2026.8.13.0000', '00000000-0000-4000-8000-0000000000c2'); update public.evidencias set trecho_literal = 'liminar suspende o contrato', created_at = now() + interval '3 seconds' where event_id = t.id('poder-auto');
update t.poder set j = public.acompanhamento_sugerir('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83');
select t.chk('encerrado o piloto numa carteira, só ela passa a incluir sozinha', (select estado = 'acompanhando' from public.processos_acompanhados where event_id = t.id('poder-auto')) and (select bool_and(config #>> '{acompanhamento,iniciar}' = 'sugerir') from public.regras_editoriais_carteira where vigente and carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e'));
select t.chk('encerrar exige motivo', t.falha($q$select public.acompanhamento_decidir(t.proc('tr', '1.217.836'), 'encerrado')$q$) like '%por que%');
select t.eu('nao', 'nao'); select t.chk('quem não edita o caso não lê nem grava', t.falha($q$select public.acompanhamento_abrir(t.id('tr'))$q$) like '%sem permissão%' and t.falha($q$select public.acompanhamento_decidir(t.proc('tr', '1.217.836'), 'recusado', 'motivo qualquer')$q$) like '%sem permissão%');
select t.chk('tabelas e rotina fechadas; só o serviço roda a rotina', not has_table_privilege('authenticated', 'public.atos_acompanhados', 'select') and not has_function_privilege('authenticated', 'public.acompanhamento_sugerir(uuid,int)', 'execute') and has_function_privilege('service_role', 'public.acompanhamento_sugerir(uuid,int)', 'execute') and not has_function_privilege('anon', 'public.acompanhamento_abrir(uuid)', 'execute'));
select set_config('radar.agora', '', false);
select t.chk('nenhuma nota, status ou prioridade mudou e nenhuma IA foi chamada', (select bool_and(public.fila_item(id) = j) from t.fila_antes) and not exists (select 1 from public.events where status_editorial <> 'em_apuracao') and not exists (select 1 from public.api_execucoes where id not in (select id from t.ia)));
