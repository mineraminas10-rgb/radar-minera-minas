-- RAD-031, 101 e 057. Rodada com falha de fonte não conta como dia de simulação (Raphaela, 31/12/2026). Dia sem fato novo continua contando.
-- O dia vale quando a carteira teve ao menos uma leitura concluída e a última tentativa de cada coletor, no dia, terminou concluída.
-- Falhou às 6h e a reserva leu à tarde: vale. Leitura parcial, interrompida ou nenhuma leitura: não vale.
-- Trabalho feito por uma pessoa e a busca de casos prioritários não provam que a fonte da carteira foi lida, por isso não contam.
-- Só muda a contagem: nenhuma rodada, tarefa, nota ou fato é alterado. Volta: 20270129_dia_de_simulacao_com_fonte_lida_rollback.sql
begin;
create or replace function app_private.producao_dia_valido(p_carteira uuid, p_dia date) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select coalesce(bool_and(u.status_final = 'concluída'), false) from (
    select distinct on (x.versao_coletor) x.versao_coletor, x.status_final from public.execucoes x
     where x.carteira_id = p_carteira and (x.inicio at time zone 'America/Sao_Paulo')::date = p_dia
       and coalesce(x.versao_coletor, '') !~ '^(casos-prioritarios|leitura-manual|gravacao-assistida)'
     order by x.versao_coletor, x.inicio desc) u
$f$;
revoke all on function app_private.producao_dia_valido(uuid, date) from public;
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
    if position(r.para in d) > 0 then continue; end if;
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
commit;
