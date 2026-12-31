-- PENDENTE: não aplicada. Exige 20270124_regras_editoriais.sql. Desfaz com 20270125_acompanhamento_processos_rollback.sql.
--
-- Acompanhamento contínuo de processos. A regra de situação atual (20270124) diz se a conferência está em dia; aqui fica o que falta:
--   processos_acompanhados  quais processos, de quais órgãos, pertencem ao mesmo dossiê (o evento), e quando foram lidos
--   atos_acompanhados       o que cada marco de timeline_processual é: de que fonte veio, que outro ato atinge e que efeito tem prova
-- Três perguntas separadas: o ato existe? está em vigor? produziu efeito? Imprensa e notícia do órgão só sinalizam: abrem dúvida sobre a
-- vigência e nunca a mudam. Sem conferência em dia, a vigência sai como nao_confirmada, com a última conhecida ao lado.
-- Configuração em regras_editoriais_carteira.config.acompanhamento (versionada). Nasce com ativo=false em todas: nada é sugerido, lido ou
-- gravado. Não chama IA, não muda nota, status ou texto, e só olha o que entrar depois de ligada.
begin;
create table if not exists public.processos_acompanhados (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  event_id uuid not null references public.events(id),              -- o dossiê
  orgao text not null check (btrim(orgao) <> ''),
  processo text not null check (btrim(processo) <> ''),
  chave text not null check (chave <> ''),                           -- só letras e números: compara o mesmo processo escrito de formas diferentes
  leitura text not null default 'manual' check (leitura in ('djen','coletor_existente','manual')),
  consulta_url text check (consulta_url is null or consulta_url ~ '^https?://'),
  estado text not null default 'sugerido' check (estado in ('sugerido','acompanhando','encerrado','recusado')),
  motivos jsonb not null default '[]',
  acompanhar_desde date not null,                                    -- publicação anterior a esta data não entra: histórico não se reprocessa
  lido_em timestamptz,                                               -- última leitura automática que deu certo
  tentado_em timestamptz,
  falha text,
  decidido_por uuid, decidido_em timestamptz, decisao_motivo text,
  criado_em timestamptz not null default now(),
  unique (event_id, chave)
);
create index if not exists idx_processos_acompanhados_chave on public.processos_acompanhados (empresa_id, chave);
create table if not exists public.atos_acompanhados (
  timeline_id uuid primary key references public.timeline_processual(id),
  empresa_id uuid not null references public.empresas(id),
  event_id uuid not null references public.events(id),
  acompanhado_id uuid not null references public.processos_acompanhados(id),
  fonte text not null check (fonte in ('autos','documento_oficial','noticia_institucional','imprensa')),
  relacao text check (relacao in ('suspende','revoga','altera','confirma','recorre')),
  atinge uuid references public.atos_acompanhados(timeline_id),
  provisorio boolean not null default false,
  efeito text, efeito_url text check (efeito_url is null or efeito_url ~ '^https?://'),
  confirmado_por uuid references public.atos_acompanhados(timeline_id),   -- sinal da imprensa que já ganhou documento
  criado_por uuid, criado_em timestamptz not null default now(),
  retirado_por uuid, retirado_em timestamptz, retirado_motivo text,
  check ((relacao is null) = (atinge is null)), check ((efeito is null) = (efeito_url is null)), check (atinge is distinct from timeline_id)
);
create index if not exists idx_atos_acompanhados_evento on public.atos_acompanhados (event_id) where retirado_em is null;
create index if not exists idx_atos_acompanhados_atinge on public.atos_acompanhados (atinge) where retirado_em is null;
alter table public.processos_acompanhados enable row level security;
alter table public.atos_acompanhados enable row level security;
revoke all on public.processos_acompanhados, public.atos_acompanhados from public, anon, authenticated;

create or replace function app_private.acompanhamento_config_erro(a jsonb) returns text language plpgsql immutable set search_path = pg_catalog as $f$
declare x text;
begin
  if a is null then return null; end if;
  if jsonb_typeof(a) <> 'object' or a - array['ativo','iniciar','sinais','nota_minima','leitura_dias','intervalo_dias','instabilidade','rever_sem_movimento_dias'] <> '{}'::jsonb then return 'acompanhamento: chave desconhecida'; end if;
  if jsonb_typeof(a -> 'ativo') is distinct from 'boolean' then return 'acompanhamento.ativo deve ser verdadeiro ou falso'; end if;
  if coalesce(a ->> 'iniciar', '') not in ('sugerir','automatico') then return 'acompanhamento.iniciar deve ser sugerir ou automatico'; end if;
  if jsonb_typeof(a -> 'sinais') is distinct from 'array' or jsonb_array_length(a -> 'sinais') = 0
     or exists (select 1 from jsonb_array_elements(a -> 'sinais') s where jsonb_typeof(s) <> 'string' or length(btrim(s #>> '{}')) < 3) then return 'acompanhamento.sinais deve ser uma lista de termos com 3 letras ou mais'; end if;
  foreach x in array array['nota_minima','leitura_dias','intervalo_dias,nota_a','intervalo_dias,nota_b','intervalo_dias,demais','instabilidade,mudancas','instabilidade,janela_dias','instabilidade,dias','rever_sem_movimento_dias'] loop
    if coalesce(a #>> string_to_array(x, ','), '') !~ '^[1-9][0-9]{0,2}$' then return 'acompanhamento.' || replace(x, ',', '.') || ' deve ser um número inteiro de 1 a 999'; end if;
  end loop;
  return null;
end $f$;
create or replace function app_private.acompanhamento_confere_config() returns trigger language plpgsql set search_path = pg_catalog as $f$
declare v text := app_private.acompanhamento_config_erro(new.config -> 'acompanhamento');
begin
  if v is not null then raise exception '%', v using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_acompanhamento_config on public.regras_editoriais_carteira;
create trigger trg_acompanhamento_config before insert or update of config on public.regras_editoriais_carteira for each row execute function app_private.acompanhamento_confere_config();

create or replace function app_private.acompanhamento_config(p_event uuid) returns jsonb language sql stable security definer set search_path = pg_catalog, public as $f$
  select (app_private.editorial_regra(p_event)).config -> 'acompanhamento' $f$;
create or replace function app_private.processo_chave(t text) returns text language sql immutable set search_path = pg_catalog as $f$
  select upper(regexp_replace(coalesce(t, ''), '[^0-9A-Za-z]', '', 'g')) $f$;

-- Números de processo citados num texto, com o órgão e o modo de ler. O órgão judicial sai do próprio número (padrão do CNJ).
create or replace function app_private.processos_no_texto(p text) returns table (processo text, chave text, orgao text, leitura text)
language sql immutable set search_path = pg_catalog as $f$
  with j as (select distinct m[1] as n from regexp_matches(coalesce(p, ''), '(?<![0-9])([0-9]{7}-[0-9]{2}\.[0-9]{4}\.[0-9]\.[0-9]{2}\.[0-9]{4})(?![0-9])', 'g') m),
  t as (select distinct m[1] as n from regexp_matches(coalesce(p, ''), '(?<![0-9.,/-])(?<!R\$ )(?<!R\$)([0-9]\.[0-9]{3}\.[0-9]{3})(?![0-9.,/-]*[0-9])', 'g') m where app_private.texto_simples(p) ~ 'tribunal de contas|tce'),
  a as (select distinct m[1] as n from regexp_matches(coalesce(p, ''), '(?<![0-9.])([0-9]{3}\.[0-9]{3}/[0-9]{4})(?![0-9])', 'g') m)
  select n, app_private.processo_chave(n), coalesce(s.o, 'Justiça'), case when s.o is null or s.o = 'STF' then 'manual' else 'djen' end
    from j, lateral (select case split_part(n, '.', 3) || '.' || split_part(n, '.', 4) when '8.13' then 'TJMG' when '4.06' then 'TRF6' when '4.01' then 'TRF1' when '5.03' then 'TRT3' when '6.13' then 'TRE-MG'
                                when '3.00' then 'STJ' when '1.00' then 'STF' end as o) s
  union all select n, app_private.processo_chave(n), 'TCE-MG', 'manual' from t
  union all select n, app_private.processo_chave(n), 'ANM', 'coletor_existente' from a $f$;

-- O fato pede acompanhamento? Só leitura: funciona também com a regra desligada, para ensaio.
create or replace function app_private.acompanhamento_avaliar(p_event uuid, p_cfg jsonb) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare e record; v_texto text; v_sinais text[]; v_nota numeric; v_procs jsonb; v_motivos jsonb := '[]';
begin
  select processo, concat_ws(E'\n', processo, titulo_fato, url_oficial) as base into e from public.events where id = p_event;
  if not found or p_cfg is null then return jsonb_build_object('precisa', false, 'motivos', '[]'::jsonb, 'processos', '[]'::jsonb); end if;
  v_texto := concat_ws(E'\n', e.base, (select string_agg(left(v.trecho_literal, 4000), E'\n') from public.evidencias v where v.event_id = p_event and not coalesce(v.superseded, false)));
  select coalesce(array_agg(s order by s), '{}') into v_sinais from jsonb_array_elements_text(p_cfg -> 'sinais') s
   where app_private.texto_simples(v_texto) ~ ('(^|[^a-z0-9])' || regexp_replace(app_private.texto_simples(btrim(s)), '([.*+?^${}()|\[\]\\])', '\\\1', 'g'));
  v_nota := (public.fila_decisao_score(p_event) ->> 'score_valor')::numeric;
  select coalesce(jsonb_agg(jsonb_build_object('processo', x.processo, 'chave', x.chave, 'orgao', x.orgao, 'leitura', x.leitura) order by x.orgao, x.processo), '[]') into v_procs from app_private.processos_no_texto(v_texto) x;
  if cardinality(v_sinais) > 0 then v_motivos := v_motivos || jsonb_build_object('tipo', 'ato_que_pode_mudar', 'termos', to_jsonb(v_sinais)); end if;
  if v_nota >= (p_cfg ->> 'nota_minima')::numeric then v_motivos := v_motivos || jsonb_build_object('tipo', 'relevancia', 'nota', v_nota); end if;
  return jsonb_build_object('precisa', cardinality(v_sinais) > 0 and (v_procs <> '[]' or coalesce(btrim(e.processo), '') <> ''), 'motivos', v_motivos, 'processos', v_procs,
    'pendencia', case when cardinality(v_sinais) > 0 and v_procs = '[]' then case when coalesce(btrim(e.processo), '') = '' then 'localizar o número do processo: há ato que pode mudar, sem processo para acompanhar'
                                                                               else 'identificar o órgão e a consulta do processo' end end);
end $f$;

-- Vigência pela cadeia de atos: um ato cai se outro, com documento e ainda em vigor, o suspende ou revoga. Se este também cair, o primeiro volta.
create or replace function app_private.ato_vigencia(p_ato uuid) returns text
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r record; v text := 'vigente'; w text; v_duvida boolean := false;
begin
  for r in select a.timeline_id, a.relacao, a.fonte, a.confirmado_por from public.atos_acompanhados a
            where a.atinge = p_ato and a.retirado_em is null and a.relacao in ('suspende','revoga','altera') loop
    if r.fonte not in ('autos','documento_oficial') then
      v_duvida := v_duvida or r.confirmado_por is null; continue;
    end if;
    w := app_private.ato_vigencia(r.timeline_id);
    if w = 'a_confirmar' then v_duvida := true;
    elsif w in ('vigente','alterada') then
      v := case when v = 'revogada' or r.relacao = 'revoga' then 'revogada' when v = 'suspensa' or r.relacao = 'suspende' then 'suspensa' else 'alterada' end;
    end if;
  end loop;
  return case when v_duvida then 'a_confirmar' else v end;
end $f$;

-- Quando conferir de novo: o menor entre a regra de situação atual (criticidade, decisão provisória e prazo) e o que é daqui (relevância e instabilidade).
create or replace function app_private.acompanhamento_agenda_evento(p_event uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira := app_private.editorial_regra(p_event); a jsonb := r.config -> 'acompanhamento'; s jsonb; p record; it jsonb; v_nota numeric; prm jsonb; v_mud int; v_dias int; v_mot text; v_quando timestamptz; v_min timestamptz; itens jsonb := '[]'; v_falta int := 0; v_agora timestamptz := app_private.editorial_agora();
begin
  if a is null then return null; end if;
  s := app_private.editorial_situacao(p_event, r.config); prm := public.fila_parametros_vigentes(); v_nota := (public.fila_decisao_score(p_event) ->> 'score_valor')::numeric;
  v_dias := (a #>> array['intervalo_dias', case when v_nota >= coalesce((prm ->> 'score_a')::numeric, 80) then 'nota_a' when v_nota >= coalesce((prm ->> 'score_b')::numeric, 60) then 'nota_b' else 'demais' end])::int;
  v_mot := 'relevância';
  select count(*) into v_mud from public.atos_acompanhados x join public.timeline_processual t on t.id = x.timeline_id
   where x.event_id = p_event and x.retirado_em is null and x.relacao in ('suspende','revoga','altera')
     and t.data_marco >= (v_agora at time zone 'America/Sao_Paulo')::date - (a #>> '{instabilidade,janela_dias}')::int;
  if v_mud >= (a #>> '{instabilidade,mudancas}')::int and (a #>> '{instabilidade,dias}')::int < v_dias then v_dias := (a #>> '{instabilidade,dias}')::int; v_mot := 'situação instável'; end if;
  for p in select * from public.processos_acompanhados where event_id = p_event and estado = 'acompanhando' order by orgao, processo loop
    select x into it from jsonb_array_elements(s -> 'processos') x where app_private.processo_chave(x ->> 'processo') = p.chave order by x ->> 'conferida_em' desc limit 1;
    if it is null then v_quando := v_agora; v_falta := v_falta + 1;
    else v_quando := least((it ->> 'vence_em')::timestamptz, (it ->> 'conferida_em')::timestamptz + make_interval(days => v_dias)); end if;
    v_min := least(coalesce(v_min, v_quando), v_quando);
    itens := itens || jsonb_build_object('id', p.id, 'orgao', p.orgao, 'processo', p.processo, 'consulta_url', p.consulta_url, 'leitura', p.leitura, 'lido_em', p.lido_em, 'falha', p.falha,
      'conferida_em', it ->> 'conferida_em', 'fonte', it ->> 'fonte', 'situacao_comprovada', case when it ->> 'fonte' in ('autos','documento_oficial') then it ->> 'vigencia' else 'nao_confirmada' end,
      'conferir_ate', v_quando, 'motivo', case when it is null then 'nunca conferido' when v_quando = (it ->> 'vence_em')::timestamptz then coalesce(it ->> 'motivo_do_prazo', 'prazo da carteira') else v_mot end,
      'rever_acompanhamento', it is not null and (it ->> 'data_andamento')::date < (v_agora at time zone 'America/Sao_Paulo')::date - (a ->> 'rever_sem_movimento_dias')::int);
  end loop;
  return jsonb_build_object('conferir_ate', v_min, 'mudancas_na_janela', v_mud, 'processos', itens,
    -- em dia só quando todo processo do dossiê tem conferência válida nos autos ou em documento oficial
    'confirmada', itens <> '[]' and v_falta = 0 and v_min > v_agora and s ->> 'codigo' in ('em_dia','mudou'));
end $f$;

create or replace function app_private.acompanhamento_linha(p_event uuid) returns jsonb
language sql stable security definer set search_path = pg_catalog, public as $f$
  with c as (select coalesce((app_private.acompanhamento_agenda_evento(p_event) ->> 'confirmada')::boolean, false) as ok),
  l as (select a.*, t.data_marco, t.tipo_marco, t.trecho_literal, t.url_documento, p.orgao, p.processo, app_private.ato_vigencia(a.timeline_id) as v
          from public.atos_acompanhados a join public.timeline_processual t on t.id = a.timeline_id join public.processos_acompanhados p on p.id = a.acompanhado_id
         where a.event_id = p_event and a.retirado_em is null)
  select coalesce(jsonb_agg(jsonb_build_object('id', timeline_id, 'data', data_marco, 'tipo', tipo_marco, 'orgao', orgao, 'processo', processo, 'texto', trecho_literal, 'url', url_documento, 'fonte', fonte,
      'relacao', relacao, 'atinge', atinge, 'provisorio', provisorio,
      'existencia', case when fonte in ('autos','documento_oficial') then 'comprovada' else 'sinalizada' end,
      'vigencia', case when fonte not in ('autos','documento_oficial') then 'a_confirmar' when v = 'a_confirmar' then v when not c.ok then 'nao_confirmada' else v end,
      'ultima_vigencia_conhecida', case when fonte in ('autos','documento_oficial') and v <> 'a_confirmar' then v end,
      'efeito', case when efeito is not null and fonte in ('autos','documento_oficial') then jsonb_build_object('situacao', 'comprovado', 'texto', efeito, 'url', efeito_url) else jsonb_build_object('situacao', 'sem_prova') end,
      'sinal_aberto', fonte not in ('autos','documento_oficial') and confirmado_por is null) order by data_marco, criado_em), '[]') from l, c $f$;

create or replace function public.acompanhamento_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare a jsonb; l jsonb;
begin
  perform app_private.editorial_acesso(p_event_id);
  a := app_private.acompanhamento_config(p_event_id);
  if a is null then return jsonb_build_object('ativo', false); end if;
  l := app_private.acompanhamento_linha(p_event_id);
  return jsonb_build_object('ativo', a -> 'ativo', 'config', a, 'avaliacao', app_private.acompanhamento_avaliar(p_event_id, a), 'agenda', app_private.acompanhamento_agenda_evento(p_event_id), 'linha_do_tempo', l,
    'sugestoes', (select coalesce(jsonb_agg(to_jsonb(p) - 'empresa_id' order by p.criado_em), '[]') from public.processos_acompanhados p where p.event_id = p_event_id and p.estado = 'sugerido'),
    'pendencias', (select coalesce(jsonb_agg(x), '[]') from (
        select 'confirmar no documento primário: ' || left(y ->> 'texto', 200) as x from jsonb_array_elements(l) y where (y ->> 'sinal_aberto')::boolean
        union all select app_private.acompanhamento_avaliar(p_event_id, a) ->> 'pendencia') z where x is not null));
end $f$;

create or replace function app_private.acompanhamento_exige_ativo(p_event uuid) returns void language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  if not coalesce((app_private.acompanhamento_config(p_event) ->> 'ativo')::boolean, false) or (app_private.editorial_regra(p_event)).modo = 'desligada' then
    raise exception 'o acompanhamento está desligado nesta carteira' using errcode = 'check_violation'; end if;
end $f$;
create or replace function app_private.acompanhamento_audita(p_acao text, p_empresa uuid, p_id uuid, p_valor jsonb) returns void language sql security definer set search_path = pg_catalog, public as $f$
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_novo) values (auth.uid(), p_empresa, p_acao, 'acompanhamento', p_id::text, p_valor) $f$;

create or replace function public.acompanhamento_incluir(p_event_id uuid, p_orgao text, p_processo text, p_consulta_url text default null) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; n record; v_id uuid; v_hoje date := (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date;
begin
  perform app_private.editorial_acesso(p_event_id); perform app_private.acompanhamento_exige_ativo(p_event_id);
  select id, empresa_id into e from public.events where id = p_event_id;
  if app_private.processo_chave(p_processo) !~ '[0-9]{4}' or coalesce(btrim(p_orgao), '') = '' then raise exception 'informe o órgão e o número do processo' using errcode = 'check_violation'; end if;
  select * into n from app_private.processos_no_texto(p_processo) x where x.chave = app_private.processo_chave(p_processo);
  insert into public.processos_acompanhados (empresa_id, event_id, orgao, processo, chave, leitura, consulta_url, estado, motivos, acompanhar_desde, decidido_por, decidido_em)
  values (e.empresa_id, e.id, coalesce(n.orgao, btrim(p_orgao)), btrim(p_processo), app_private.processo_chave(p_processo), coalesce(n.leitura, 'manual'), nullif(btrim(p_consulta_url), ''), 'acompanhando', '[{"tipo":"incluido_por_pessoa"}]', v_hoje, auth.uid(), app_private.editorial_agora())
  on conflict (event_id, chave) do update set estado = 'acompanhando', consulta_url = coalesce(excluded.consulta_url, public.processos_acompanhados.consulta_url), decidido_por = excluded.decidido_por, decidido_em = excluded.decidido_em
  returning id into v_id;
  perform app_private.acompanhamento_audita('acompanhamento_incluir', e.empresa_id, v_id, jsonb_build_object('event_id', e.id, 'processo', btrim(p_processo)));
  return public.acompanhamento_abrir(p_event_id);
end $f$;

create or replace function public.acompanhamento_decidir(p_id uuid, p_estado text, p_motivo text default null) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare p record;
begin
  select * into p from public.processos_acompanhados where id = p_id for update;
  if not found then raise exception 'processo não encontrado' using errcode = 'no_data_found'; end if;
  perform app_private.editorial_acesso(p.event_id); perform app_private.acompanhamento_exige_ativo(p.event_id);
  if p_estado not in ('acompanhando','encerrado','recusado') then raise exception 'escolha acompanhar, encerrar ou recusar' using errcode = 'check_violation'; end if;
  if p_estado <> 'acompanhando' and length(btrim(coalesce(p_motivo, ''))) < 5 then raise exception 'diga por que o acompanhamento para' using errcode = 'check_violation'; end if;
  update public.processos_acompanhados set estado = p_estado, decisao_motivo = nullif(btrim(p_motivo), ''), decidido_por = auth.uid(), decidido_em = app_private.editorial_agora() where id = p_id;
  perform app_private.acompanhamento_audita('acompanhamento_decidir', p.empresa_id, p_id, jsonb_build_object('de', p.estado, 'para', p_estado, 'motivo', p_motivo));
  return public.acompanhamento_abrir(p.event_id);
end $f$;

-- p_ato: {tipo, data, texto, url, fonte, provisorio, relacao, atinge, efeito, efeito_url, confirma_sinal}. Com timeline_id, classifica um marco que o Radar já leu.
create or replace function public.acompanhamento_ato(p_acompanhado uuid, p_ato jsonb) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare p record; v_tl uuid; v_data date; v_alvo record; v_fonte text := p_ato ->> 'fonte'; v_prim boolean := p_ato ->> 'fonte' in ('autos','documento_oficial');
begin
  select * into p from public.processos_acompanhados where id = p_acompanhado;
  if not found then raise exception 'processo não encontrado' using errcode = 'no_data_found'; end if;
  perform app_private.editorial_acesso(p.event_id); perform app_private.acompanhamento_exige_ativo(p.event_id);
  if coalesce(v_fonte, '') not in ('autos','documento_oficial','noticia_institucional','imprensa') then raise exception 'diga de onde veio: autos, documento oficial, notícia do órgão ou imprensa' using errcode = 'check_violation'; end if;
  if p_ato ->> 'efeito' is not null and not v_prim then raise exception 'efeito concreto exige os autos ou um documento oficial' using errcode = 'check_violation'; end if;
  if p_ato ->> 'timeline_id' is not null then
    select id, data_marco into v_tl, v_data from public.timeline_processual where id = (p_ato ->> 'timeline_id')::uuid and event_id = p.event_id;
    if v_tl is null then raise exception 'este marco não é deste dossiê' using errcode = 'check_violation'; end if;
  else
    v_data := (p_ato ->> 'data')::date;
    if v_data is null or v_data > (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date or length(btrim(coalesce(p_ato ->> 'texto', ''))) < 10 or coalesce(p_ato ->> 'url', '') !~ '^https?://' then
      raise exception 'informe a data, o que o documento diz e o link' using errcode = 'check_violation'; end if;
    if coalesce(p_ato ->> 'tipo', '') not in ('documento','decisao','publicacao','ciencia','recurso','julgamento','inicio_efeitos','vencimento') then raise exception 'tipo de ato desconhecido' using errcode = 'check_violation'; end if;
    insert into public.timeline_processual (event_id, tipo_marco, data_marco, trecho_literal, url_documento, empresa_id)
    values (p.event_id, p_ato ->> 'tipo', v_data, left(btrim(p_ato ->> 'texto'), 2000), p_ato ->> 'url', p.empresa_id) returning id into v_tl;
  end if;
  if p_ato ->> 'atinge' is not null then
    select t.data_marco into v_alvo from public.atos_acompanhados a join public.timeline_processual t on t.id = a.timeline_id where a.timeline_id = (p_ato ->> 'atinge')::uuid and a.event_id = p.event_id and a.retirado_em is null;
    if not found or v_alvo.data_marco > v_data then raise exception 'o ato atingido precisa ser deste dossiê e não pode ser posterior' using errcode = 'check_violation'; end if;
  end if;
  insert into public.atos_acompanhados (timeline_id, empresa_id, event_id, acompanhado_id, fonte, relacao, atinge, provisorio, efeito, efeito_url, criado_por, criado_em)
  values (v_tl, p.empresa_id, p.event_id, p.id, v_fonte, p_ato ->> 'relacao', (p_ato ->> 'atinge')::uuid, coalesce((p_ato ->> 'provisorio')::boolean, false), p_ato ->> 'efeito', p_ato ->> 'efeito_url', auth.uid(), app_private.editorial_agora());
  if p_ato ->> 'confirma_sinal' is not null then
    if not v_prim then raise exception 'só os autos ou um documento oficial confirmam um sinal' using errcode = 'check_violation'; end if;
    update public.atos_acompanhados set confirmado_por = v_tl where timeline_id = (p_ato ->> 'confirma_sinal')::uuid and event_id = p.event_id and fonte in ('imprensa','noticia_institucional') and retirado_em is null;
    if not found then raise exception 'sinal não encontrado neste dossiê' using errcode = 'check_violation'; end if;
  end if;
  perform app_private.acompanhamento_audita('acompanhamento_ato', p.empresa_id, v_tl, p_ato);
  return public.acompanhamento_abrir(p.event_id) || jsonb_build_object('ato_id', v_tl);
end $f$;

create or replace function public.acompanhamento_ato_retirar(p_ato uuid, p_motivo text) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare a record;
begin
  select * into a from public.atos_acompanhados where timeline_id = p_ato and retirado_em is null for update;
  if not found then raise exception 'ato não encontrado ou já retirado' using errcode = 'no_data_found'; end if;
  perform app_private.editorial_acesso(a.event_id); perform app_private.acompanhamento_exige_ativo(a.event_id);
  if length(btrim(coalesce(p_motivo, ''))) < 5 then raise exception 'diga por que o ato sai da linha do tempo' using errcode = 'check_violation'; end if;
  if exists (select 1 from public.atos_acompanhados where atinge = p_ato and retirado_em is null) then raise exception 'outro ato depende deste: retire o outro antes' using errcode = 'check_violation'; end if;
  update public.atos_acompanhados set retirado_em = app_private.editorial_agora(), retirado_por = auth.uid(), retirado_motivo = btrim(p_motivo) where timeline_id = p_ato;
  update public.atos_acompanhados set confirmado_por = null where confirmado_por = p_ato;   -- o sinal volta a pedir documento
  perform app_private.acompanhamento_audita('acompanhamento_ato_retirar', a.empresa_id, p_ato, jsonb_build_object('motivo', p_motivo));
  return public.acompanhamento_abrir(a.event_id);
end $f$;

-- Rotina diária (service_role). Só olha evento ou prova que entrou depois de a carteira ligar o acompanhamento.
create or replace function public.acompanhamento_sugerir(p_empresa uuid, p_limite int default 200) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare e record; av jsonb; x jsonb; v_ancora uuid; v_id uuid; n_sug int := 0; n_lig int := 0; n_sem int := 0; n_ev int := 0; v_hoje date := (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date;
begin
  for e in
    with lig as (   -- desde quando o acompanhamento está ligado sem interrupção: a versão mais antiga ligada depois da última desligada
      select r.carteira_id, r.config -> 'acompanhamento' as cfg,
             (select min(z.criada_em) from public.regras_editoriais_carteira z where z.carteira_id = r.carteira_id
               and z.versao > coalesce((select max(y.versao) from public.regras_editoriais_carteira y where y.carteira_id = r.carteira_id and (y.modo = 'desligada' or not coalesce((y.config #>> '{acompanhamento,ativo}')::boolean, false))), 0)) as desde
        from public.regras_editoriais_carteira r where r.empresa_id = p_empresa and r.vigente and r.modo <> 'desligada' and (r.config #>> '{acompanhamento,ativo}')::boolean)
    select ev.id, ev.empresa_id, lig.cfg from public.events ev join lig on lig.carteira_id = ev.carteira_id
     where ev.empresa_id = p_empresa and ev.status_editorial::text not in ('arquivado','descartado')
       and (ev.created_at >= lig.desde or exists (select 1 from public.evidencias v where v.event_id = ev.id and v.created_at >= lig.desde))
     order by ev.created_at desc limit p_limite
  loop
    n_ev := n_ev + 1; av := app_private.acompanhamento_avaliar(e.id, e.cfg);
    if av ->> 'pendencia' is not null then n_sem := n_sem + 1; end if;
    for x in select * from jsonb_array_elements(av -> 'processos') loop
      select event_id into v_ancora from public.processos_acompanhados where empresa_id = e.empresa_id and chave = x ->> 'chave' and estado = 'acompanhando' and event_id <> e.id order by criado_em limit 1;
      if v_ancora is not null then      -- já há dossiê deste processo: liga a ele, não abre outro
        insert into public.eventos_relacionados (event_origem_id, event_relacionado_id, criterio_vinculo, status_relacao, empresa_id)
        values (e.id, v_ancora, 'mesmo_processo', 'observado_automatico_requer_revisao', e.empresa_id) on conflict (event_origem_id, event_relacionado_id, criterio_vinculo) do nothing;
        if found then n_lig := n_lig + 1; end if;
      elsif (av ->> 'precisa')::boolean then
        insert into public.processos_acompanhados (empresa_id, event_id, orgao, processo, chave, leitura, estado, motivos, acompanhar_desde)
        values (e.empresa_id, e.id, x ->> 'orgao', x ->> 'processo', x ->> 'chave', x ->> 'leitura', case when e.cfg ->> 'iniciar' = 'automatico' then 'acompanhando' else 'sugerido' end, av -> 'motivos', v_hoje)
        on conflict (event_id, chave) do nothing returning id into v_id;
        if found then n_sug := n_sug + 1; end if;
      end if;
    end loop;
  end loop;
  return jsonb_build_object('eventos', n_ev, 'sugeridos', n_sug, 'ligados_ao_dossie', n_lig, 'sem_numero', n_sem);
end $f$;

create or replace function public.acompanhamento_a_ler(p_empresa uuid) returns jsonb language sql stable security definer set search_path = pg_catalog, public as $f$
  select coalesce(jsonb_agg(jsonb_build_object('id', p.id, 'event_id', p.event_id, 'orgao', p.orgao, 'processo', p.processo, 'chave', p.chave, 'desde', p.acompanhar_desde, 'carteira_id', e.carteira_id) order by p.lido_em nulls first, p.criado_em), '[]')
    from public.processos_acompanhados p join public.events e on e.id = p.event_id
    join public.regras_editoriais_carteira r on r.carteira_id = e.carteira_id and r.vigente and r.modo <> 'desligada' and (r.config #>> '{acompanhamento,ativo}')::boolean
   where p.empresa_id = p_empresa and p.estado = 'acompanhando' and p.leitura = 'djen'
     and (p.lido_em is null or (p.lido_em at time zone 'America/Sao_Paulo')::date <= (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date - (r.config #>> '{acompanhamento,leitura_dias}')::int) $f$;
create or replace function public.acompanhamento_lido(p_id uuid, p_falha text default null) returns void language sql security definer set search_path = pg_catalog, public as $f$
  update public.processos_acompanhados set tentado_em = app_private.editorial_agora(), falha = left(p_falha, 300), lido_em = case when p_falha is null then app_private.editorial_agora() else lido_em end where id = p_id $f$;

-- O que conferir, por carteira: o que venceu primeiro.
create or replace function public.acompanhamento_agenda(p_carteira uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare v_emp uuid;
begin
  select empresa_id into v_emp from public.carteiras where id = p_carteira;
  if v_emp is null or auth.uid() is null or not app_private.usuario_tem_acesso_empresa(v_emp) then raise exception 'carteira não encontrada ou sem acesso' using errcode = 'insufficient_privilege'; end if;
  return (select coalesce(jsonb_agg(jsonb_build_object('event_id', z.id, 'titulo', z.titulo_fato) || z.a order by z.a ->> 'conferir_ate'), '[]') from (
    select e.id, e.titulo_fato, app_private.acompanhamento_agenda_evento(e.id) as a from public.events e
     where e.carteira_id = p_carteira and exists (select 1 from public.processos_acompanhados p where p.event_id = e.id and p.estado = 'acompanhando')) z where z.a is not null);
end $f$;

-- Configuração inicial: uma versão nova por carteira pertinente, com ativo=false. "Descoberta" fica fora: é triagem, e o fato é acompanhado na carteira de destino.
do $do$
declare c record; a public.regras_editoriais_carteira;
begin
  for c in select r.id as regra, r.carteira_id, k.nome, d.sinais, d.nota_a, d.nota_b, d.demais, d.rever from public.regras_editoriais_carteira r join public.carteiras k on k.id = r.carteira_id
             join (values
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'fiscalizacao',   array['liminar','cautelar','suspens','suspend','embarg','interdi','paralis','recurso','agravo','tutela','anula','ação civil','representação'], 1, 2, 5, 180),
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'licenciamento',  array['liminar','cautelar','suspens','suspend','indefer','recurso','anula','audiência pública','condicionante','ação civil','retirado de pauta'], 2, 3, 7, 180),
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'emergencias',    array['liminar','cautelar','suspens','suspend','embarg','interdi','paralis','nível de emergência','evacua','ação civil'], 1, 2, 5, 120),
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'direitos',       array['liminar','cautelar','suspens','suspend','caducidade','nulidade','anula','indefer','recurso','interdi','mandado de segurança'], 2, 4, 7, 240),
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'territorio',     array['liminar','cautelar','suspens','suspend','tombamento','desapropria','consulta prévia','ação civil','recurso','anula'], 2, 4, 7, 240),
      ('4a8f5089-7662-4b38-a07b-907b76428a88'::uuid, 'mercado',        array['liminar','cautelar','suspens','suspend','execução fiscal','recuperação judicial','recurso','anula'], 3, 5, 7, 240),
      ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'::uuid, 'assembleia',     array['liminar','cautelar','suspens','suspend','veto','sobrest','inconstitucional','mandado de segurança','retirado de tramitação','anula'], 2, 3, 7, 180),
      ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'::uuid, 'camara',         array['liminar','cautelar','suspens','suspend','veto','sobrest','inconstitucional','cassação','mandado de segurança','anula'], 2, 3, 7, 180),
      ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'::uuid, 'governo',        array['liminar','cautelar','suspens','suspend','impugna','revoga','anula','rescis','improbidade','tomada de contas','recurso','representação'], 2, 3, 7, 180),
      ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'::uuid, 'prefeitura',     array['liminar','cautelar','suspens','suspend','impugna','revoga','anula','rescis','improbidade','tomada de contas','cassação','recurso','representação'], 2, 3, 7, 180),
      ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'::uuid, 'federal',        array['liminar','cautelar','suspens','suspend','veto','inconstitucional','tomada de contas','anula','recurso','bloqueio'], 2, 3, 7, 180)
    ) d(empresa, nome, sinais, nota_a, nota_b, demais, rever) on d.empresa = r.empresa_id and app_private.texto_simples(k.nome) ~ ('(^|[^a-z])' || d.nome)
   where r.vigente and not exists (select 1 from public.regras_editoriais_carteira z where z.carteira_id = r.carteira_id and z.config ? 'acompanhamento') loop
    select * into strict a from public.regras_editoriais_carteira where id = c.regra for update;
    update public.regras_editoriais_carteira set vigente = false where id = a.id;
    insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config, observacao)
    values (a.empresa_id, a.carteira_id, a.versao + 1, a.modo, a.config || jsonb_build_object('acompanhamento', jsonb_build_object('ativo', false, 'iniciar', 'sugerir', 'sinais', to_jsonb(c.sinais), 'nota_minima', 60, 'leitura_dias', 1,
      'intervalo_dias', jsonb_build_object('nota_a', c.nota_a, 'nota_b', c.nota_b, 'demais', c.demais), 'instabilidade', jsonb_build_object('mudancas', 2, 'janela_dias', 30, 'dias', 1), 'rever_sem_movimento_dias', c.rever)),
      'ACOMPANHAMENTO_V1: desligado, para homologação');
  end loop;
end $do$;

do $do$ declare f text; begin
  foreach f in array array['app_private.acompanhamento_config_erro(jsonb)','app_private.acompanhamento_confere_config()','app_private.acompanhamento_config(uuid)','app_private.processo_chave(text)','app_private.processos_no_texto(text)',
    'app_private.acompanhamento_avaliar(uuid,jsonb)','app_private.ato_vigencia(uuid)','app_private.acompanhamento_agenda_evento(uuid)','app_private.acompanhamento_linha(uuid)','app_private.acompanhamento_exige_ativo(uuid)','app_private.acompanhamento_audita(text,uuid,uuid,jsonb)',
    'public.acompanhamento_abrir(uuid)','public.acompanhamento_incluir(uuid,text,text,text)','public.acompanhamento_decidir(uuid,text,text)','public.acompanhamento_ato(uuid,jsonb)','public.acompanhamento_ato_retirar(uuid,text)','public.acompanhamento_agenda(uuid)',
    'public.acompanhamento_sugerir(uuid,int)','public.acompanhamento_a_ler(uuid)','public.acompanhamento_lido(uuid,text)'] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
  end loop;
end $do$;
grant execute on function public.acompanhamento_abrir(uuid), public.acompanhamento_incluir(uuid, text, text, text), public.acompanhamento_decidir(uuid, text, text), public.acompanhamento_ato(uuid, jsonb), public.acompanhamento_ato_retirar(uuid, text), public.acompanhamento_agenda(uuid) to authenticated;
grant execute on function public.acompanhamento_sugerir(uuid, int), public.acompanhamento_a_ler(uuid), public.acompanhamento_lido(uuid, text) to service_role;
commit;
