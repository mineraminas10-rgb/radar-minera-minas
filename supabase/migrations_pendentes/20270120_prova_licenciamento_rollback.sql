-- Desfaz 20270120_prova_licenciamento.sql. Recusa se já houver marcação: ela é trabalho de uma pessoa e sustenta nota gravada.
begin;
do $$ begin
  if to_regclass('public.licenciamento_marcacoes') is not null then
    if exists (select 1 from public.licenciamento_marcacoes) then raise exception 'rollback_recusado: há marcação de licenciamento registrada'; end if;
  end if;
end $$;
drop function if exists public.licenciamento_nota_aplicar(uuid), public.licenciamento_prova_retirar(uuid), public.licenciamento_prova_registrar(uuid, uuid, text, text, text, text, boolean, text, text), public.licenciamento_prova_abrir(uuid);
drop function if exists app_private.licenciamento_gravar_nota(uuid), app_private.licenciamento_calcular(uuid), app_private.licenciamento_evento(uuid), app_private.licenciamento_documento_serve(text, text), app_private.licenciamento_condicao(jsonb, jsonb), app_private.licenciamento_normalizar(text);
drop table if exists public.licenciamento_marcacoes;
commit;
