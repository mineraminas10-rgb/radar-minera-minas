-- PENDENTE: não aplicada. Exige 20270120_prova_licenciamento.sql. Desfaz com 20270131_prova_sugerida_rollback.sql.
--
-- Prova do impacto (RAD-013): a tela passa a chegar preenchida com o que o Radar já guardou, em vez de pedir para copiar tudo de novo.
--   licenciamento_prova_abrir      devolve também `sugestoes`: trechos já guardados, com documento e página, que ninguém marcou ainda. É só
--                                  leitura, calculada quando a pessoa abre o caso: nada é gravado, nada roda em massa e não há IA.
--   licenciamento_prova_registrar  trecho que já é evidência é reaproveitado; só cria evidência nova quando o trecho é novo.
--   licenciamento_prova_retirar    retira a marcação sem invalidar a evidência que veio do coletor.
-- A regra só sugere a situação (comprovado, risco, previsão, autorizado) quando o texto traz um sinal claro e um só. Estudo da empresa nunca
-- vira "comprovado". Sinais em conflito ou negação deixam o campo vazio. Empreendimento, novidade e grau são sempre da pessoa.
-- `previsao` entra na lista de situações. Como risco e autorizado, não pontua: só o comprovado dá nota, e isso não mudou.
begin;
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

alter table public.licenciamento_marcacoes drop constraint if exists licenciamento_marcacoes_ocorrencia_check;
alter table public.licenciamento_marcacoes add constraint licenciamento_marcacoes_ocorrencia_check check (ocorrencia in ('constatado','autorizado','risco','previsao'));

create or replace function app_private.licenciamento_trecho(p text) returns text language sql immutable set search_path = pg_catalog as $f$
  select btrim(regexp_replace(coalesce(p, ''), '\s+', ' ', 'g')) $f$;

-- Lê um trecho por regra fixa. `sinais` são as situações que o texto indica; só com um sinal, e sem negação, há sugestão.
create or replace function app_private.licenciamento_ler_trecho(p_tipo_documento text, p_trecho text) returns jsonb
language plpgsql immutable set search_path = pg_catalog as $f$
declare t text := app_private.licenciamento_normalizar(p_trecho); s text[] := '{}'; k text[] := '{}'; v_estudo boolean := p_tipo_documento in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'); v_nega boolean; v_motivo text;
begin
  v_nega := t ~ '\mnao (se )?(foi|foram|ha|houve|haver|constat|verific|identific|observ|ocorr)|\m(nenhum|nenhuma|inexistencia|ausencia de (impacto|dano|risco))\M';
  if t ~ '\m(constatou-se|constatad[oa]s?|verificou-se|foi verificad[oa]|foram verificad[oa]s|foi autuad[oa]|auto de infracao|sem autorizacao)\M' then s := s || 'constatado'::text; end if;
  if t ~ '\m(fica|ficam) autorizad[oa]s?\M|\mautoriza(-se)? (a|o|as|os)\M' then s := s || 'autorizado'::text; end if;
  if t ~ '\m(riscos?|possibilidade de|passive(l|is) de)\M' then s := s || 'risco'::text; end if;
  if t ~ '\m(sera|serao|havera|devera|deverao|ocorrera|ocorrerao|podera|poderao|previst[oa]s?|estima-se|estimad[oa]s?|prognostico|a ser(em)? (suprimid|implantad|impactad|afetad)[oa]s?)\M' then s := s || 'previsao'::text; end if;
  -- sinal sem impacto no mesmo trecho não diz nada: "verificou-se que a área fica na APA" é localização
  if t !~ '\m(supress(ao|oes)|suprimid[oa]s?|desmatamento|intervenc(ao|oes)|contaminac(ao|oes)|contaminad[oa]s?|poluic(ao|oes)|assoreamento|erosao|degradac(ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimento|rebaixamento|deslizamento|rachaduras?|irregular(es|idades?)?|infrac(ao|oes)|sem autorizacao|evacuacao|desalojad[oa]s?|reassentamento|mortes?|mortandade|demiss(ao|oes)|impactos? (negativ|advers|signific)[a-z]*)\M' then s := '{}'; end if;
  -- "risco" dito no futuro continua sendo risco
  if s @> array['risco','previsao'] then s := array_remove(s, 'previsao'); end if;
  v_motivo := case when cardinality(s) = 0 then 'sem_sinal' when cardinality(s) > 1 then 'sinais_em_conflito' when v_nega then 'negacao' when v_estudo and s[1] in ('constatado','autorizado') then 'estudo_da_empresa' end;
  if t ~ '\m(supress(ao|oes)|suprimid[oa]s?|vegetacao|nascentes?|cursos? d.?agua|corregos?|contaminac(ao|oes)|assoreamento|cavidades?|fauna|flora)\M' then k := k || 'ambiental'::text; end if;
  if t ~ '\m(comunidades?|familias?|moradores?|reassentamento|quilombolas?|evacuacao|desalojad[oa]s?)\M' then k := k || 'social'::text; end if;
  if t ~ '\m(empregos?|demiss(ao|oes)|arrecadacao|producao paralisada)\M' then k := k || 'economico'::text; end if;
  return jsonb_build_object('ocorrencia', case when v_motivo is null then s[1] end, 'sem_sugestao', v_motivo, 'sinais', to_jsonb(s), 'tipo', case when cardinality(k) = 1 then k[1] end,
    'medidas', (select coalesce(jsonb_agg(distinct btrim(m[1])), '[]') from regexp_matches(p_trecho, '((?:R\$ ?)?[0-9][0-9.,]*(?: (?:mil|milhão|milhões|bilhão|bilhões))? ?(?:hectares|hectare|ha|km²|km|m³|m²|toneladas|pessoas|famílias|indivíduos|espécimes)\M|R\$ ?[0-9][0-9.,]*[0-9](?: (?:mil|milhões|milhão|bilhões|bilhão))?)', 'g') m),
    'datas', (select coalesce(jsonb_agg(distinct m[1]), '[]') from regexp_matches(p_trecho, '(?<![0-9/])([0-3][0-9]/[01][0-9]/[12][0-9]{3})(?![0-9])', 'g') m));
end $f$;

create or replace function app_private.licenciamento_sugestoes(p_event uuid) returns jsonb
language sql stable security definer set search_path = pg_catalog, public as $f$
  with v as (
    select distinct on (d.id, app_private.licenciamento_trecho(v.trecho_literal)) v.id, d.id as documento_id, d.tipo, d.created_at as doc_em, v.pagina_secao, v.trecho_literal, v.created_at
      from public.events e join public.evidencias v on v.event_id = e.id and v.empresa_id = e.empresa_id and not coalesce(v.superseded, false)
      join public.documentos d on d.id = v.documento_id and d.event_id = e.id and d.empresa_id = e.empresa_id and not coalesce(d.superseded, false)
     where e.id = p_event and app_private.licenciamento_documento_serve(d.tipo, d.url) and btrim(coalesce(v.pagina_secao, '')) <> '' and length(app_private.licenciamento_trecho(v.trecho_literal)) >= 20
     order by d.id, app_private.licenciamento_trecho(v.trecho_literal), v.created_at, v.id)
  select coalesce(jsonb_agg(jsonb_build_object('evidencia_id', v.id, 'documento_id', v.documento_id, 'pagina', btrim(v.pagina_secao), 'trecho', app_private.licenciamento_trecho(v.trecho_literal),
           'retirada_antes', exists (select 1 from public.licenciamento_marcacoes m where m.evidencia_id = v.id and m.retirada_em is not null), 'leitura', app_private.licenciamento_ler_trecho(v.tipo, v.trecho_literal))
         order by v.doc_em, v.documento_id, v.created_at, v.id), '[]')
    from v where not exists (select 1 from public.licenciamento_marcacoes m join public.evidencias x on x.id = m.evidencia_id
                              where m.event_id = p_event and m.retirada_em is null and m.documento_id = v.documento_id and app_private.licenciamento_trecho(x.trecho_literal) = app_private.licenciamento_trecho(v.trecho_literal)) $f$;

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
    'sugestoes', app_private.licenciamento_sugestoes(p_event_id),
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;

create or replace function public.licenciamento_prova_registrar(p_event_id uuid, p_documento_id uuid, p_pagina text, p_trecho text, p_ocorrencia text, p_do_empreendimento text, p_novidade boolean, p_tipo text, p_grau text)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; d record; v_ev uuid; v_id uuid; v_trecho text := app_private.licenciamento_trecho(p_trecho);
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
   where m.event_id = e.id and m.documento_id = d.id and m.retirada_em is null and app_private.licenciamento_trecho(v.trecho_literal) = v_trecho limit 1;
  if found then
    if exists (select 1 from public.licenciamento_marcacoes where id = v_id and (ocorrencia, do_empreendimento, novidade, tipo, grau) = (p_ocorrencia, p_do_empreendimento, p_novidade, p_tipo, p_grau)) then
      return jsonb_build_object('id', v_id, 'nota', app_private.licenciamento_gravar_nota(e.id)); end if;
    update public.licenciamento_marcacoes set retirada_em = now(), retirada_por = auth.uid() where id = v_id;
  else
    -- trecho que o Radar já guardou deste documento, na mesma página: usa a evidência que existe, sem criar cópia
    select v.id into v_ev from public.evidencias v where v.event_id = e.id and v.documento_id = d.id and not coalesce(v.superseded, false)
       and app_private.licenciamento_trecho(v.trecho_literal) = v_trecho and btrim(v.pagina_secao) = btrim(p_pagina) order by v.created_at, v.id limit 1;
    if v_ev is null then
    insert into public.evidencias (event_id, documento_id, trecho_literal, pagina_secao, campo_sustentado, tipo_afirmacao, metodo_extracao, data_hora_consulta, empresa_id)
    values (e.id, d.id, v_trecho, btrim(p_pagina), 'impacto_licenciamento', (case when d.tipo in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental') then 'alegacao_empresa'
        when d.tipo in ('parecer_tecnico','oficio') then 'entendimento_orgao' when d.tipo in ('folha_de_decisao','certificado_de_licenca') then 'decisao' else 'fato' end)::public.tipo_afirmacao, 'marcacao_humana', now(), e.empresa_id) returning id into v_ev;
    end if;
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
  update public.evidencias set superseded = true where id = m.evidencia_id and metodo_extracao = 'marcacao_humana';   -- a evidência do coletor continua válida
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), m.empresa_id, 'licenciamento_prova_retirar', 'licenciamento_marcacoes', m.id::text, jsonb_build_object('event_id', m.event_id));
  return jsonb_build_object('nota', app_private.licenciamento_gravar_nota(m.event_id));
end $f$;

revoke all on function app_private.licenciamento_trecho(text), app_private.licenciamento_ler_trecho(text, text), app_private.licenciamento_sugestoes(uuid) from public, anon, authenticated;
commit;
