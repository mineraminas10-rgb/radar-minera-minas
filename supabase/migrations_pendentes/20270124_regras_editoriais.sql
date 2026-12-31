-- PENDENTE: não aplicada. Desfaz com 20270124_regras_editoriais_rollback.sql.
--
-- Duas regras por carteira, com registro humano e auditoria:
--   exclusividade     separa relevância (a nota, que não muda), ineditismo (o que já saiu e o que temos de próprio) e prioridade
--                     editorial (só baixa um nível quando o fato já saiu e não há diferencial comprovado).
--   situação atual    caso com processo precisa de conferência recente do andamento. Sem ela há pendência de apuração antes de
--                     aprovar o texto. Só os autos ou um documento oficial confirmam; notícia, do órgão ou da imprensa, sinaliza. A nota, o histórico e o status não mudam.
-- Modos: desligada, previa (calcula e mostra, não muda nada) e ligada. Aqui todas nascem em previa. Ligar é ato do master.
-- Aproveita fila_item (ineditismo e prioridade) e fila_bloqueios_por_evento (pendências). Não chama IA e não toca em nota.
begin;
create table if not exists public.regras_editoriais_carteira (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  versao int not null,
  modo text not null check (modo in ('desligada','previa','ligada')),
  config jsonb not null,
  vigente boolean not null default true,
  observacao text,
  criada_por uuid,
  criada_em timestamptz not null default now(),
  unique (carteira_id, versao)
);
create unique index if not exists uq_regras_editoriais_vigente on public.regras_editoriais_carteira (carteira_id) where vigente;
create table if not exists public.apuracao_editorial (
  id uuid primary key default gen_random_uuid(),
  event_id uuid not null references public.events(id),
  empresa_id uuid not null references public.empresas(id),
  tipo text not null check (tipo in ('busca_cobertura','cobertura','diferencial','situacao')),
  descricao text not null check (length(btrim(descricao)) >= 5),
  url text check (url is null or url ~ '^https?://'),
  data_ref date,
  dados jsonb not null default '{}',
  evidencia_id uuid references public.evidencias(id),
  criada_por uuid,
  criada_em timestamptz not null default now(),
  retirada_por uuid,
  retirada_em timestamptz
);
create index if not exists idx_apuracao_editorial_evento on public.apuracao_editorial (event_id, tipo) where retirada_em is null;
alter table public.regras_editoriais_carteira enable row level security;
alter table public.apuracao_editorial enable row level security;
revoke all on public.regras_editoriais_carteira, public.apuracao_editorial from public, anon, authenticated;

create or replace function app_private.editorial_agora() returns timestamptz language sql stable set search_path = pg_catalog as $f$
  select coalesce(nullif(current_setting('radar.agora', true), '')::timestamptz, now()) $f$;   -- gancho de teste, o mesmo de fila_item

create or replace function app_private.editorial_config_erro(c jsonb) returns text language plpgsql immutable set search_path = pg_catalog as $f$
declare x text;
begin
  if c #>> '{exclusividade,sem_diferencial}' is null or c #>> '{exclusividade,sem_diferencial}' not in ('baixar_um_nivel','so_avisar') then return 'exclusividade.sem_diferencial deve ser baixar_um_nivel ou so_avisar'; end if;
  foreach x in array array['exclusividade,busca_vale_dias','situacao,dias','situacao,movimentacao_recente_dias','situacao,prazo_relevante_dias',
                           'situacao,dias_sensivel,CRITICO','situacao,dias_sensivel,ALTA','situacao,dias_sensivel,demais'] loop
    if coalesce(c #>> string_to_array(x, ','), '') !~ '^[1-9][0-9]{0,2}$' then return replace(x, ',', '.') || ' deve ser um número inteiro de dias, de 1 a 999'; end if;
  end loop;
  if greatest((c #>> '{situacao,dias_sensivel,CRITICO}')::int, (c #>> '{situacao,dias_sensivel,ALTA}')::int, (c #>> '{situacao,dias_sensivel,demais}')::int) > (c #>> '{situacao,dias}')::int then
    return 'o prazo do caso sensível não pode ser maior que o prazo normal'; end if;
  return null;
end $f$;

-- Ineditismo: conta veículos independentes, nunca republicação, e olha o que temos de próprio.
create or replace function app_private.editorial_ineditismo(p_event uuid, p_cfg jsonb) returns jsonb
language sql stable security definer set search_path = pg_catalog, public as $f$
  with r as (select a.*, not exists (select 1 from public.evidencias v where v.id = a.evidencia_id and coalesce(v.superseded, false)) as prova_vale
               from public.apuracao_editorial a where a.event_id = p_event and a.retirada_em is null),
  n as (select count(distinct lower(btrim(dados ->> 'veiculo'))) filter (where tipo = 'cobertura' and dados ->> 'natureza' = 'propria') as indep,
               count(*) filter (where tipo = 'cobertura' and dados ->> 'natureza' <> 'propria') as repub,
               count(*) filter (where tipo = 'cobertura') as cob,
               count(*) filter (where tipo = 'diferencial' and prova_vale) as dif,
               max(criada_em) filter (where tipo in ('busca_cobertura','cobertura')) as busca from r)
  select jsonb_build_object('codigo', cod, 'texto', case cod when 'inedito' then 'Inédito: a busca não achou publicação'
           when 'com_diferencial' then 'Já publicado, com diferencial nosso' when 'ja_publicado' then 'Já publicado, sem diferencial comprovado' else 'Cobertura não verificada' end,
         'veiculos_independentes', indep, 'republicacoes', repub, 'diferenciais', dif, 'busca_em', busca)
    from n, lateral (select case when cob > 0 and dif > 0 then 'com_diferencial' when cob > 0 then 'ja_publicado'
           when busca is not null and busca > app_private.editorial_agora() - make_interval(days => (p_cfg #>> '{exclusividade,busca_vale_dias}')::int) then 'inedito' else 'nao_verificado' end as cod) z $f$;

-- Situação atual: vale a última conferência de cada processo registrado; o caso só está em dia quando todas estão.
create or replace function app_private.editorial_situacao(p_event uuid, p_cfg jsonb) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare e record; r record; v_crit text; v_agora timestamptz := app_private.editorial_agora(); v_hoje date := (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date;
  v_dias int; v_vence timestamptz; v_min timestamptz; v_motivo text; v_motivos text[] := '{}'; v_n int := 0; v_mudou boolean := false; v_sem_prova boolean := false; v_prazo_passou boolean := false; v_itens jsonb := '[]'; cod text; s jsonb := p_cfg -> 'situacao';
begin
  select processo into e from public.events where id = p_event;
  for r in select distinct on (lower(btrim(dados ->> 'processo'))) * from public.apuracao_editorial
            where event_id = p_event and tipo = 'situacao' and retirada_em is null order by lower(btrim(dados ->> 'processo')), criada_em desc, id desc loop
    v_n := v_n + 1; v_dias := (s ->> 'dias')::int; v_motivo := null;
    if (r.dados ->> 'provisoria')::boolean then v_motivo := 'decisão provisória';
    elsif r.data_ref >= v_hoje - (s ->> 'movimentacao_recente_dias')::int then v_motivo := 'movimentação recente';
    elsif (r.dados ->> 'prazo')::date between v_hoje and v_hoje + (s ->> 'prazo_relevante_dias')::int then v_motivo := 'prazo próximo'; end if;
    if v_motivo is not null then
      if v_crit is null then v_crit := coalesce(public.fila_decisao_score(p_event) ->> 'criticidade', ''); end if;
      v_dias := (s -> 'dias_sensivel' ->> case when v_crit in ('CRITICO','ALTA') then v_crit else 'demais' end)::int; v_motivos := v_motivos || v_motivo;
    end if;
    v_vence := r.criada_em + make_interval(days => v_dias);
    if (r.dados ->> 'prazo')::date < v_hoje and (r.criada_em at time zone 'America/Sao_Paulo')::date <= (r.dados ->> 'prazo')::date then v_vence := least(v_vence, v_agora); v_prazo_passou := true; end if;
    v_min := least(coalesce(v_min, v_vence), v_vence); v_mudou := v_mudou or (r.dados ->> 'mudou')::boolean;
    v_sem_prova := v_sem_prova or r.dados ->> 'fonte' not in ('autos','documento_oficial') or r.dados ->> 'vigencia' = 'nao_confirmada';
    v_itens := v_itens || jsonb_build_object('id', r.id, 'processo', r.dados ->> 'processo', 'andamento', r.descricao, 'data_andamento', r.data_ref, 'url', r.url, 'prazo', r.dados ->> 'prazo',
      'conferida_em', r.criada_em, 'vale_dias', v_dias, 'vence_em', v_vence, 'motivo_do_prazo', v_motivo, 'fonte', r.dados ->> 'fonte', 'vigencia', r.dados ->> 'vigencia', 'mudou', (r.dados ->> 'mudou')::boolean);
  end loop;
  cod := case when v_n = 0 and coalesce(btrim(e.processo), '') = '' then 'nao_se_aplica' when v_n = 0 then 'sem_conferencia' when v_min <= v_agora then 'vencida' when v_sem_prova then 'nao_confirmada' when v_mudou then 'mudou' else 'em_dia' end;
  return jsonb_build_object('codigo', cod, 'vence_em', v_min, 'motivos', to_jsonb(v_motivos), 'processos', v_itens,
    'pendencia', case cod when 'sem_conferencia' then 'conferir a situação atual do processo' when 'vencida' then case when v_prazo_passou then 'conferir de novo: um prazo do processo já passou' else 'conferir de novo a situação do processo' end
                          when 'nao_confirmada' then 'confirmar a situação no próprio processo: notícia só sinaliza a mudança'
                          when 'mudou' then 'a situação do processo mudou: rever o texto e conferir de novo' end);
end $f$;

create or replace function app_private.editorial_regra(p_event uuid) returns public.regras_editoriais_carteira
language sql stable security definer set search_path = pg_catalog, public as $f$
  select r.* from public.events e join public.regras_editoriais_carteira r on r.carteira_id = e.carteira_id and r.empresa_id = e.empresa_id and r.vigente where e.id = p_event $f$;

-- Os dois ganchos da fila. Só respondem com a regra ligada; em prévia ou desligada a fila segue idêntica.
create or replace function app_private.editorial_pendencia(p_event uuid) returns text
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira := app_private.editorial_regra(p_event);
begin
  if r.modo is distinct from 'ligada' then return null; end if;
  return app_private.editorial_situacao(p_event, r.config) ->> 'pendencia';
end $f$;
create or replace function app_private.editorial_baixa(p_event uuid, p_cod text, p_motivo text) returns boolean
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira;
begin
  if p_cod not in ('A','B') or p_motivo in ('ATUALIZACAO_MATERIAL_CRITICA','ATUALIZACAO_MATERIAL_RELEVANTE','CRITICIDADE_CRITICO') then return false; end if;
  r := app_private.editorial_regra(p_event);
  return coalesce(r.modo = 'ligada' and r.config #>> '{exclusividade,sem_diferencial}' = 'baixar_um_nivel' and app_private.editorial_ineditismo(p_event, r.config) ->> 'codigo' = 'ja_publicado', false);
end $f$;

create or replace function app_private.editorial_acesso(p_event uuid) returns void
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  if auth.uid() is null or not public.fila_pode_editar_evento(p_event) then raise exception 'sem permissão para este caso' using errcode = 'insufficient_privilege'; end if;
end $f$;

create or replace function public.apuracao_editorial_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira; i jsonb; it jsonb; v_cod text; v_mot text; v_sug text;
begin
  perform app_private.editorial_acesso(p_event_id);
  r := app_private.editorial_regra(p_event_id);
  if r.id is null or r.modo = 'desligada' then return jsonb_build_object('modo', 'desligada'); end if;
  i := app_private.editorial_ineditismo(p_event_id, r.config); it := public.fila_item(p_event_id);
  v_cod := it #>> '{prioridade_editorial,codigo}'; v_mot := it #>> '{prioridade_editorial,motivo}'; v_sug := v_cod;
  if r.modo = 'previa' and i ->> 'codigo' = 'ja_publicado' and r.config #>> '{exclusividade,sem_diferencial}' = 'baixar_um_nivel' and v_cod in ('A','B')
     and v_mot not in ('ATUALIZACAO_MATERIAL_CRITICA','ATUALIZACAO_MATERIAL_RELEVANTE','CRITICIDADE_CRITICO') then v_sug := case v_cod when 'A' then 'B' else 'C' end; end if;
  return jsonb_build_object('modo', r.modo, 'versao', r.versao, 'config', r.config, 'relevancia', jsonb_build_object('nota', it #> '{decisao,score_valor}'), 'ineditismo', i,
    'prioridade', jsonb_build_object('atual', v_cod, 'com_a_regra', v_sug), 'situacao', app_private.editorial_situacao(p_event_id, r.config),
    'registros', (select coalesce(jsonb_agg(jsonb_build_object('id', a.id, 'tipo', a.tipo, 'descricao', a.descricao, 'url', a.url, 'data_ref', a.data_ref, 'dados', a.dados, 'evidencia_id', a.evidencia_id, 'criada_em', a.criada_em) order by a.criada_em desc, a.id), '[]')
                    from public.apuracao_editorial a where a.event_id = p_event_id and a.retirada_em is null),
    'evidencias', (select coalesce(jsonb_agg(jsonb_build_object('id', v.id, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 160)) order by v.created_at), '[]')
                     from public.evidencias v where v.event_id = p_event_id and not coalesce(v.superseded, false) and coalesce(v.trecho_literal, '') <> ''));
end $f$;

create or replace function public.apuracao_editorial_registrar(p_event_id uuid, p_tipo text, p_descricao text, p_url text default null, p_data date default null, p_dados jsonb default '{}', p_evidencia_id uuid default null)
returns jsonb language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; d jsonb := '{}'; v_id uuid; v_hoje date := (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date;
begin
  perform app_private.editorial_acesso(p_event_id);
  select id, empresa_id, processo into e from public.events where id = p_event_id;
  if coalesce((app_private.editorial_regra(p_event_id)).modo, 'desligada') = 'desligada' then raise exception 'a carteira deste caso não usa estas regras' using errcode = 'check_violation'; end if;
  if length(btrim(coalesce(p_descricao, ''))) < 5 then raise exception 'descreva o que foi encontrado' using errcode = 'check_violation'; end if;
  if p_tipo = 'busca_cobertura' then null;
  elsif p_tipo = 'cobertura' then
    if coalesce(btrim(p_dados ->> 'veiculo'), '') = '' or coalesce(p_url, '') !~ '^https?://' or p_data is null or coalesce(p_dados ->> 'natureza', '') not in ('propria','republicacao','release') then
      raise exception 'informe veículo, link, data e se a matéria é própria, republicação ou release' using errcode = 'check_violation'; end if;
    d := jsonb_build_object('veiculo', btrim(p_dados ->> 'veiculo'), 'natureza', p_dados ->> 'natureza');
  elsif p_tipo = 'diferencial' then
    if coalesce(p_dados ->> 'classe', '') not in ('informacao_inedita','angulo_proprio','desdobramento','consequencia_relevante') then raise exception 'escolha o tipo de diferencial' using errcode = 'check_violation'; end if;
    if p_evidencia_id is null or not exists (select 1 from public.evidencias v where v.id = p_evidencia_id and v.event_id = e.id and not coalesce(v.superseded, false)) then raise exception 'o diferencial precisa de uma prova deste caso' using errcode = 'check_violation'; end if;
    d := jsonb_build_object('classe', p_dados ->> 'classe');
  elsif p_tipo = 'situacao' then
    if coalesce(btrim(p_dados ->> 'processo'), '') = '' or coalesce(p_url, '') !~ '^https?://' or p_data is null then raise exception 'informe o processo, o link da consulta e a data do último andamento' using errcode = 'check_violation'; end if;
    if coalesce(p_dados ->> 'fonte', '') not in ('autos','documento_oficial','noticia_institucional','imprensa') or coalesce(p_dados ->> 'vigencia', '') not in ('vigente','suspensa','alterada','encerrada','nao_confirmada') then
      raise exception 'informe a fonte consultada e a situação comprovada' using errcode = 'check_violation'; end if;
    d := jsonb_build_object('processo', btrim(p_dados ->> 'processo'), 'fonte', p_dados ->> 'fonte', 'vigencia', p_dados ->> 'vigencia', 'provisoria', coalesce((p_dados ->> 'provisoria')::boolean, false), 'mudou', coalesce((p_dados ->> 'mudou')::boolean, false), 'prazo', (nullif(p_dados ->> 'prazo', ''))::date);
  else raise exception 'tipo de registro desconhecido' using errcode = 'check_violation'; end if;
  if p_data > v_hoje then raise exception 'a data não pode ser futura' using errcode = 'check_violation'; end if;
  insert into public.apuracao_editorial (event_id, empresa_id, tipo, descricao, url, data_ref, dados, evidencia_id, criada_por, criada_em)
  values (e.id, e.empresa_id, p_tipo, btrim(p_descricao), nullif(btrim(p_url), ''), p_data, d, case when p_tipo = 'diferencial' then p_evidencia_id end, auth.uid(), app_private.editorial_agora()) returning id into v_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), e.empresa_id, 'apuracao_editorial_registrar', 'apuracao_editorial', v_id::text, jsonb_build_object('event_id', e.id, 'tipo', p_tipo, 'dados', d));
  return public.apuracao_editorial_abrir(p_event_id);
end $f$;

create or replace function public.apuracao_editorial_retirar(p_id uuid) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare a record;
begin
  select * into a from public.apuracao_editorial where id = p_id and retirada_em is null for update;
  if not found then raise exception 'registro não encontrado ou já retirado' using errcode = 'no_data_found'; end if;
  perform app_private.editorial_acesso(a.event_id);
  update public.apuracao_editorial set retirada_em = app_private.editorial_agora(), retirada_por = auth.uid() where id = p_id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo)
  values (auth.uid(), a.empresa_id, 'apuracao_editorial_retirar', 'apuracao_editorial', a.id::text, jsonb_build_object('event_id', a.event_id, 'tipo', a.tipo));
  return public.apuracao_editorial_abrir(a.event_id);
end $f$;

create or replace function public.regras_editoriais_salvar(p_carteira uuid, p_modo text, p_config jsonb, p_observacao text default null) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare c record; a public.regras_editoriais_carteira; n public.regras_editoriais_carteira; v_erro text := app_private.editorial_config_erro(p_config);
begin
  if not app_private.is_master() then raise exception 'só o master altera estas regras' using errcode = 'insufficient_privilege'; end if;
  if v_erro is not null then raise exception '%', v_erro using errcode = 'check_violation'; end if;
  select id, empresa_id into strict c from public.carteiras where id = p_carteira for update;
  select * into a from public.regras_editoriais_carteira where carteira_id = c.id and vigente;
  update public.regras_editoriais_carteira set vigente = false where id = a.id;
  insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config, observacao, criada_por)
  values (c.empresa_id, c.id, coalesce((select max(versao) from public.regras_editoriais_carteira where carteira_id = c.id), 0) + 1, p_modo, p_config, p_observacao, auth.uid()) returning * into n;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), c.empresa_id, 'regras_editoriais_salvar', 'regras_editoriais_carteira', n.id::text, case when a.id is not null then to_jsonb(a) end, to_jsonb(n));
  return to_jsonb(n);
end $f$;

-- Prévia nas carteiras ativas da Minera Minas e do Poder Minas. Reaplicar não cria outra versão nem mexe no que o master mudou.
insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config, observacao)
select c.empresa_id, c.id, 1, 'previa', '{"exclusividade": {"sem_diferencial": "baixar_um_nivel", "busca_vale_dias": 7},
  "situacao": {"dias": 7, "movimentacao_recente_dias": 15, "prazo_relevante_dias": 30, "dias_sensivel": {"CRITICO": 1, "ALTA": 2, "demais": 3}}}'::jsonb, 'EDITORIAL_V1: prévia para homologação'
  from public.carteiras c where c.ativa and c.empresa_id in ('4a8f5089-7662-4b38-a07b-907b76428a88', 'c1206378-5d2e-4e9a-ac0a-3e1d7f49da83') and not exists (select 1 from public.regras_editoriais_carteira r where r.carteira_id = c.id);

do $do$
declare d text; r record;
begin
  for r in select * from (values
    ('public.fila_item(uuid)', E'  base := coalesce(prm -> ''textos_motivo'' ->> mot, mot);',
     E'  if app_private.editorial_baixa(p_event_id, cod, mot) then cod := case cod when ''A'' then ''B'' else ''C'' end; mot := ''JA_PUBLICADO_SEM_DIFERENCIAL''; end if;\n  base := coalesce(prm -> ''textos_motivo'' ->> mot, case when mot = ''JA_PUBLICADO_SEM_DIFERENCIAL'' then ''já saiu em outro veículo e não há diferencial comprovado; a nota não muda'' end, mot);'),
    ('public.fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb)', 'p_acao, p_decisao, p_comp)', 'p_acao, p_decisao, p_comp) || (select coalesce(jsonb_agg(x), ''[]''::jsonb) from (select app_private.editorial_pendencia(p_event_id) as x) z where x is not null)')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position('app_private.editorial_' in d) > 0 then continue; end if;   -- já aplicada
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $do$;

revoke all on function app_private.editorial_agora(), app_private.editorial_config_erro(jsonb), app_private.editorial_ineditismo(uuid, jsonb), app_private.editorial_situacao(uuid, jsonb), app_private.editorial_regra(uuid),
  app_private.editorial_acesso(uuid), app_private.editorial_pendencia(uuid), app_private.editorial_baixa(uuid, text, text) from public, anon, authenticated;
grant execute on function app_private.editorial_baixa(uuid, text, text) to authenticated, service_role;   -- fila_item roda com o direito de quem chama
revoke all on function public.apuracao_editorial_abrir(uuid), public.apuracao_editorial_registrar(uuid, text, text, text, date, jsonb, uuid), public.apuracao_editorial_retirar(uuid), public.regras_editoriais_salvar(uuid, text, jsonb, text) from public, anon;
grant execute on function public.apuracao_editorial_abrir(uuid), public.apuracao_editorial_registrar(uuid, text, text, text, date, jsonb, uuid), public.apuracao_editorial_retirar(uuid), public.regras_editoriais_salvar(uuid, text, jsonb, text) to authenticated;
commit;
