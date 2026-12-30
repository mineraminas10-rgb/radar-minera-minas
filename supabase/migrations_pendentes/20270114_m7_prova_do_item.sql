-- PENDENTE: não aplicada. Exige 20270105_ia_m7_copam.sql. Desfaz com 20270114_m7_prova_do_item_rollback.sql.
--
-- A trava do M7 só abre com prova do item (parecer ou decisão, com página, trecho e data), mas o coletor guarda o PDF sem
-- data nem trecho. Aqui uma pessoa master confere o documento que o coletor já ligou ao evento e registra o que ele prova.
--   m7_documentos_do_item(evento)              documentos oficiais do próprio evento que podem servir de prova
--   m7_prova_do_item_registrar(...)            grava a evidência; o trecho de identificação precisa citar o processo do evento
--   m7_prova_do_item_retirar(evidência)        a evidência fica no histórico, marcada como substituída
-- Não cria documento, não chama IA e não muda texto, nota ou status do evento. Tudo fica em admin_auditoria.
begin;
create or replace function public.m7_documentos_do_item(p_event_id uuid)
returns jsonb language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'url', d.url, 'tipo', d.tipo, 'data_documento', d.data_documento,
      'provas', (select count(*) from public.evidencias v where v.documento_id = d.id and v.event_id = e.id and not coalesce(v.superseded, false)
                  and v.campo_sustentado in ('parecer_item_material','decisao_item_copam'))) order by d.created_at, d.id), '[]'::jsonb)
    from public.events e join public.documentos d on d.event_id = e.id and d.empresa_id = e.empresa_id
   where e.id = p_event_id and e.modulo::text = 'M7_copam_cmi' and app_private.is_master() and not coalesce(d.superseded, false)
     and d.tipo in ('documento_item_pauta','decisao_copam') and d.url like 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/%'
$f$;

create or replace function public.m7_prova_do_item_registrar(p_event_id uuid, p_documento_id uuid, p_campo text, p_data_documento date, p_pagina text, p_trecho text, p_identificacao text)
returns uuid language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare e record; d record; v_id uuid; v_proc text; v_trecho text := btrim(regexp_replace(coalesce(p_trecho, ''), '\s+', ' ', 'g')); v_ident text := btrim(regexp_replace(coalesce(p_identificacao, ''), '\s+', ' ', 'g'));
begin
  if not app_private.is_master() then raise exception 'só o master registra prova do item' using errcode = 'insufficient_privilege'; end if;
  select id, empresa_id, processo, modulo::text as modulo into e from public.events where id = p_event_id;
  if not found or e.modulo <> 'M7_copam_cmi' then raise exception 'evento do Copam/CMI não encontrado' using errcode = 'no_data_found'; end if;
  select * into d from public.documentos where id = p_documento_id and event_id = e.id and empresa_id = e.empresa_id and not coalesce(superseded, false) for update;
  if not found then raise exception 'o documento não está ligado a este evento' using errcode = 'no_data_found'; end if;
  if d.url not like 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/%' then raise exception 'a prova precisa ser um documento publicado pelo Copam' using errcode = 'check_violation'; end if;
  if not ((p_campo = 'parecer_item_material' and d.tipo = 'documento_item_pauta') or (p_campo = 'decisao_item_copam' and d.tipo in ('documento_item_pauta','decisao_copam'))) then
    raise exception 'este documento não serve para esse tipo de prova' using errcode = 'check_violation'; end if;
  if p_data_documento is null or p_data_documento > (now() at time zone 'America/Sao_Paulo')::date then raise exception 'informe a data do documento, até hoje' using errcode = 'check_violation'; end if;
  if d.data_documento is not null and d.data_documento <> p_data_documento then raise exception 'o documento já está com a data %', to_char(d.data_documento, 'DD/MM/YYYY') using errcode = 'check_violation'; end if;
  if btrim(coalesce(p_pagina, '')) = '' or length(v_trecho) < 20 then raise exception 'informe a página e um trecho literal com pelo menos 20 caracteres' using errcode = 'check_violation'; end if;
  -- o documento tem de ser deste processo: parecer de outro item da mesma reunião não prova nada
  -- número inteiro, com ou sem zeros à esquerda; pedaço de outro número (o SEI, por exemplo) não vale
  select string_agg('0*' || coalesce(nullif(ltrim(x, '0'), ''), '0'), '/' order by o) into v_proc from regexp_split_to_table(btrim(coalesce(e.processo, '')), '/') with ordinality q(x, o);
  if btrim(coalesce(e.processo, '')) !~ '^\d+(/\d+)+$' then raise exception 'o evento não tem número de processo para conferir' using errcode = 'check_violation'; end if;
  if v_ident !~ ('(^|[^0-9./-])' || v_proc || '($|[^0-9./-]|[.-]($|\s))') then raise exception 'o trecho de identificação não cita o processo %', e.processo using errcode = 'check_violation'; end if;
  select id into v_id from public.evidencias where event_id = e.id and documento_id = d.id and campo_sustentado = p_campo and trecho_literal = v_trecho and not coalesce(superseded, false);
  if found then return v_id; end if;
  if d.data_documento is null then update public.documentos set data_documento = p_data_documento where id = d.id; end if;
  insert into public.evidencias (event_id, documento_id, trecho_literal, resumo_extraido, pagina_secao, campo_sustentado, tipo_afirmacao, metodo_extracao, empresa_id)
  values (e.id, d.id, v_trecho, 'Identificação no documento: ' || v_ident, btrim(p_pagina), p_campo, 'fato', 'documento_oficial', e.empresa_id) returning id into v_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), e.empresa_id, 'm7_prova_do_item_registrar', 'evidencias', v_id::text, jsonb_build_object('documento_id', d.id, 'data_documento', d.data_documento),
          jsonb_build_object('event_id', e.id, 'campo', p_campo, 'data_documento', p_data_documento, 'pagina', btrim(p_pagina)));
  return v_id;
end $f$;

create or replace function public.m7_prova_do_item_retirar(p_evidencia_id uuid)
returns boolean language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v record;
begin
  if not app_private.is_master() then raise exception 'só o master retira prova do item' using errcode = 'insufficient_privilege'; end if;
  update public.evidencias set superseded = true where id = p_evidencia_id and metodo_extracao = 'documento_oficial' and campo_sustentado in ('parecer_item_material','decisao_item_copam')
     and not coalesce(superseded, false) returning event_id, empresa_id into v;
  if not found then return false; end if;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), v.empresa_id, 'm7_prova_do_item_retirar', 'evidencias', p_evidencia_id::text, jsonb_build_object('event_id', v.event_id));
  return true;
end $f$;
revoke all on function public.m7_documentos_do_item(uuid), public.m7_prova_do_item_registrar(uuid, uuid, text, date, text, text, text), public.m7_prova_do_item_retirar(uuid) from public, anon;
grant execute on function public.m7_documentos_do_item(uuid), public.m7_prova_do_item_registrar(uuid, uuid, text, date, text, text, text), public.m7_prova_do_item_retirar(uuid) to authenticated;
commit;
