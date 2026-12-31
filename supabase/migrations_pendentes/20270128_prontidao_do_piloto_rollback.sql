-- Desfaz 20270128_prontidao_do_piloto.sql. Recusa se já houver rodada registrada, para não apagar histórico.
begin;
do $$
declare d text; r record;
begin
  if to_regclass('public.producao_rodadas') is not null then
    if exists (select 1 from public.producao_rodadas) then raise exception 'rollback_recusado: há rodada registrada'; end if;
  end if;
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
    if position(r.para in d) > 0 then execute replace(d, r.para, r.de); end if;
  end loop;
end $$;
drop table if exists public.producao_rodadas;
commit;
