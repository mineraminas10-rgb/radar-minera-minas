-- Um registro de cada tipo nas duas empresas (A e B vêm de metas_temas/00_schema.sql).
insert into public.usuarios_perfil (id, role, ativo) values ('00000000-0000-0000-0000-00000000000c', 'admin', true), ('00000000-0000-0000-0000-00000000000d', 'admin', false), ('00000000-0000-0000-0000-00000000000e', 'admin', true);
insert into public.usuario_empresas (usuario_id, empresa_id, ativo) values ('00000000-0000-0000-0000-00000000000c', 'a0000000-0000-0000-0000-000000000000', true),
  ('00000000-0000-0000-0000-00000000000d', 'a0000000-0000-0000-0000-000000000000', true), ('00000000-0000-0000-0000-00000000000e', 'a0000000-0000-0000-0000-000000000000', false);
insert into public.sources (id, nome, url_base, empresa_id) values ('bf000000-0000-0000-0000-000000000000', 'Fonte B', 'https://dados.exemplo.gov.br/b', 'b0000000-0000-0000-0000-000000000000');
insert into public.carteira_fontes (carteira_id, source_id) values ('b1000000-0000-0000-0000-000000000000', 'bf000000-0000-0000-0000-000000000000');
insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, config_json) values
  ('ae000000-0000-0000-0000-000000000000', 'Regra A', 'af000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000', 'x', '{"schema":"radar-regra/1","chave":"regra-a","adaptador":"json-listagem"}'),
  ('bd000000-0000-0000-0000-000000000000', 'Regra B', 'bf000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000000', 'x', '{"schema":"radar-regra/1","chave":"regra-b","adaptador":"json-listagem"}');
insert into public.events (id, id_evento, titulo_fato, empresa_id, carteira_id) values ('ab000000-0000-0000-0000-000000000000', 'EV-A', 'Fato A', 'a0000000-0000-0000-0000-000000000000', 'a1000000-0000-0000-0000-000000000000'),
  ('be000000-0000-0000-0000-000000000000', 'EV-B', 'Fato B', 'b0000000-0000-0000-0000-000000000000', 'b1000000-0000-0000-0000-000000000000');
insert into public.execucoes (id, id_execucao, inicio, empresa_id, carteira_id) select e.id, 'EX-' || e.id_evento, now(), e.empresa_id, e.carteira_id from public.events e;
insert into public.log_coleta (execucao_id, source_id, analisados, empresa_id) select x.id, f.source_id, 0, x.empresa_id from public.execucoes x join lateral (select source_id from public.carteira_fontes where carteira_id = x.carteira_id limit 1) f on true;
insert into public.event_scores (event_id, versao_score, empresa_id) select id, 'CRIT-V1.3', empresa_id from public.events;
insert into public.documentos (event_id, url, hash_documento, empresa_id) select id, 'https://x', 'h', empresa_id from public.events;
insert into public.evidencias (event_id, trecho_literal, empresa_id) select id, 'trecho', empresa_id from public.events;
insert into public.checklist_editorial (event_id, pergunta_numero, resposta, empresa_id) select id, 1, 'confirmado', empresa_id from public.events;
insert into public.carteira_membros (carteira_id, event_id) select carteira_id, id from public.events;
insert into public.carteira_pesos (carteira_id, componente, peso, empresa_id) select carteira_id, 'x', 1, empresa_id from public.events;
insert into public.carteira_temas (carteira_id, empresa_id, chave, nome) select carteira_id, empresa_id, 'tema', 'Tema' from public.events;
insert into public.carteira_metas (carteira_id, empresa_id, versao) select carteira_id, empresa_id, 1 from public.events;
insert into public.dossies_enriquecimento (event_id, empresa_id, versao, etapa, hash_conteudo, conteudo) select id, empresa_id, 1, 'reanalise', 'h', '{"schema":"radar-dossie/1"}' from public.events;
