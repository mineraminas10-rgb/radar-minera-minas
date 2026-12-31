-- Desfaz 20270131_prova_sugerida.sql: volta as três funções de 20270120. Recusa se já houver marcação que a versão antiga não saberia tratar.
begin;
do $$ begin
  if exists (select 1 from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.ocorrencia = 'previsao' or v.metodo_extracao is distinct from 'marcacao_humana') then
    raise exception 'rollback_recusado: há marcação de previsão ou feita sobre evidência do coletor'; end if;
end $$;
do $do$
declare r record;
begin
  for r in select * from (values
    ('public.licenciamento_prova_abrir(uuid)', array['9d1eddef3f5f31a84fe6bea5f908b0ff','f527f3ba16a8a342fde4d682d86ed511']),
    ('public.licenciamento_prova_registrar(uuid, uuid, text, text, text, text, boolean, text, text)', array['6ee403fc8827843df148512d1662c22c','91e80920aa2e7c21aa1e3711c05d0e00']),
    ('public.licenciamento_prova_retirar(uuid)', array['56bc805951c77f3f78a93cc25cfe3e9d','a898ab1c50d0b1cf0d641b63a79f4b9d'])
  ) x(f, aceitos) loop
    if not md5((select prosrc from pg_proc where oid = r.f::regprocedure)) = any (r.aceitos) then raise exception 'a função % mudou: revise esta migração', r.f; end if;
  end loop;
end $do$;
create or replace function public.licenciamento_prova_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  perform app_private.licenciamento_evento(p_event_id);
  return jsonb_build_object(
    'documentos', (select coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'url', d.url, 'tipo', d.tipo, 'data_documento', d.data_documento) order by array_position(array['parecer_tecnico','relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'], d.tipo) nulls last, d.created_at, d.id), '[]')
      from public.documentos d join public.events e on e.id = d.event_id and e.empresa_id = d.empresa_id where d.event_id = p_event_id and not coalesce(d.superseded, false) and app_private.licenciamento_documento_serve(d.tipo, d.url)),
    'marcacoes', (select coalesce(jsonb_agg(jsonb_build_object('id', m.id, 'documento_id', m.documento_id, 'pagina', v.pagina_secao, 'trecho', v.trecho_literal, 'ocorrencia', m.ocorrencia, 'do_empreendimento', m.do_empreendimento,
        'novidade', m.novidade, 'tipo', m.tipo, 'grau', m.grau, 'marcada_em', m.marcada_em) order by m.marcada_em, m.id), '[]')
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.event_id = p_event_id and m.retirada_em is null),
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;

create or replace function public.licenciamento_prova_registrar(p_event_id uuid, p_documento_id uuid, p_pagina text, p_trecho text, p_ocorrencia text, p_do_empreendimento text, p_novidade boolean, p_tipo text, p_grau text)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; d record; v_ev uuid; v_id uuid; v_trecho text := btrim(regexp_replace(coalesce(p_trecho, ''), '\s+', ' ', 'g'));
begin
  perform app_private.licenciamento_evento(p_event_id);
  select id, empresa_id, status_editorial::text as st into e from public.events where id = p_event_id for update;
  if e.st in ('publicado','pronto_para_publicar','arquivado','descartado') then raise exception 'este caso já tem decisão editorial (%)', e.st using errcode = 'check_violation'; end if;
  select * into d from public.documentos where id = p_documento_id and event_id = e.id and empresa_id = e.empresa_id and not coalesce(superseded, false);
  if not found then raise exception 'o documento não está ligado a este caso' using errcode = 'no_data_found'; end if;
  if not app_private.licenciamento_documento_serve(d.tipo, d.url) then raise exception 'este documento não serve de prova' using errcode = 'check_violation'; end if;
  if btrim(coalesce(p_pagina, '')) = '' or length(v_trecho) < 20 then raise exception 'informe a página e um trecho literal com pelo menos 20 caracteres' using errcode = 'check_violation'; end if;
  if p_ocorrencia is null or p_do_empreendimento is null or p_novidade is null or p_tipo is null or p_grau is null then raise exception 'responda as quatro perguntas' using errcode = 'check_violation'; end if;
  -- o mesmo trecho marcado de novo substitui a resposta anterior, sem somar
  select m.id, m.evidencia_id into v_id, v_ev from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id
   where m.event_id = e.id and m.documento_id = d.id and m.retirada_em is null and v.trecho_literal = v_trecho limit 1;
  if found then
    if exists (select 1 from public.licenciamento_marcacoes where id = v_id and (ocorrencia, do_empreendimento, novidade, tipo, grau) = (p_ocorrencia, p_do_empreendimento, p_novidade, p_tipo, p_grau)) then
      return jsonb_build_object('id', v_id, 'nota', app_private.licenciamento_gravar_nota(e.id)); end if;
    update public.licenciamento_marcacoes set retirada_em = now(), retirada_por = auth.uid() where id = v_id;
  else
    insert into public.evidencias (event_id, documento_id, trecho_literal, pagina_secao, campo_sustentado, tipo_afirmacao, metodo_extracao, data_hora_consulta, empresa_id)
    values (e.id, d.id, v_trecho, btrim(p_pagina), 'impacto_licenciamento', (case when d.tipo in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental') then 'alegacao_empresa'
        when d.tipo in ('parecer_tecnico','oficio') then 'entendimento_orgao' when d.tipo in ('folha_de_decisao','certificado_de_licenca') then 'decisao' else 'fato' end)::public.tipo_afirmacao, 'marcacao_humana', now(), e.empresa_id) returning id into v_ev;
  end if;
  insert into public.licenciamento_marcacoes (event_id, empresa_id, documento_id, evidencia_id, ocorrencia, do_empreendimento, novidade, tipo, grau, marcada_por)
  values (e.id, e.empresa_id, d.id, v_ev, p_ocorrencia, p_do_empreendimento, p_novidade, p_tipo, p_grau, auth.uid()) returning id into v_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), e.empresa_id, 'licenciamento_prova_registrar', 'licenciamento_marcacoes', v_id::text, jsonb_build_object('event_id', e.id, 'documento_id', d.id, 'pagina', btrim(p_pagina),
    'ocorrencia', p_ocorrencia, 'do_empreendimento', p_do_empreendimento, 'novidade', p_novidade, 'tipo', p_tipo, 'grau', p_grau));
  return jsonb_build_object('id', v_id, 'nota', app_private.licenciamento_gravar_nota(e.id));
end $f$;

create or replace function public.licenciamento_prova_retirar(p_marcacao_id uuid) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare m record;
begin
  if not app_private.is_master() then raise exception 'só o master retira prova de licenciamento' using errcode = 'insufficient_privilege'; end if;
  update public.licenciamento_marcacoes set retirada_em = now(), retirada_por = auth.uid() where id = p_marcacao_id and retirada_em is null returning * into m;
  if not found then raise exception 'marcação não encontrada ou já retirada' using errcode = 'no_data_found'; end if;
  update public.evidencias set superseded = true where id = m.evidencia_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), m.empresa_id, 'licenciamento_prova_retirar', 'licenciamento_marcacoes', m.id::text, jsonb_build_object('event_id', m.event_id));
  return jsonb_build_object('nota', app_private.licenciamento_gravar_nota(m.event_id));
end $f$;

drop function if exists app_private.licenciamento_sugestoes(uuid), app_private.licenciamento_ler_trecho(text, text), app_private.licenciamento_trecho(text);
alter table public.licenciamento_marcacoes drop constraint if exists licenciamento_marcacoes_ocorrencia_check;
alter table public.licenciamento_marcacoes add constraint licenciamento_marcacoes_ocorrencia_check check (ocorrencia in ('constatado','autorizado','risco'));
commit;
