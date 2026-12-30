-- Amostra do M7 com o que o Copam publicou na 143ª reunião da CMI (18/12/2026). Endereços, processos e
-- trechos são dos PDFs oficiais lidos em 30/12/2026, assim como a data do parecer do Projeto Bandeira (11/11/2026). As demais
-- datas e os identificadores do banco são de teste.
insert into public.empresas (id, nome, slug) values ('4a8f5089-7662-4b38-a07b-907b76428a88', 'Minera teste', 'minera-teste');
insert into public.carteiras (id, nome, empresa_id) values ('3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'Licenciamento teste', '4a8f5089-7662-4b38-a07b-907b76428a88');
create function t.m7(p_id text, p_proc text, p_dias int, p_status text default 'em_apuracao', p_texto text default null) returns uuid language sql as $$
  insert into public.events (id_evento, titulo_fato, tipo_evento, status_editorial, empresa_id, carteira_id, modulo, data_evento, processo, pre_release)
  values (p_id, p_id, 'pauta_cmi', p_status::public.status_editorial, '4a8f5089-7662-4b38-a07b-907b76428a88', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'M7_copam_cmi', t.hoje() - p_dias, p_proc, p_texto) returning id $$;
create function t.doc(p_ev text, p_arq text, p_tipo text) returns uuid language sql as $$
  insert into public.documentos (event_id, url, hash_documento, tipo, orgao, status, empresa_id)
  select id, 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/' || p_arq || '.pdf', md5(p_arq || p_ev), p_tipo, 'COPAM', 'processado', empresa_id from public.events where id_evento = p_ev returning id $$;
select t.m7('cmi-bandeira', '116/2024', 12), t.m7('cmi-indeferimento', '8513/2026', 12), t.m7('cmi-so-pauta', '50112/2025', 12), t.m7('cmi-antigo', '160/1997/16/2007', 400),
       t.m7('cmi-com-texto', '1317/2023', 12, 'em_apuracao', 'Texto pronto'), t.m7('cmi-arquivado', '55974/2025', 12, 'arquivado');
select t.doc('cmi-bandeira', 'mvZgqJs8dNQVMHN_todYUXoTDH5YEfzG', 'documento_item_pauta'), t.doc('cmi-indeferimento', 'z707Oei2pzF0bE3JeLCI4rOSvnP575Cf', 'documento_item_pauta'),
       t.doc('cmi-so-pauta', 'GXtQ8zXG5jkhkw7RlszyIHASfxY-WjHC', 'pauta_copam'), t.doc('cmi-antigo', 'TGUYj-w9o7X6-ejMeezz4T7D7FBXNVIv', 'documento_item_pauta'),
       t.doc('cmi-com-texto', 'amostra-com-texto', 'documento_item_pauta');
insert into public.evidencias (event_id, documento_id, trecho_literal, campo_sustentado, empresa_id)
select d.event_id, d.id, 'Item da pauta da 143ª RO da CMI', 'item_pauta', d.empresa_id from public.documentos d where d.tipo = 'pauta_copam';
create table t.elig_antes as select e.id, public.ia_elegibilidade_evento_para_ia(e.id) as j from public.events e where e.modulo::text <> 'M7_copam_cmi';
