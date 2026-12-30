-- M1/M5 na IA assistida. Processos e trechos são de documentos públicos da Semad de dezembro/2026; ids e datas relativas são de teste.
create function t.lic(p_id text, p_mod text, p_dias int, p_status text default 'em_apuracao', p_texto text default null) returns uuid language sql as $$
  insert into public.events (id_evento, titulo_fato, tipo_evento, status_editorial, empresa_id, carteira_id, modulo, data_evento, data_publicacao, processo, pre_release)
  values (p_id, p_id, 'licenciamento', p_status::public.status_editorial, '4a8f5089-7662-4b38-a07b-907b76428a88', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa', p_mod::public.modulo_semad,
          case when p_mod like 'M5%' then t.hoje() + 3 else t.hoje() - p_dias end, t.hoje() - p_dias, p_id, p_texto) returning id $$;
create function t.lprova(p_ev text, p_campo text, p_pag text, p_data date default t.hoje() - 1, p_url text default 'https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/') returns void language sql as $$
  with d as (insert into public.documentos (event_id, url, hash_documento, tipo, status, data_documento, empresa_id)
    select id, p_url || p_ev || p_campo, md5(p_ev || p_campo), 'parecer_tecnico', 'processado', p_data, empresa_id from public.events where id_evento = p_ev returning id, event_id, empresa_id)
  insert into public.evidencias (event_id, documento_id, trecho_literal, campo_sustentado, pagina_secao, empresa_id)
  select event_id, id, 'Os fatos registrados invalidam o estudo espeleológico apresentado pelo empreendedor.', p_campo, p_pag, empresa_id from d $$;
select t.lic('l-ok', 'M1_licenciamento', 13), t.lic('l-decisao', 'M1_licenciamento', 13), t.lic('l-lista', 'M1_licenciamento', 13), t.lic('l-sem-pagina', 'M1_licenciamento', 13),
  t.lic('l-futuro', 'M1_licenciamento', 13), t.lic('l-outro-site', 'M1_licenciamento', 13), t.lic('l-velha', 'M1_licenciamento', 40), t.lic('l-arquivada', 'M1_licenciamento', 13, 'arquivado'),
  t.lic('l-com-texto', 'M1_licenciamento', 13, 'em_apuracao', 'Texto pronto'), t.lic('l-retirada', 'M1_licenciamento', 13),
  t.lic('a-ok', 'M5_audiencias_eia_rima', 42), t.lic('a-velha', 'M5_audiencias_eia_rima', 46), t.lic('a-sem-edital', 'M5_audiencias_eia_rima', 6);
select t.lprova('l-ok', 'parecer_licenca_ambiental', 'p. 6'), t.lprova('l-decisao', 'decisao_licenca_ambiental', 'p. 1'), t.lprova('l-lista', 'registro_da_fonte', 'p. 1'), t.lprova('l-sem-pagina', 'parecer_licenca_ambiental', ' '),
  t.lprova('l-futuro', 'parecer_licenca_ambiental', 'p. 1', t.hoje() + 1), t.lprova('l-outro-site', 'parecer_licenca_ambiental', 'p. 1', t.hoje() - 1, 'https://exemplo.org/licenciamento/'), t.lprova('l-velha', 'parecer_licenca_ambiental', 'p. 1'),
  t.lprova('l-arquivada', 'parecer_licenca_ambiental', 'p. 1'), t.lprova('l-com-texto', 'parecer_licenca_ambiental', 'p. 1'), t.lprova('l-retirada', 'parecer_licenca_ambiental', 'p. 1'),
  t.lprova('a-ok', 'edital_audiencia_publica', 'edital'), t.lprova('a-velha', 'edital_audiencia_publica', 'edital'), t.lprova('a-sem-edital', 'parecer_licenca_ambiental', 'p. 1');
update public.evidencias set superseded = true where event_id = (select id from public.events where id_evento = 'l-retirada');

select t.chk('M1/M5: a carteira tem uma versão ligada de cada texto, mesmo depois de desfazer e reaplicar', (select count(*) = 2 and bool_and(vigente) from public.carteira_ia where modulo in ('m1','m5')));
select t.chk('M1: parecer ou decisão com página libera a seleção humana', t.livre('l-ok') and t.livre('l-decisao'), t.el('l-ok')::text);
select t.chk('M1: linha de listagem, página vazia, data futura, outro site e prova retirada não liberam',
  not exists (select 1 from unnest(array['l-lista','l-sem-pagina','l-futuro','l-outro-site','l-retirada']) x where t.livre(x) or not t.motivo(x, 'bloqueado_por_falta_de_documento')));
select t.chk('M1: decisão com mais de 30 dias é fato histórico', not t.livre('l-velha') and t.motivo('l-velha', 'fato_historico'), t.el('l-velha')::text);
select t.chk('M1: arquivada e com texto pronto ficam de fora', not t.livre('l-arquivada') and not t.livre('l-com-texto') and t.motivo('l-com-texto', 'enriquecimento_ja_concluido'));
select t.chk('M5: edital de 42 dias com prazo aberto vale; a data usada é a da publicação', t.livre('a-ok') and t.el('a-ok') #>> '{atualidade,origem}' = 'data_publicacao', t.el('a-ok')::text);
select t.chk('M5: edital de 46 dias não vale', not t.livre('a-velha') and t.motivo('a-velha', 'fato_historico'));
select t.chk('M5: parecer não substitui o edital', not t.livre('a-sem-edital') and t.motivo('a-sem-edital', 'bloqueado_por_falta_de_documento'));
select t.chk('M6, M7, M8 e M9A continuam com a mesma elegibilidade', (select count(*) > 10 and bool_and(public.ia_elegibilidade_evento_para_ia(id) = j) from t.elig_lic));
select t.chk('nenhuma IA foi chamada', not exists (select 1 from public.api_execucoes where event_id in (select id from public.events where id_evento ~ '^[la]-')));
