-- PENDENTE: não aplicada. Exige 20261226_regras_por_carteira.sql. Desfaz com 20270120_prova_licenciamento_rollback.sql.
--
-- Licenciamento (M1) e audiências (M5): a tabela da Semad traz classe, município e decisão, nunca o impacto, e por isso a nota
-- fica zero. Aqui uma pessoa master marca no documento oficial o trecho que prova o impacto e responde quatro perguntas de lista
-- fechada. Os pontos saem da regra já ligada ao evento (graus + ajustes de classe e atividade), sempre do mesmo jeito.
--   licenciamento_prova_abrir(evento)          documentos que servem de prova, marcações feitas e a nota que elas dão
--   licenciamento_prova_registrar(...)         grava a marcação e a evidência
--   licenciamento_prova_retirar(marcação)      a marcação fica no histórico, retirada
--   licenciamento_nota_aplicar(evento)         grava a nota (só com a regra homologada); também roda ao registrar e ao retirar
-- Enquanto a regra for rascunho, tudo é prévia: nenhuma nota é gravada. Homologar a regra não liga a coleta dela (isso é `ativo`).
-- Não chama IA, não muda texto nem status do evento e não apaga nota: a anterior fica no histórico. Tudo vai para admin_auditoria.
begin;
create table if not exists public.licenciamento_marcacoes (
  id uuid primary key default gen_random_uuid(),
  event_id uuid not null references public.events(id),
  empresa_id uuid not null references public.empresas(id),
  documento_id uuid not null references public.documentos(id),
  evidencia_id uuid not null references public.evidencias(id),
  ocorrencia text not null check (ocorrencia in ('constatado','autorizado','risco')),
  do_empreendimento text not null check (do_empreendimento in ('sim','nao','nao_sei')),
  novidade boolean not null,
  tipo text not null check (tipo in ('ambiental','social','economico')),
  grau text not null check (grau in ('grave','relevante','moderado')),
  marcada_por uuid,
  marcada_em timestamptz not null default now(),
  retirada_por uuid,
  retirada_em timestamptz
);
create index if not exists idx_licenciamento_marcacoes_evento on public.licenciamento_marcacoes (event_id) where retirada_em is null;
alter table public.licenciamento_marcacoes enable row level security;
revoke all on public.licenciamento_marcacoes from public, anon, authenticated;

-- Mesma normalização e mesmas condições de motor_regras.py (termos e igual). Forma desconhecida é erro, nunca zero em silêncio.
create or replace function app_private.licenciamento_normalizar(p text) returns text language sql immutable set search_path = pg_catalog as $f$
  select btrim(regexp_replace(lower(regexp_replace(normalize(coalesce(p, ''), NFKD), '[\u0300-\u036f]', '', 'g')), '\s+', ' ', 'g')) $f$;

create or replace function app_private.licenciamento_condicao(p_cond jsonb, p_campos jsonb) returns boolean language plpgsql immutable set search_path = pg_catalog as $f$
begin
  if p_cond ? 'termos' and not p_cond ? 'modo' and not p_cond ? 'palavra_inteira' then
    return exists (select 1 from jsonb_array_elements_text(p_cond -> 'campos') c, jsonb_array_elements_text(p_cond -> 'termos') t
                    where strpos(app_private.licenciamento_normalizar(p_campos ->> c), app_private.licenciamento_normalizar(t)) > 0);
  elsif p_cond ? 'igual' then
    return exists (select 1 from jsonb_array_elements_text(p_cond -> 'igual') x
                    where app_private.licenciamento_normalizar(x) = app_private.licenciamento_normalizar(p_campos ->> (p_cond ->> 'campo')));
  end if;
  raise exception 'condição da regra ainda não suportada no licenciamento: %', p_cond using errcode = 'feature_not_supported';
end $f$;

-- A conta, só leitura. Só pontua o que foi constatado, é deste empreendimento e traz novidade; vale o maior grau.
create or replace function app_private.licenciamento_calcular(p_event uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare e record; r record; b record; cfg jsonb; campos jsonb; v_gat jsonb; v_red jsonb; v_ajuste numeric; v_pontos numeric := 0; v_base numeric; v_prior text; v_provas jsonb; v_grau text; v_total int;
begin
  select id, empresa_id, carteira_id, classe, atividade, regra_evento_id, regra_evento_versao into e from public.events where id = p_event;
  select id, versao, config_json, status_homologacao into r from public.regras_evento where id = e.regra_evento_id and versao = e.regra_evento_versao and carteira_id = e.carteira_id;
  if not found or r.config_json #> '{pontuacao,impacto,graus}' is null then return jsonb_build_object('situacao', 'sem_regra', 'pontos', 0); end if;
  cfg := r.config_json -> 'pontuacao';
  if coalesce(jsonb_array_length(cfg -> 'tetos'), 0) + coalesce(jsonb_array_length(cfg -> 'pisos'), 0) > 0 then
    raise exception 'regra com teto ou piso ainda não é calculada no licenciamento' using errcode = 'feature_not_supported'; end if;
  select banda_a_min as a, banda_b_min as b, banda_c_min as c into b from public.carteiras where id = e.carteira_id and empresa_id = e.empresa_id;
  campos := jsonb_build_object('classe', e.classe, 'atividade', e.atividade);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_gat from jsonb_array_elements(coalesce(cfg -> 'gatilhos', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_red from jsonb_array_elements(coalesce(cfg -> 'redutores', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce((cfg ->> 'base')::numeric, 0) + coalesce(sum(value::numeric), 0) into v_ajuste from (select value from jsonb_each_text(v_gat) union all select value from jsonb_each_text(v_red)) z;
  v_ajuste := least((cfg #>> '{impacto,ajuste_maximo}')::numeric, v_ajuste);
  select count(*), coalesce(jsonb_agg(jsonb_build_object('marcacao', m.id, 'tipo', m.tipo, 'grau', m.grau, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 300)) order by m.marcada_em, m.id), '[]'),
         max((cfg #>> array['impacto','graus',m.grau])::numeric), (array_agg(m.grau order by (cfg #>> array['impacto','graus',m.grau])::numeric desc, m.marcada_em))[1]
    into v_total, v_provas, v_base, v_grau
    from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id and not coalesce(v.superseded, false)
    join public.documentos d on d.id = m.documento_id and not coalesce(d.superseded, false)
   where m.event_id = e.id and m.retirada_em is null and m.ocorrencia = 'constatado' and m.do_empreendimento = 'sim' and m.novidade;
  if v_total > 0 then v_pontos := greatest(0, least(100, v_base + v_ajuste)); end if;
  v_prior := case when v_pontos >= b.a then 'A' when v_pontos >= b.b then 'B' when v_pontos >= b.c then 'C' else 'D' end;
  return jsonb_build_object('situacao', case when v_total > 0 then 'comprovado' else 'a_apurar' end, 'pontos', v_pontos, 'prioridade', v_prior, 'grau', v_grau, 'pontos_do_grau', coalesce(v_base, 0),
    'ajuste', case when v_total > 0 then v_ajuste else 0 end, 'gatilhos', v_gat, 'redutores', v_red, 'provas', v_provas, 'regra_homologada', r.status_homologacao = 'homologada',
    'regra_id', r.id, 'regra_versao', r.versao, 'versao_score', 'PROVA-' || (r.config_json ->> 'chave') || '-v' || r.versao,
    'na_fila', coalesce((r.config_json #> '{encaminhamento,prioridades_fila}') ? v_prior, false), 'ia', r.config_json #>> '{encaminhamento,ia}');
end $f$;

-- Grava a nota quando pode. Devolve a conta com `gravada` e, se não gravou, o motivo.
create or replace function app_private.licenciamento_gravar_nota(p_event uuid) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; n jsonb; s record; v_id uuid; v_comp jsonb;
begin
  select id, empresa_id, status_editorial::text as st into e from public.events where id = p_event for update;
  n := app_private.licenciamento_calcular(p_event);
  if n ->> 'situacao' = 'sem_regra' then return n || '{"gravada": false, "motivo": "o evento não está ligado a uma regra que pontua por impacto"}'; end if;
  if not (n ->> 'regra_homologada')::boolean then return n || '{"gravada": false, "motivo": "prévia: a regra desta carteira ainda não foi homologada"}'; end if;
  if e.st in ('publicado','pronto_para_publicar','arquivado','descartado') then return n || '{"gravada": false, "motivo": "decisão editorial preservada"}'; end if;
  if exists (select 1 from public.event_scores where event_id = e.id and vigente and score_relevancia is not null) then return n || '{"gravada": false, "motivo": "nota dada por uma pessoa preservada"}'; end if;
  select id, score_normalizado, prioridade::text as prioridade, versao_score, componentes into s from public.event_scores where event_id = e.id and vigente order by created_at desc, id desc limit 1;
  if n ->> 'situacao' <> 'comprovado' and s.id is null then return n || '{"gravada": false, "motivo": "nenhuma marcação comprova impacto: segue sem nota"}'; end if;
  if n ->> 'situacao' <> 'comprovado' and s.versao_score not like 'PROVA-%' then return n || '{"gravada": false, "motivo": "nenhuma marcação comprova impacto: a nota atual fica"}'; end if;
  v_comp := jsonb_build_object('origem', 'marcacao_humana', 'base', 0, 'gatilhos', n -> 'gatilhos', 'redutores', n -> 'redutores', 'tetos', '{}'::jsonb, 'pisos', '{}'::jsonb,
    'impacto', jsonb_build_object('resultado', n ->> 'situacao', 'grau', n -> 'grau', 'pontos', n -> 'pontos_do_grau', 'provas', n -> 'provas'),
    'evidencia_suficiente', n ->> 'situacao' = 'comprovado', 'provisoria', false,
    'elegibilidade_fila_editorial', jsonb_build_object('selecionavel', n -> 'na_fila', 'prioridade', n -> 'prioridade', 'ia', n -> 'ia',
      'motivo', case when (n ->> 'na_fila')::boolean then 'prioridade_da_regra_na_fila' when n ->> 'situacao' = 'comprovado' then 'abaixo_das_prioridades_da_fila' else 'comprovar_causa_e_consequencia' end));
  if s.versao_score = n ->> 'versao_score' and s.componentes is not distinct from v_comp then return n || jsonb_build_object('gravada', true, 'nota_id', s.id); end if;
  update public.event_scores set vigente = false where event_id = e.id and vigente;
  insert into public.event_scores (event_id, empresa_id, score_bruto, score_normalizado, versao_score, prioridade, componentes, justificativa_score, vigente, regra_evento_id, regra_evento_versao, estagio, gatilhos_aplicados, redutores_aplicados)
  values (e.id, e.empresa_id, (n ->> 'pontos')::numeric, (n ->> 'pontos')::numeric, n ->> 'versao_score', (n ->> 'prioridade')::public.prioridade_editorial, v_comp,
    'Impacto marcado por uma pessoa no documento oficial; pontos da regra da carteira', true, (n ->> 'regra_id')::uuid, (n ->> 'regra_versao')::int, 'final', n -> 'gatilhos', n -> 'redutores') returning id into v_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), e.empresa_id, 'licenciamento_nota', 'event_scores', v_id::text, case when s.id is not null then jsonb_build_object('nota_id', s.id, 'pontos', s.score_normalizado, 'prioridade', s.prioridade) end,
    jsonb_build_object('event_id', e.id, 'pontos', n -> 'pontos', 'prioridade', n -> 'prioridade', 'versao_score', n -> 'versao_score'));
  return n || jsonb_build_object('gravada', true, 'nota_id', v_id);
end $f$;

create or replace function app_private.licenciamento_evento(p_event uuid) returns void
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  if not app_private.is_master() then raise exception 'só o master marca prova de licenciamento' using errcode = 'insufficient_privilege'; end if;
  if not exists (select 1 from public.events where id = p_event and (modulo::text in ('M1_licenciamento','M5_audiencias_eia_rima')
      or tipo_evento in ('licenca_ambiental_mineracao','licenca_pilha','audiencia_publica_licenciamento'))) then   -- a regra da carteira cria o evento sem módulo
    raise exception 'evento de licenciamento não encontrado' using errcode = 'no_data_found'; end if;
end $f$;

-- Reportagem, página da empresa e a própria listagem da Semad não provam impacto. O estudo vale mesmo fora do site da Semad, porque o edital aponta para ele.
create or replace function app_private.licenciamento_documento_serve(p_tipo text, p_url text) returns boolean language sql immutable set search_path = pg_catalog as $f$
  select case when p_tipo in ('parecer_tecnico','folha_de_decisao','certificado_de_licenca','oficio','outro_documento','publicacao_diario_oficial','edital_audiencia_publica') then p_url like 'https://sistemas.meioambiente.mg.gov.br/licenciamento/%'
              when p_tipo in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental') then p_url like 'https://%'
              when p_tipo = 'noticia_oficial' then p_url ~ '^https://([a-z0-9-]+\.)+(gov|mp|jus|leg)\.br/' else false end $f$;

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

create or replace function public.licenciamento_nota_aplicar(p_event_id uuid) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
begin
  perform app_private.licenciamento_evento(p_event_id);
  return app_private.licenciamento_gravar_nota(p_event_id);
end $f$;

revoke all on function app_private.licenciamento_normalizar(text), app_private.licenciamento_condicao(jsonb, jsonb), app_private.licenciamento_calcular(uuid), app_private.licenciamento_gravar_nota(uuid),
  app_private.licenciamento_evento(uuid), app_private.licenciamento_documento_serve(text, text) from public, anon, authenticated;
revoke all on function public.licenciamento_prova_abrir(uuid), public.licenciamento_prova_registrar(uuid, uuid, text, text, text, text, boolean, text, text), public.licenciamento_prova_retirar(uuid), public.licenciamento_nota_aplicar(uuid) from public, anon;
grant execute on function public.licenciamento_prova_abrir(uuid), public.licenciamento_prova_registrar(uuid, uuid, text, text, text, text, boolean, text, text), public.licenciamento_prova_retirar(uuid), public.licenciamento_nota_aplicar(uuid) to authenticated;
commit;
