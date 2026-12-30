-- Desfaz 20270101_orcamento_ia.sql. Recusa se houver orçamento cadastrado: apagar perderia a decisão e o histórico.
begin;
do $$ begin
  if to_regclass('public.ia_orcamentos') is not null and exists (select 1 from public.ia_orcamentos) then
    raise exception 'rollback_recusado: há orçamento de IA cadastrado. Para só desligar a trava: drop trigger trg_zz_orcamento on public.api_execucoes'; end if;
end $$;
drop trigger if exists trg_zz_orcamento on public.api_execucoes;
drop index if exists public.idx_api_execucoes_criadas;
drop function if exists public.ia_orcamento_salvar(jsonb), public.ia_orcamento_painel(), app_private.ia_orcamento_trava();
drop function if exists app_private.ia_orcamento_recusa(uuid, uuid, text, text, text, numeric, bigint, boolean);
drop function if exists app_private.ia_orcamento_consumo(public.ia_orcamentos, timestamptz);
drop table if exists public.ia_orcamentos;
drop function if exists app_private.ia_orcamento_imutavel();
commit;
