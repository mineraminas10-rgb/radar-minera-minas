-- Desfaz 20261231_ia_por_carteira.sql e devolve a função de elegibilidade anterior, a mesma, por renomeação.
-- Antes: volte a função executar-ai e o site para a versão anterior (a V6 não funciona sem a tabela).
-- Recusa se já houver versão 2 ou chamada de IA feita com prompt da carteira: exporte antes.
begin;
do $$ begin
  if exists (select 1 from public.carteira_ia where versao > 1) or exists (select 1 from public.api_execucoes where metadata ? 'prompt_carteira') then
    raise exception 'rollback_recusado: há configuração alterada ou chamada feita com prompt da carteira';
  end if;
end $$;
drop function if exists public.carteira_ia_simular(uuid, text, jsonb, date);
drop function if exists public.carteira_ia_salvar(uuid, text, jsonb, jsonb, text);
do $$ begin
  if to_regprocedure('public.ia_elegibilidade_evento_base(uuid)') is not null then
    drop function public.ia_elegibilidade_evento_para_ia(uuid);
    alter function public.ia_elegibilidade_evento_base(uuid) rename to ia_elegibilidade_evento_para_ia;
  end if;
end $$;
drop function if exists app_private.evento_atualidade(uuid, jsonb, date);
drop table if exists public.carteira_ia;
drop function if exists app_private.carteira_ia_imutavel();
drop function if exists app_private.carteira_ia_erro(jsonb, jsonb);
commit;
