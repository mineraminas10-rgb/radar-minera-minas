-- RAD-031/101/057. Três acertos na conferência que libera uma carteira para o piloto. Não liga nada e não muda evento, nota ou texto.
-- 1. Cada rodada de planejamento fica registrada, mesmo sem fato novo. Antes, dia sem tarefa não contava como dia de simulação.
-- 2. Estoque baixo deixa de contar como problema que impede o piloto: é a falta que o piloto existe para repor. Continua no aviso da fila.
-- 3. Licenciamento, audiência e Copam vão para uma pessoa: a função de IA já recusa a chamada automática deles, e três recusas
--    seguidas fariam a carteira parar sozinha.
-- Volta: 20270128_prontidao_do_piloto_rollback.sql
begin;
create table if not exists public.producao_rodadas (
  carteira_id uuid not null references public.carteiras(id),
  dia date not null,
  modo text not null check (modo in ('simulacao','piloto')),
  empresa_id uuid not null references public.empresas(id),
  rodadas int not null default 1,
  criadas int not null default 0,
  ficaram_fora jsonb not null default '{}'::jsonb,   -- da última rodada do dia
  primeira timestamptz not null default now(),
  ultima timestamptz not null default now(),
  primary key (carteira_id, dia, modo)
);
alter table public.producao_rodadas enable row level security;
revoke all on public.producao_rodadas from public, anon, authenticated;
grant select on public.producao_rodadas to authenticated, service_role;
drop policy if exists producao_rodadas_ler on public.producao_rodadas;
create policy producao_rodadas_ler on public.producao_rodadas for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('public.producao_planejar(uuid)', E'  return jsonb_build_object(''situacao'', ''planejada'',',
     E'  insert into public.producao_rodadas as z (carteira_id, dia, modo, empresa_id, criadas, ficaram_fora)\n  values (p_carteira, (now() at time zone ''America/Sao_Paulo'')::date, a.modo, a.empresa_id, (select coalesce(sum(value::int), 0) from jsonb_each_text(v_criadas)), v_fora)\n  on conflict (carteira_id, dia, modo) do update set rodadas = z.rodadas + 1, criadas = z.criadas + excluded.criadas, ficaram_fora = excluded.ficaram_fora, ultima = now();\n  return jsonb_build_object(''situacao'', ''planejada'','),
    ('public.producao_prontidao(uuid)', E'  select array_agg(distinct lower(split_part(modulo::text',
     E'  select count(*) into v_dias from (select (created_at at time zone ''America/Sao_Paulo'')::date from public.producao_tarefas where carteira_id = p_carteira and modo = ''simulacao''\n    union select dia from public.producao_rodadas where carteira_id = p_carteira and modo = ''simulacao'') q;\n  select array_agg(distinct lower(split_part(modulo::text'),
    ('public.producao_prontidao(uuid)', '(7, ''piloto'', ''nenhum problema grave aberto'', not exists (select 1 from public.operacao_incidentes where carteira_id = p_carteira and encerrado_em is null and gravidade = ''alta''), null)',
     '(7, ''piloto'', ''nenhum problema grave aberto (estoque baixo é avisado, não impede)'', not exists (select 1 from public.operacao_incidentes where carteira_id = p_carteira and encerrado_em is null and gravidade = ''alta'' and tipo <> ''estoque_baixo''), (select string_agg(resumo, ''; '' order by aberto_em) from public.operacao_incidentes where carteira_id = p_carteira and encerrado_em is null and gravidade = ''alta''))'),
    ('app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz)', 'elsif a.politica_ia = ''quando_necessario'' and coalesce(',
     'elsif a.politica_ia = ''quando_necessario'' and split_part(coalesce(e.modulo::text, ''''), ''_'', 1) not in (''M1'',''M5'',''M7'') and coalesce(')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then continue; end if;
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
commit;
