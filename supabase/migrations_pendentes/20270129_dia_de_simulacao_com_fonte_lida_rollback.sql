-- Desfaz 20270129_dia_de_simulacao_com_fonte_lida.sql. Não há dado a preservar: a migração só muda a contagem.
begin;
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('public.producao_prontidao(uuid)', E'select count(*) into v_dias from (select (created_at at time zone ''America/Sao_Paulo'')::date from public.producao_tarefas where carteira_id = p_carteira and modo = ''simulacao''\n    union select dia from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao'') q;',
     E'select count(*) into v_dias from (select (created_at at time zone ''America/Sao_Paulo'')::date from public.producao_tarefas where carteira_id = p_carteira and modo = ''simulacao''\n    union select dia from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao'') q(dia) where app_private.producao_dia_valido(p_carteira, q.dia);'),
    ('public.producao_prontidao(uuid)', '''simulação em pelo menos 3 dias diferentes'', v_dias >= 3, format(''%s tarefas em %s dias'', v_sim, v_dias))',
     '''simulação em pelo menos 3 dias com a fonte lida sem falha'', v_dias >= 3, format(''%s tarefas; %s dias valem, de %s com rodada'', v_sim, v_dias, (select count(*) from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao'')))')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.de in d) > 0 then continue; end if;
    if (length(d) - length(replace(d, r.para, ''))) / length(r.para) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.para, r.de);
  end loop;
end $$;
drop function if exists app_private.producao_dia_valido(uuid, date);
commit;
