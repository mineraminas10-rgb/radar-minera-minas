-- Decisão do TCE na IA assistida. Ids e datas relativas são de teste.
select t.lic(x, 'M1_licenciamento', d) from (values ('tce-ok', 16), ('tce-sem-prova', 16), ('tce-outro-site', 16), ('tce-velha', 40), ('tce-carteira-4', 16)) z(x, d);
update public.events set carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e' where id_evento like 'tce-%' and id_evento <> 'tce-carteira-4';
select t.lprova('tce-ok', 'decisao_tribunal_de_contas', 'p. 17', t.hoje() - 1, 'https://tce.mg.gov.br/'), t.lprova('tce-sem-prova', 'novidade_caso_prioritario', 'p. 1', t.hoje() - 1, 'https://tce.mg.gov.br/'),
  t.lprova('tce-outro-site', 'decisao_tribunal_de_contas', 'p. 1', t.hoje() - 1, 'https://exemplo.org/tce.mg.gov.br/'), t.lprova('tce-velha', 'decisao_tribunal_de_contas', 'p. 1', t.hoje() - 1, 'https://tce.mg.gov.br/'),
  t.lprova('tce-carteira-4', 'parecer_licenca_ambiental', 'p. 1', t.hoje() - 1, 'https://tce.mg.gov.br/');
select t.chk('decisão no site do TCE, com página, libera a seleção humana', t.livre('tce-ok'), t.el('tce-ok')::text);
select t.chk('título da notícia, outro site e parecer fora da Semad não liberam', not exists (select 1 from unnest(array['tce-sem-prova','tce-outro-site','tce-carteira-4']) x where t.livre(x) or not t.motivo(x, 'bloqueado_por_falta_de_documento')));
select t.chk('decisão com mais de 30 dias é fato histórico', not t.livre('tce-velha') and t.motivo('tce-velha', 'fato_historico'));
select t.chk('nenhum evento anterior mudou de elegibilidade', (select count(*) > 10 and bool_and(public.ia_elegibilidade_evento_para_ia(id) = j) from t.elig_regua));
select t.chk('a carteira 5 tem um texto ligado, com a orientação do TCE e as regras do licenciamento', (select count(*) = 1 and bool_and(prompt ->> 'orientacao' like '%Tribunal de Contas%' and prompt ->> 'abordagem' like '%abra por essa mudança%'
  and prompt ->> 'criterios' = (select prompt ->> 'criterios' from public.carteira_ia where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and modulo = 'm1' and vigente)) from public.carteira_ia where carteira_id = '914bc570-d828-49f2-88c6-8ac116275c8e' and vigente));
select t.chk('nenhuma IA foi chamada', not exists (select 1 from public.api_execucoes x join public.events e on e.id = x.event_id where e.id_evento like 'tce-%'));
