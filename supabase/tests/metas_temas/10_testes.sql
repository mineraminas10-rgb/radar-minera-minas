-- Hoje simulado = agora; as datas são relativas para o teste valer em qualquer dia.
create function t.sou(p text) returns void language sql as $$ select set_config('t.uid', p, false), set_config('t.role', 'authenticated', false); $$;
create function t.ind() returns jsonb language sql as $$ select public.carteira_indicadores('a1000000-0000-0000-0000-000000000000') $$;
create function t.alerta(p_tipo text, p_tema text default null) returns boolean language sql as $$
  select exists (select 1 from jsonb_array_elements(t.ind() -> 'alertas') a where a ->> 'tipo' = p_tipo and (p_tema is null or a ->> 'tema' = p_tema)) $$;
create function t.ev(p_id text, p_titulo text, p_status text, p_texto text, p_dias int, p_modulo text default 'M7_copam_cmi', p_regra uuid default null) returns uuid language sql as $$
  insert into public.events (id_evento, titulo_fato, status_editorial, pre_release, created_at, empresa_id, carteira_id, modulo, fonte_id, regra_evento_id, data_evento)
  values (p_id, p_titulo, p_status::public.status_editorial, p_texto, now() - make_interval(days => p_dias), 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000',
          p_modulo::public.modulo_semad, 'af000000-0000-0000-0000-000000000000', p_regra, current_date) returning id $$;
select t.sou('00000000-0000-0000-0000-00000000000a');

-- metas ----------------------------------------------------------------------------------------------------
select t.chk('sem metas gravadas valem 10 e 10', (t.ind() #>> '{metas,estoque_minimo}')::int = 10 and (t.ind() #>> '{metas,producao_diaria}')::int = 10 and not (t.ind() #>> '{metas,configurada}')::boolean);
select t.chk('sem temas avisa', t.alerta('sem_temas'));
select public.carteira_metas_salvar('a1000000-0000-0000-0000-000000000000', '{"estoque_minimo": 2, "producao_diaria": 1}');
select public.carteira_metas_salvar('a1000000-0000-0000-0000-000000000000', '{"producao_diaria": 3}');
select t.chk('metas são versionadas e a anterior fica', (select count(*) = 2 and count(*) filter (where vigente) = 1 and max(versao) filter (where vigente) = 2 from public.carteira_metas));
select t.chk('o que não foi informado vem da versão anterior', (select estoque_minimo = 2 and producao_diaria = 3 from public.carteira_metas where vigente));
select t.chk('meta desconhecida é recusada', t.falha($$select public.carteira_metas_salvar('a1000000-0000-0000-0000-000000000000', '{"teto": 5}')$$) like '%desconhecidas%');
select t.chk('meta negativa é recusada', t.falha($$select public.carteira_metas_salvar('a1000000-0000-0000-0000-000000000000', '{"producao_diaria": -1}')$$) is not null);
select t.chk('metas de uma carteira não valem para outra', (public.carteira_indicadores('a2000000-0000-0000-0000-000000000000') #>> '{metas,producao_diaria}')::int = 10);
select t.chk('mudança de metas fica na auditoria', (select count(*) from public.admin_auditoria where entidade = 'carteira_metas') = 3);

-- temas ----------------------------------------------------------------------------------------------------
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, prioridade, situacao, criterios, meta_eventos_janela, intervalo_maximo_horas) values
  ('a1000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000', 'barragens', 'Barragens', 1, 'ativo', '{"termos": ["barragem","rejeito"]}', 2, 24),
  ('a1000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000', 'pautas', 'Pautas', 2, 'ativo', '{"modulos": ["M7_copam_cmi"]}', null, 24),
  ('a1000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000', 'cavernas', 'Cavernas', 3, 'ativo', '{"termos": ["caverna"]}', null, 24);
select t.chk('tema de outra empresa é recusado', t.falha($$insert into public.carteira_temas (carteira_id, empresa_id, chave, nome) values ('b1000000-0000-0000-0000-000000000000','a0000000-0000-0000-0000-000000000000','xxx','x')$$) like '%outra empresa%');
select t.chk('subtema precisa ser da mesma carteira', t.falha($$insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, tema_pai_id) values ('a2000000-0000-0000-0000-000000000000','a0000000-0000-0000-0000-000000000000','sub','x',(select id from public.carteira_temas where chave = 'barragens'))$$) is not null);
select t.chk('critério desconhecido é recusado', t.falha($$insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, criterios) values ('a2000000-0000-0000-0000-000000000000','a0000000-0000-0000-0000-000000000000','yyy','x','{"cota": 1}')$$) is not null);
update public.carteira_temas set nome = 'Barragens e rejeitos', chave = 'outra' where chave = 'barragens';
select t.chk('editar tema aumenta a versão e não troca a chave', (select versao = 2 and nome = 'Barragens e rejeitos' from public.carteira_temas where chave = 'barragens'));

-- estoque e produção ---------------------------------------------------------------------------------------
select t.ev('e-novo', 'Barragem em alerta', 'pronto_para_publicar', 'texto', 1), t.ev('e-dup', 'BARRAGEM em alerta', 'pronto_para_publicar', 'texto', 1), t.ev('e-velho', 'Pauta antiga', 'em_apuracao', 'texto', 60),
       t.ev('e-pub', 'Publicada', 'publicado', 'texto', 2), t.ev('e-sem', 'Sem texto', 'pronto_para_publicar', ' ', 2), t.ev('e-desc', 'Descartada', 'descartado', 'texto', 2), t.ev('e-acervo', 'Rejeito na cava', 'em_apuracao', null, 40);
select t.chk('estoque ignora publicado, descartado, sem texto e repetido', (t.ind() ->> 'estoque')::int = 1, t.ind() ->> 'estoque');
select t.chk('estoque abaixo da meta avisa', t.alerta('estoque_abaixo_da_meta'));
insert into public.fila_pre_release_aplicacoes (event_id, execucao_id, usuario_id, pre_release_anterior, pre_release_novo, substituiu, aplicado_em)
select id, gen_random_uuid(), gen_random_uuid(), x.ant, 'texto', x.ant is not null, x.quando from public.events e join (values
  ('e-novo', null, now()), ('e-novo', 'texto', now()), ('e-novo', 'texto', now()), ('e-velho', null, now()), ('e-pub', null, now() - interval '3 days'), ('e-pub', 'texto', now())) x(ide, ant, quando) on x.ide = e.id_evento;
select t.chk('as quatro contagens são separadas e edição não é matéria nova', t.ind() -> 'producao' = '{"pautas_novas": 1, "entregas_do_acervo": 1, "atualizacoes_materiais": 0, "complementacoes": 1, "materias_novas": 2}', (t.ind() -> 'producao')::text);
insert into public.execucoes (id_execucao, inicio, status_final, empresa_id, carteira_id, totais) select 'M7-1', now() - interval '1 hour', 'concluída', 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000',
  jsonb_build_object('novidades', jsonb_build_array(jsonb_build_object('event_id', id))) from public.events where id_evento = 'e-pub';
select t.chk('texto refeito depois de fato novo conta como atualização material', (t.ind() #>> '{producao,atualizacoes_materiais}')::int = 1 and (t.ind() #>> '{producao,complementacoes}')::int = 0, (t.ind() -> 'producao')::text);
select t.chk('novidade detectada aparece à parte', (t.ind() ->> 'novidades_detectadas')::int = 1);

-- cobertura ------------------------------------------------------------------------------------------------
select t.chk('termo sem acento e sem caixa casa com o tema', (select (x ->> 'eventos_janela')::int from jsonb_array_elements(t.ind() -> 'temas') x where x ->> 'chave' = 'barragens') = 2, t.ind()::text);
select t.chk('leitura do módulo pelas cartas conta como verificação', not t.alerta('tema_nao_verificado', 'pautas') and not t.alerta('tema_sem_monitoramento', 'pautas'));
select t.chk('tema sem regra e sem leitura avisa', t.alerta('tema_sem_monitoramento', 'cavernas'));
select t.ev('p' || i, 'Pauta ' || i, 'em_apuracao', null, 1) from generate_series(1, 8) i;
select t.chk('concentração de tema e de fonte avisa', t.alerta('concentracao_de_tema', 'pautas') and t.alerta('concentracao_de_fonte'));
insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, config_json) values ('ae000000-0000-0000-0000-000000000000', 'Cavernas', 'af200000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', 'x',
  '{"schema":"radar-regra/1","chave":"regra-cavernas","adaptador":"json-listagem","temas":["cavernas"]}');
insert into public.execucoes (id_execucao, inicio, status_final, empresa_id, carteira_id, totais) values ('REGRA-1', now(), 'falha', 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', '{"regra":{"id":"ae000000-0000-0000-0000-000000000000"}}');
select t.chk('última leitura com falha é fonte indisponível, não zero', t.alerta('fonte_indisponivel', 'cavernas') and not t.alerta('sem_fato_novo', 'cavernas'));
insert into public.execucoes (id_execucao, inicio, status_final, empresa_id, carteira_id, totais) values ('REGRA-2', now() + interval '1 second', 'concluída', 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', '{"regra":{"id":"ae000000-0000-0000-0000-000000000000"}}');
select t.chk('lida sem resultado explica a insuficiência', t.alerta('sem_fato_novo', 'cavernas'));
select t.ev('r1', 'Sem o termo no título', 'em_apuracao', null, 0, 'M7_copam_cmi', 'ae000000-0000-0000-0000-000000000000');
select t.chk('regra de um tema só define o tema do evento', (select (x ->> 'eventos_janela')::int from jsonb_array_elements(t.ind() -> 'temas') x where x ->> 'chave' = 'cavernas') = 1);

-- reabastecimento ------------------------------------------------------------------------------------------
insert into public.documentos (event_id, url, hash_documento, empresa_id) select id, 'https://x', 'h', empresa_id from public.events where id_evento = 'e-acervo';
insert into public.evidencias (event_id, documento_id, trecho_literal, empresa_id) select id, (select id from public.documentos limit 1), 'prova', empresa_id from public.events where id_evento in ('e-acervo','e-velho','e-pub','e-desc','e-novo');
create temp table reab as select public.carteira_reabastecimento('a1000000-0000-0000-0000-000000000000', 50) as r;
select t.chk('só acervo com prova, sem publicado, descartado ou pronto', (select jsonb_agg(x ->> 'id_evento' order by x ->> 'id_evento') from reab, jsonb_array_elements(r -> 'itens') x) = '["e-acervo", "e-velho"]', (select r::text from reab));
select t.chk('sugere IA só para quem não tem texto', (select x ->> 'acao' from reab, jsonb_array_elements(r -> 'itens') x where x ->> 'id_evento' = 'e-acervo') = 'enviar_para_ia_assistida');
select t.chk('tema menos coberto vem primeiro', (select r #>> '{itens,0,id_evento}' from reab) = 'e-acervo');

-- dossiê ---------------------------------------------------------------------------------------------------
insert into public.dossies_enriquecimento (event_id, empresa_id, versao, etapa, hash_conteudo, conteudo) select id, empresa_id, 1, 'reanalise', 'h1', '{"schema":"radar-dossie/1"}' from public.events where id_evento = 'e-acervo';
select t.chk('dossiê não é editado', t.falha($$update public.dossies_enriquecimento set etapa = 'fontes_complementares'$$) like '%nova versão%');
select t.chk('mesmo conteúdo não vira versão nova', t.falha($$insert into public.dossies_enriquecimento (event_id, empresa_id, versao, etapa, hash_conteudo, conteudo) select id, empresa_id, 2, 'reanalise', 'h1', '{"schema":"radar-dossie/1"}' from public.events where id_evento = 'e-acervo'$$) like '%duplicate%');

-- acesso ---------------------------------------------------------------------------------------------------
select t.sou('00000000-0000-0000-0000-00000000000b');
set role authenticated;
select t.chk('outra empresa não lê indicadores', t.falha($$select public.carteira_indicadores('a1000000-0000-0000-0000-000000000000')$$) like '%sem acesso%');
select t.chk('outra empresa não lê acervo', t.falha($$select public.carteira_reabastecimento('a1000000-0000-0000-0000-000000000000')$$) like '%sem acesso%');
select t.chk('outra empresa não vê temas, metas nem dossiês', (select count(*) from public.carteira_temas) + (select count(*) from public.carteira_metas) + (select count(*) from public.dossies_enriquecimento) = 0);
select t.chk('a própria empresa lê', (public.carteira_indicadores('b1000000-0000-0000-0000-000000000000') ->> 'estoque')::int = 0);
select t.chk('quem não é master não grava metas', t.falha($$select public.carteira_metas_salvar('b1000000-0000-0000-0000-000000000000', '{}')$$) like '%master%');
select t.chk('quem não é master não grava tema', t.falha($$insert into public.carteira_temas (carteira_id, empresa_id, chave, nome) values ('b1000000-0000-0000-0000-000000000000','b0000000-0000-0000-0000-000000000000','xxx','x')$$) is not null);
select t.chk('metas não aceitam escrita direta', t.falha($$insert into public.carteira_metas (carteira_id, empresa_id, versao) values ('b1000000-0000-0000-0000-000000000000','b0000000-0000-0000-0000-000000000000',9)$$) like '%permission%');
reset role;
select t.chk('módulo curto (M7) casa com o nome completo do evento',
  app_private.evento_no_tema(e, tm, '{}'::jsonb) and not app_private.evento_no_tema(e, tm9, '{}'::jsonb))
  from (select (jsonb_populate_record(null::public.events, '{"modulo": "M7_copam_cmi"}')).*) e,
       (select (jsonb_populate_record(null::public.carteira_temas, '{"criterios": {"modulos": ["M7"]}}')).*) tm,
       (select (jsonb_populate_record(null::public.carteira_temas, '{"criterios": {"modulos": ["M9A"]}}')).*) tm9;
set role anon;
select t.chk('anônimo não executa', t.falha($$select public.carteira_indicadores('b1000000-0000-0000-0000-000000000000')$$) like '%permission%');
select t.chk('anônimo não lê tema', t.falha($$select 1 from public.carteira_temas$$) like '%permission%');
reset role;
