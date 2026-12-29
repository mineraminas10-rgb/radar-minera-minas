-- Desfaz 20261229_estoque_elegivel.sql. Recusa se já houver ressalva registrada ou critério escolhido por uma pessoa.
begin;
do $$ begin
  if to_regclass('public.evento_ressalvas_estoque') is not null then
    if exists (select 1 from public.evento_ressalvas_estoque) or exists (select 1 from public.carteira_metas where criterios_estoque is not null) then
      raise exception 'rollback_recusado: há ressalvas ou critérios de estoque registrados';
    end if;
  end if;
end $$;
drop function if exists public.evento_ressalva_estoque_registrar(uuid[], text, text, boolean);
drop function if exists public.carteira_estoque_elegivel(uuid);
drop table if exists public.evento_ressalvas_estoque;
alter table public.carteira_metas drop column if exists criterios_estoque;
commit;
