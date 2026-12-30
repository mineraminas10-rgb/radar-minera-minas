-- Desfaz 20270103_indicadores_operacao.sql. Recusa se já houver problema registrado.
begin;
do $$ begin
  if to_regclass('public.operacao_incidentes') is not null then
    if exists (select 1 from public.operacao_incidentes) then raise exception 'rollback_recusado: há problema registrado'; end if;
  end if;
end $$;
drop function if exists public.operacao_incidentes_conferir(uuid, int), public.operacao_indicadores(uuid, int), public.producao_prontidao(uuid), app_private.operacao_sinais(uuid, int);
drop table if exists public.operacao_incidentes;
commit;
