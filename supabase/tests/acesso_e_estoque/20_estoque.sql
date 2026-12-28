-- Estoque mínimo com diversidade de temas. Carteira a2 (empresa A) começa vazia.
create function t.div() returns jsonb language sql as $$ select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000') $$;
create function t.avisa(p text) returns boolean language sql as $$ select exists (select 1 from jsonb_array_elements(t.div() -> 'alertas') a where a ->> 'tipo' = p) $$;
create function t.pronta(p_id text, p_titulo text, p_status text default 'pronto_para_publicar', p_texto text default 'texto') returns void language sql as $$
  insert into public.events (id_evento, titulo_fato, status_editorial, pre_release, empresa_id, carteira_id, modulo, fonte_id, data_evento)
  select p_id, p_titulo, p_status::public.status_editorial, p_texto, 'a0000000-0000-0000-0000-000000000000', 'a2000000-0000-0000-0000-000000000000', 'M7_copam_cmi', 'af000000-0000-0000-0000-000000000000', current_date $$;
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('sem configuração valem 10 matérias e 3 temas', (t.div() ->> 'estoque_minimo')::int = 10 and (t.div() ->> 'min_temas_configurado')::int = 3, t.div()::text);
select t.chk('carteira vazia avisa que faltam 10 e não cria nada', (t.div() ->> 'faltam')::int = 10 and t.avisa('estoque_abaixo_da_meta') and not (t.div() ->> 'atendida')::boolean);
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, prioridade, situacao, criterios) select 'a2000000-0000-0000-0000-000000000000', 'a0000000-0000-0000-0000-000000000000', c, n, p, 'ativo', jsonb_build_object('termos', jsonb_build_array(c))
  from (values ('barragem','Barragens',1), ('outorga','Outorgas',2), ('caverna','Cavernas',3), ('ferrovia','Ferrovias',4)) x(c, n, p);
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome, prioridade, situacao, criterios, tema_pai_id) select carteira_id, empresa_id, 'rejeito', 'Rejeito', 3, 'ativo', '{"termos":["rejeito"]}', id from public.carteira_temas where chave = 'barragem' and carteira_id = 'a2000000-0000-0000-0000-000000000000';
select t.pronta('d' || n, 'Barragem ' || n) from generate_series(1, 9) n;
select t.pronta('d10', 'Rejeito novo');
select t.chk('dez matérias de um tema só: quantidade atendida, diversidade não', (t.div() ->> 'faltam')::int = 0 and (t.div() ->> 'temas_cobertos')::int = 1 and t.avisa('estoque_pouco_diverso') and not (t.div() ->> 'atendida')::boolean, t.div()::text);
select t.chk('estoque concentrado avisa', t.avisa('estoque_concentrado'));
select t.chk('subtema conta no tema principal', (select (x ->> 'prontas')::int from jsonb_array_elements(t.div() -> 'temas') x where x ->> 'chave' = 'barragem') = 10, t.div()::text);
select t.pronta('d11', 'Outorga negada'), t.pronta('d12', 'Caverna em risco');
select t.chk('três temas atendem o mínimo', (t.div() ->> 'atendida')::boolean and (t.div() ->> 'temas_cobertos')::int = 3, t.div()::text);
select t.pronta('d13', 'Ferrovia repetida'), t.pronta('d14', 'FERROVIA repetida'), t.pronta('d15', 'Ferrovia publicada', 'publicado'), t.pronta('d16', 'Ferrovia sem texto', 'pronto_para_publicar', ' '), t.pronta('d17', 'Assunto solto');
select t.chk('repetida conta uma vez; publicada e sem texto não contam', (t.div() ->> 'estoque')::int = 14 and (select (x ->> 'prontas')::int from jsonb_array_elements(t.div() -> 'temas') x where x ->> 'chave' = 'ferrovia') = 1, t.div()::text);
select t.chk('o total bate com carteira_indicadores', (t.div() ->> 'estoque')::int = (public.carteira_indicadores('a2000000-0000-0000-0000-000000000000') ->> 'estoque')::int);
select t.chk('matéria sem tema aparece à parte', (t.div() ->> 'sem_tema')::int = 1);
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"producao_diaria": 4, "min_temas_estoque": 8}');
select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"estoque_minimo": 20}');
select t.chk('meta diária e mínimo de temas são da carteira e passam de uma versão para a outra', (select producao_diaria = 4 and min_temas_estoque = 8 and estoque_minimo = 20 from public.carteira_metas where vigente and carteira_id = 'a2000000-0000-0000-0000-000000000000'));
select t.chk('não exige mais temas do que a carteira tem', (t.div() ->> 'min_temas_estoque')::int = 4);
select t.chk('valor fora do limite é recusado', t.falha($$select public.carteira_metas_salvar('a2000000-0000-0000-0000-000000000000', '{"min_temas_estoque": 0}')$$) is not null);
select t.sou('00000000-0000-0000-0000-00000000000b');
set role authenticated;
select t.chk('outra empresa não lê a diversidade', t.falha($$select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000')$$) like '%sem acesso%');
reset role; set role anon;
select t.chk('sem login não executa', t.falha($$select public.carteira_estoque_diversidade('a2000000-0000-0000-0000-000000000000')$$) like '%permission%');
reset role;
