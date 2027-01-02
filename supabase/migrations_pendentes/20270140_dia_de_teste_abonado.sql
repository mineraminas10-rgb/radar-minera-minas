-- RAD-031 e 101. "Não devemos desconsiderar nenhuma coleta dos 3 dias de testes por causa da ANM" (Raphaela, 01/01/2027).
-- A ANM desligou todos os sistemas em 31/12/2026, sem previsão (comunicado oficial das 10h44). A regra de 20270129 continua valendo para o resto:
-- só os dias registrados aqui, com motivo e quem decidiu, contam sem a leitura da fonte. Precisa ter havido rodada no dia.
-- Não muda fato, nota, tarefa nem as outras travas: a carteira continua sem ir ao piloto enquanto a fonte dela não for lida.
-- Exige 20270129. Volta: 20270140_dia_de_teste_abonado_rollback.sql
begin;
create table if not exists public.producao_dias_abonados (
  carteira_id uuid not null references public.carteiras(id),
  dia date not null,
  motivo text not null,
  decidido_por text not null,
  criado_em timestamptz not null default now(),
  primary key (carteira_id, dia)
);
alter table public.producao_dias_abonados enable row level security;
revoke all on public.producao_dias_abonados from public, anon, authenticated;

create or replace function app_private.producao_dia_valido(p_carteira uuid, p_dia date) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select exists (select 1 from public.producao_dias_abonados a where a.carteira_id = p_carteira and a.dia = p_dia) or (
  select coalesce(bool_and(u.status_final = 'concluída'), false) from (
    select distinct on (x.versao_coletor) x.versao_coletor, x.status_final from public.execucoes x
     where x.carteira_id = p_carteira and (x.inicio at time zone 'America/Sao_Paulo')::date = p_dia
       and coalesce(x.versao_coletor, '') !~ '^(casos-prioritarios|leitura-manual|gravacao-assistida)'
     order by x.versao_coletor, x.inicio desc) u)
$f$;

-- a lista de prontidão diz quantos dias contam por decisão, para ninguém ler como fonte lida
do $$
declare d text := pg_get_functiondef('public.producao_prontidao(uuid)'::regprocedure); r record;
begin
  for r in select * from (values
    ('''simulação em pelo menos 3 dias com a fonte lida sem falha''', '''simulação em pelo menos 3 dias com a fonte lida sem falha ou abonados'''),
    ('format(''%s tarefas; %s dias valem, de %s com rodada'', v_sim, v_dias, (select count(*) from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao''))',
     'format(''%s tarefas; %s dias valem, de %s com rodada; abonados: %s'', v_sim, v_dias, (select count(*) from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao''), (select count(*) from public.producao_dias_abonados b join public.producao_rodadas z on z.carteira_id = b.carteira_id and z.dia = b.dia and z.modo = ''simulacao'' where b.carteira_id = p_carteira))')
  ) x(de, para) loop
    if position(r.para in d) > 0 then continue; end if;
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função producao_prontidao mudou: revise esta migração'; end if;
    d := replace(d, r.de, r.para);
  end loop;
  execute d;
end $$;

-- os 3 dias de teste da carteira que só lê a ANM; nas outras, os dias já contam pela leitura
insert into public.producao_dias_abonados (carteira_id, dia, motivo, decidido_por)
  select c.id, d::date, 'ANM desligou todos os sistemas em 31/12/2026', 'Raphaela, 01/01/2027'
    from public.carteiras c cross join generate_series(date '2026-12-31', date '2027-01-02', interval '1 day') d
   where c.id = '5e555f7f-647d-4bd0-a625-4bae3b899936'
on conflict do nothing;
commit;
