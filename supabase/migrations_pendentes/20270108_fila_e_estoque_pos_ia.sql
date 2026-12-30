-- PENDENTE: não aplicada. Exige 20270107_reavaliacao_pos_ia.sql, 20261230_relevancia_antes_da_diversidade.sql e
-- 20270102_producao_automatica.sql. Desfaz com 20270108_fila_e_estoque_pos_ia_rollback.sql.
--
-- 1. A fila, o estoque e a operação automática escolhiam a nota vigente mais nova do evento. No M8 e no M9A há duas vigentes
--    (sinais do módulo e régua da carteira), e a mais nova podia ser a errada. Passa a valer app_private.ordem_da_nota.
-- 2. O estoque elegível não conta matéria com reavaliação em aberto. Quando a carteira exige nota, também não conta a que a
--    própria régua marcou como provisória ou sem evidência suficiente. Nota de uma pessoa sempre vale.
-- Só muda leitura: nenhuma nota, status, texto ou meta é alterado, e a diversidade continua só informando.
begin;
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('public.fila_decisao_score(uuid)', 'order by s.vigente desc nulls last, s.created_at desc nulls last limit 1',
     'order by s.vigente desc nulls last, app_private.ordem_da_nota(s.score_relevancia, s.versao_score), s.created_at desc nulls last limit 1'),
    ('public.carteira_estoque_diversidade(uuid)', 'and vigente order by created_at desc limit 1', 'and vigente order by app_private.ordem_da_nota(score_relevancia, versao_score), created_at desc limit 1'),
    ('public.carteira_estoque_elegivel(uuid)', 'and vigente order by created_at desc limit 1', 'and vigente order by app_private.ordem_da_nota(score_relevancia, versao_score), created_at desc limit 1'),
    ('public.carteira_reabastecimento(uuid, int)', 'and vigente order by created_at desc limit 1', 'and vigente order by app_private.ordem_da_nota(score_relevancia, versao_score), created_at desc limit 1'),
    ('app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz)', 'and vigente order by created_at desc limit 1', 'and vigente order by app_private.ordem_da_nota(score_relevancia, versao_score), created_at desc limit 1'),
    ('public.carteira_estoque_elegivel(uuid)', 's.score_normalizado, s.tem from base b', 's.score_normalizado, s.tem, s.de_pessoa, s.provisoria from base b'),
    ('public.carteira_estoque_elegivel(uuid)', 'score_normalizado, true as tem from public.event_scores',
     'score_normalizado, true as tem, score_relevancia is not null as de_pessoa, estagio = ''preliminar'' and (componentes ->> ''provisoria'' = ''true'' or componentes ->> ''evidencia_suficiente'' = ''false'') as provisoria from public.event_scores'),
    ('public.carteira_estoque_elegivel(uuid)', E'then ''abaixo_da_prioridade'' end\n',
     E'then ''abaixo_da_prioridade'' end,\n             case when v_exige_nota and n.provisoria and not n.de_pessoa then ''nota_provisoria'' end,\n             case when not coalesce(n.de_pessoa, false) then (select case x.situacao when ''pendente'' then ''reavaliacao_pendente'' when ''aguardando_evidencia'' then ''aguarda_comprovacao'' when ''aguardando_regra'' then ''aguarda_vinculo_com_a_regra'' when ''falha_tecnica'' then ''reavaliacao_com_falha'' end\n                  from public.reavaliacoes_pos_ia x where x.event_id = n.id order by x.criada_em desc, x.api_execucao_id desc limit 1) end\n')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then continue; end if;   -- já aplicada
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
create index if not exists idx_reavaliacoes_pos_ia_evento on public.reavaliacoes_pos_ia (event_id, criada_em desc);
commit;
