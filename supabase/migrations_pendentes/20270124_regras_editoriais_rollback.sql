-- Desfaz 20270124_regras_editoriais.sql. Recusa se houver registro de apuração; para forçar: select set_config('radar.rollback_confirmado','sim',false).
begin;
do $do$
declare d text; r record;
begin
  if exists (select 1 from public.apuracao_editorial) and coalesce(current_setting('radar.rollback_confirmado', true), '') <> 'sim' then
    raise exception 'rollback_recusado: há registros de apuração. Para só parar a regra, use regras_editoriais_salvar com modo desligada'; end if;
  for r in select * from (values
    ('public.fila_item(uuid)', E'  base := coalesce(prm -> ''textos_motivo'' ->> mot, mot);',
     E'  if app_private.editorial_baixa(p_event_id, cod, mot) then cod := case cod when ''A'' then ''B'' else ''C'' end; mot := ''JA_PUBLICADO_SEM_DIFERENCIAL''; end if;\n  base := coalesce(prm -> ''textos_motivo'' ->> mot, case when mot = ''JA_PUBLICADO_SEM_DIFERENCIAL'' then ''já saiu em outro veículo e não há diferencial comprovado; a nota não muda'' end, mot);'),
    ('public.fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb)', 'p_acao, p_decisao, p_comp)', 'p_acao, p_decisao, p_comp) || (select coalesce(jsonb_agg(x), ''[]''::jsonb) from (select app_private.editorial_pendencia(p_event_id) as x) z where x is not null)')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position('app_private.editorial_' in d) = 0 then continue; end if;
    if position(r.para in d) = 0 then raise exception 'a função % mudou: revise este rollback', r.f; end if;
    execute replace(d, r.para, r.de);
  end loop;
end $do$;
drop function public.apuracao_editorial_abrir(uuid), public.apuracao_editorial_registrar(uuid, text, text, text, date, jsonb, uuid), public.apuracao_editorial_retirar(uuid), public.regras_editoriais_salvar(uuid, text, jsonb, text),
  app_private.editorial_pendencia(uuid), app_private.editorial_baixa(uuid, text, text), app_private.editorial_acesso(uuid), app_private.editorial_regra(uuid),
  app_private.editorial_situacao(uuid, jsonb), app_private.editorial_ineditismo(uuid, jsonb), app_private.editorial_config_erro(jsonb), app_private.editorial_agora();
drop table public.apuracao_editorial, public.regras_editoriais_carteira;
commit;
