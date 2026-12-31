-- Desfaz 20270127_reavaliacao_por_carteira.sql. Recusa com carteira já configurada: sem a chave, a fila antiga voltaria a ser consumível.
begin;
do $$
declare d text; r record;
begin
  if to_regclass('public.reavaliacao_carteira') is not null then
    if exists (select 1 from public.reavaliacao_carteira) then raise exception 'rollback_recusado: há carteira configurada'; end if;
  end if;
  for r in select * from (values
    ('public.reavaliacao_pos_ia_reservar(uuid)', 'situacao=''pendente'' and tentativas>=3 and reservada_ate<now();', 'situacao=''pendente'' and tentativas>=3 and reservada_ate<now() and app_private.reavaliacao_liberada(carteira_id,criada_em);'),
    ('public.reavaliacao_pos_ia_reservar(uuid)', 'and situacao=''pendente'' and tentativas<3 and (', 'and app_private.reavaliacao_liberada(carteira_id,criada_em) and situacao=''pendente'' and tentativas<3 and ('),
    -- desdobramento de processo acompanhado: com a chave desligada não abre recálculo (a reavaliação editorial continua, para uma pessoa);
    -- ligada, só reaproveita tarefa que a reserva aceitaria
    ('app_private.acompanhamento_pedir_reavaliacao(uuid, uuid)', 'and e.status_editorial::text not in (''publicado'',''pronto_para_publicar'',''arquivado'',''descartado'') then',
     'and app_private.reavaliacao_liberada(e.carteira_id, now()) and e.status_editorial::text not in (''publicado'',''pronto_para_publicar'',''arquivado'',''descartado'') then'),
    ('app_private.acompanhamento_pedir_reavaliacao(uuid, uuid)', 'and q.concluida_em is null order by q.criada_em desc limit 1 for update;',
     'and q.concluida_em is null and app_private.reavaliacao_liberada(q.carteira_id, q.criada_em) order by q.criada_em desc limit 1 for update;')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then execute replace(d, r.para, r.de); end if;
  end loop;
end $$;
drop function if exists app_private.reavaliacao_liberada(uuid, timestamptz);
drop function if exists public.reavaliacao_carteira_salvar(uuid, text, text);
drop table if exists public.reavaliacao_carteira;
commit;
