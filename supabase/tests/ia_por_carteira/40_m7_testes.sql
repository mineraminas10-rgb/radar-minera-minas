create function t.prova(p_ev text, p_campo text, p_data date, p_pag text, p_trecho text, p_ident text, p_doc text default null) returns text language plpgsql as $$
begin
  perform public.m7_prova_do_item_registrar((select id from public.events where id_evento = p_ev), (select id from public.documentos where event_id = (select id from public.events where id_evento = coalesce(p_doc, p_ev)) order by created_at limit 1), p_campo, p_data, p_pag, p_trecho, p_ident);
  return null;
exception when others then return sqlerrm; end $$;
create function t.livre(p_ev text) returns boolean language sql as $$ select (t.el(p_ev) ->> 'elegivel')::boolean $$;
create function t.motivo(p_ev text, p text) returns boolean language sql as $$ select coalesce((t.el(p_ev) -> 'flags' ->> p)::boolean, false) $$;
create table t.foto as select (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select count(*) from public.api_execucoes) ia;
select t.chk('M7: a carteira tem uma versão do texto, ligada, mesmo depois de desfazer e reaplicar', (select count(*) = 1 and bool_and(vigente) from public.carteira_ia where modulo = 'm7'));
select t.chk('M7: antes da conferência nenhum item vai para a IA', not exists (select 1 from public.events where id_evento like 'cmi-%' and t.livre(id_evento)));
select t.chk('M7: o motivo é a falta do documento', t.motivo('cmi-bandeira', 'bloqueado_por_falta_de_documento'), t.el('cmi-bandeira')::text);

select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('M7: quem não é master não registra prova', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-11', '1', 'SITUAÇÃO: Licenciamento Ambiental 116/2024 Sugestão de Deferimento', 'PA SLA: 116/2024') like 'só o master%');
select t.chk('M7: quem não é master não vê a lista de documentos', public.m7_documentos_do_item((select id from public.events where id_evento = 'cmi-bandeira')) = '[]'::jsonb);
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.chk('M7: a lista traz só o que serve de prova; pauta fica fora', jsonb_array_length(public.m7_documentos_do_item((select id from public.events where id_evento = 'cmi-bandeira'))) = 1 and public.m7_documentos_do_item((select id from public.events where id_evento = 'cmi-so-pauta')) = '[]'::jsonb);
select t.chk('M7: documento de outro item é recusado', t.prova('cmi-so-pauta', 'parecer_item_material', '2026-11-11', '1', 'Sugestão de Deferimento do licenciamento', 'PA SLA 50112/2025', 'cmi-bandeira') like 'o documento não está ligado%');
select t.chk('M7: pauta não serve de prova', t.prova('cmi-so-pauta', 'parecer_item_material', '2026-12-03', '1', 'Pauta da 143ª Reunião Ordinária da CMI', 'PA 50112/2025') like 'este documento não serve%');
select t.chk('M7: parecer não vira decisão do Copam sem trecho e página', t.prova('cmi-bandeira', 'decisao_item_copam', '2026-11-11', ' ', 'Sugestão de Deferimento do licenciamento', '116/2024') like 'informe a página%');
select t.chk('M7: identificação de outro processo é recusada', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-11', '1', 'Sugestão de Deferimento do licenciamento', 'PA SLA Nº: 8513/2026') like '%não cita o processo 116/2024');
select t.chk('M7: pedaço do número do SEI não vale como processo', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-11', '1', 'Sugestão de Deferimento do licenciamento', 'PROCESSO Nº 2090.01.0000116/2024-66') like '%não cita%');
select t.chk('M7: data futura é recusada', t.prova('cmi-bandeira', 'parecer_item_material', t.hoje() + 1, '1', 'Sugestão de Deferimento do licenciamento', '116/2024') like 'informe a data%');
select t.chk('M7: nenhuma recusa deixou rastro', not exists (select 1 from public.evidencias where campo_sustentado in ('parecer_item_material','decisao_item_copam')) and not exists (select 1 from public.documentos where data_documento is not null and event_id in (select id from public.events where id_evento like 'cmi-%')));

-- caso positivo real: Parecer nº 53/FEAM/URA LM - CAT/2026, Projeto Bandeira
select t.chk('M7 positivo: parecer do Projeto Bandeira é aceito', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-11', 'p. 1', 'SITUAÇÃO: Licenciamento Ambiental 116/2024 Sugestão de Deferimento', 'INDEXADO AO PROCESSO: PA SLA: 116/2024') is null);
select t.chk('M7 positivo: o item passa a poder ir para a IA assistida', t.livre('cmi-bandeira') and t.classe('cmi-bandeira') = 'fato_novo', t.el('cmi-bandeira')::text);
select t.chk('M7: registrar de novo não duplica', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-11', 'p. 1', 'SITUAÇÃO:  Licenciamento Ambiental 116/2024 Sugestão de Deferimento', 'PA SLA: 116/2024') is null and (select count(*) = 1 from public.evidencias where campo_sustentado = 'parecer_item_material'));
select t.chk('M7: data diferente da já conferida é recusada', t.prova('cmi-bandeira', 'parecer_item_material', '2026-11-12', 'p. 1', 'Outro trecho literal do mesmo parecer', '116/2024') like 'o documento já está com a data 11/11/2026');
-- Parecer nº 31/FEAM/GST/2026: recomenda o indeferimento
select t.chk('M7 positivo: parecer pelo indeferimento também é prova, com o zero à esquerda', t.prova('cmi-indeferimento', 'parecer_item_material', t.hoje() - 20, 'p. 1', 'PA SLA Nº: 8513/2026 SITUAÇÃO: Sugestão pelo Indeferimento', 'SLA Nº 08513/2026.') is null and t.livre('cmi-indeferimento'));
-- negativos reais
select t.chk('M7 negativo: item que só está em pauta continua fora', not t.livre('cmi-so-pauta') and t.motivo('cmi-so-pauta', 'bloqueado_por_falta_de_documento'));
select t.chk('M7 negativo: caso antigo não volta por ter parecer', t.prova('cmi-antigo', 'parecer_item_material', '2026-11-30', 'p. 1', 'PA SIAM: 00160/1997/016/2007 Situação: Sugestão pelo deferimento', 'PA SIAM: 00160/1997/016/2007') is null and not t.livre('cmi-antigo') and t.motivo('cmi-antigo', 'fato_historico'), t.el('cmi-antigo')::text);
select t.chk('M7 negativo: matéria com texto pronto não vai para a IA', t.prova('cmi-com-texto', 'parecer_item_material', '2026-11-30', 'p. 1', 'Sugestão pelo deferimento da licença', 'PA 1317/2023') is null and not t.livre('cmi-com-texto') and t.motivo('cmi-com-texto', 'enriquecimento_ja_concluido'));
select t.chk('M7 negativo: arquivado continua arquivado', not t.livre('cmi-arquivado'));
select t.chk('M7: retirar a prova fecha a trava e guarda o histórico', public.m7_prova_do_item_retirar((select id from public.evidencias where event_id = (select id from public.events where id_evento = 'cmi-indeferimento') and campo_sustentado = 'parecer_item_material'))
  and not t.livre('cmi-indeferimento'));
select t.chk('M7: a evidência retirada continua no banco', (select count(*) = 1 from public.evidencias where event_id = (select id from public.events where id_evento = 'cmi-indeferimento') and superseded));
select t.chk('M7: cada registro e retirada fica na auditoria', (select count(*) = 5 from public.admin_auditoria where acao like 'm7_prova%'), (select count(*)::text from public.admin_auditoria where acao like 'm7_prova%'));
select t.chk('M7: nenhum evento mudou e nenhuma IA foi chamada', (select ev = (select md5(string_agg(e::text, '|' order by id)) from public.events e) and ia = (select count(*) from public.api_execucoes) from t.foto));
select t.chk('M6, M8 e M9A continuam com a mesma elegibilidade de antes', (select count(*) > 10 and bool_and(public.ia_elegibilidade_evento_para_ia(id) = j) from t.elig_antes));
