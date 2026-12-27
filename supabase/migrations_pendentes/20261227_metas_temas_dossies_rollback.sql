-- Desfaz 20261227_metas_temas_dossies.sql. Não toca em nenhuma tabela que já existia.
-- Recusa se já houver metas ou dossiês gravados: exporte antes (a trilha em admin_auditoria permanece).
begin;
do $$ begin
  if exists (select 1 from public.carteira_metas) or exists (select 1 from public.dossies_enriquecimento)
     or exists (select 1 from public.carteira_temas where situacao = 'ativo') then
    raise exception 'rollback_recusado: há metas, dossiês ou temas ativos. Exporte e apague de propósito antes de desfazer';
  end if;
end $$;
drop function if exists public.carteira_reabastecimento(uuid, integer);
drop function if exists public.carteira_indicadores(uuid, date);
drop function if exists public.carteira_metas_salvar(uuid, jsonb);
drop function if exists app_private.exige_acesso_carteira(uuid);
drop function if exists app_private.evento_no_tema(public.events, public.carteira_temas, jsonb);
drop function if exists app_private.texto_simples(text);
drop table if exists public.dossies_enriquecimento;
drop table if exists public.carteira_metas;
drop table if exists public.carteira_temas;
drop function if exists app_private.audita_config_carteira();
drop function if exists app_private.confere_empresa_da_carteira();
commit;
