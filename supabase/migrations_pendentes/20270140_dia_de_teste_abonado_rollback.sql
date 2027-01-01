-- Desfaz 20270140_dia_de_teste_abonado.sql: volta a contagem de 20270129. Os abonos são apagados; o motivo fica na migração.
begin;
create or replace function app_private.producao_dia_valido(p_carteira uuid, p_dia date) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select coalesce(bool_and(u.status_final = 'concluída'), false) from (
    select distinct on (x.versao_coletor) x.versao_coletor, x.status_final from public.execucoes x
     where x.carteira_id = p_carteira and (x.inicio at time zone 'America/Sao_Paulo')::date = p_dia
       and coalesce(x.versao_coletor, '') !~ '^(casos-prioritarios|leitura-manual|gravacao-assistida)'
     order by x.versao_coletor, x.inicio desc) u
$f$;
do $$
declare d text := pg_get_functiondef('public.producao_prontidao(uuid)'::regprocedure); r record;
begin
  for r in select * from (values
    ('''simulação em pelo menos 3 dias com a fonte lida sem falha ou abonados''', '''simulação em pelo menos 3 dias com a fonte lida sem falha'''),
    ('format(''%s tarefas; %s dias valem, de %s com rodada; abonados: %s'', v_sim, v_dias, (select count(*) from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao''), (select count(*) from public.producao_dias_abonados b join public.producao_rodadas z on z.carteira_id = b.carteira_id and z.dia = b.dia and z.modo = ''simulacao'' where b.carteira_id = p_carteira))',
     'format(''%s tarefas; %s dias valem, de %s com rodada'', v_sim, v_dias, (select count(*) from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao''))')
  ) x(de, para) loop d := replace(d, r.de, r.para); end loop;
  execute d;
end $$;
drop table if exists public.producao_dias_abonados;
commit;
