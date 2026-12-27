-- Réplica LOCAL DE TESTE das tabelas que as regras usam (colunas, chaves, checks e triggers lidos do catálogo de produção
-- em 26/12/2026, só leitura). Dados fictícios. Nunca aplicar em produção.
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role nologin bypassrls; end if;
end $$;
create schema auth; create schema app_private;
grant usage on schema auth, app_private, public to anon, authenticated, service_role;
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('t.uid', true), '')::uuid $$;
create type public.finalidade_fonte_carteira as enum ('coleta','validacao','ambos');
create type public.modulo_semad as enum ('M1_licenciamento','M2_intervencao','M3_autos_infracao','M4_tacs','M5_audiencias_eia_rima','M6_outorgas','M7_copam_cmi','M8_varredura_final','M9A_anm_movimentacoes','M8_acidentes_ambientais');
create type public.origem_membro_carteira as enum ('regra','manual');
create type public.prioridade_editorial as enum ('A','B','C','D');
create type public.status_editorial as enum ('novo','em_apuracao','pronto_para_publicar','publicado','arquivado','descartado','rascunho','pendente','liberado_para_pre_release');
create type public.tipo_afirmacao as enum ('fato','alegacao_empresa','entendimento_orgao','decisao','inferencia','nao_localizado');
create type public.grau_completude as enum ('Alta','Media','Baixa');

create table public.empresas (id uuid primary key default gen_random_uuid(), nome text not null, slug text unique not null, ativa boolean not null default true, created_at timestamptz default now());
create table public.usuarios_perfil (id uuid primary key, role text not null);
create table public.usuario_empresas (usuario_id uuid, empresa_id uuid);
create function app_private.is_master() returns boolean language sql stable security definer as $$ select exists (select 1 from public.usuarios_perfil where id = auth.uid() and role = 'master') $$;
create function app_private.usuario_tem_acesso_empresa(p uuid) returns boolean language sql stable security definer as $$
  select app_private.is_master() or exists (select 1 from public.usuario_empresas where usuario_id = auth.uid() and empresa_id = p) $$;
create table public.carteiras (id uuid primary key default gen_random_uuid(), nome text not null, descricao text, ativa boolean not null default true, criterio_regra jsonb,
  banda_a_min numeric(5,2) default 80, banda_b_min numeric(5,2) default 60, banda_c_min numeric(5,2) default 35, created_at timestamptz default now(), updated_at timestamptz default now(),
  empresa_id uuid not null references public.empresas(id), unique (id, empresa_id), check (banda_a_min > banda_b_min and banda_b_min > banda_c_min and banda_c_min >= 0));
create table public.sources (id uuid primary key default gen_random_uuid(), nome text not null, url_base text not null, finalidade text, modulo public.modulo_semad, situacao text, metodo_captura text,
  rota_preferencial boolean default true, ativa boolean default true, observacoes text, created_at timestamptz default now(), updated_at timestamptz default now(), empresa_id uuid references public.empresas(id),
  id_fonte text check (id_fonte ~ '^F[0-9]+$'), categoria text, escopo text, url_secundaria text, data_verificacao date, frequencia text, janela_consulta text, prioridade_coleta int check (prioridade_coleta between 1 and 5),
  pode_descobrir boolean default false, pode_enriquecer boolean default false, pode_comprovar boolean default false, usar_na_varredura_inicial boolean default false,
  ultima_coleta timestamptz, ultimo_hash text, ultimo_cursor text, ultima_data_evento date, carteira_id uuid references public.carteiras(id));
create table public.carteira_fontes (carteira_id uuid references public.carteiras(id), source_id uuid references public.sources(id), finalidade public.finalidade_fonte_carteira not null default 'ambos',
  observacao text, adicionado_em timestamptz default now(), empresa_id uuid not null, usar_varredura_inicial boolean not null default true, primary key (carteira_id, source_id));
create table public.carteira_pesos (id uuid primary key default gen_random_uuid(), carteira_id uuid references public.carteiras(id), componente text, peso numeric(6,2) check (peso >= 0), created_at timestamptz default now(),
  updated_at timestamptz default now(), empresa_id uuid, unique (carteira_id, componente));
create table public.regras_evento (id uuid primary key default gen_random_uuid(), nome text not null, fonte_id uuid not null references public.sources(id), tipo_evento text not null, subtipo_evento text,
  versao int not null default 1, ativo boolean not null default true, config_json jsonb not null default '{}', modulo_correspondente public.modulo_semad, observacoes text, created_at timestamptz default now(),
  updated_at timestamptz default now(), carteira_id uuid references public.carteiras(id), constraint regras_evento_fonte_id_tipo_evento_subtipo_evento_versao_key unique (fonte_id, tipo_evento, subtipo_evento, versao));
create table public.execucoes (id uuid primary key default gen_random_uuid(), id_execucao text not null unique, inicio timestamptz not null, fim timestamptz, periodo_coberto daterange, ambiente text, config_manifest_id text,
  versao_coletor text, versao_filtro text, versao_score jsonb, versao_enriquecedor text, preflight_status text, status_final text, totais jsonb, custo_estimado numeric, tempo_total_segundos int, created_at timestamptz default now(),
  empresa_id uuid references public.empresas(id), carteira_id uuid references public.carteiras(id), check (empresa_id is not null and carteira_id is not null));
create table public.events (id uuid primary key default gen_random_uuid(), id_evento text not null, modulo public.modulo_semad, execucao_criacao_id uuid references public.execucoes(id), data_evento date, data_publicacao date, titulo_fato text,
  resumo_factual text, empresa text, cnpj text, municipio text, atividade text, decisao text, modalidade text, classe text, processo text, tipo_evento text, status_editorial public.status_editorial not null default 'novo',
  revisao_humana text not null default 'Pendente', justificativa_editorial text, sinal_cruzamento boolean, hipotese_editorial text, potencial_exclusividade int, grau_completude public.grau_completude, status_enriquecimento text,
  pontos_apurar text, fontes_procurar text, lacunas_criticas text, contraditorio_disponivel text, url_oficial text, fonte_id uuid references public.sources(id), hash_versao text, ultima_checagem timestamptz, pre_release text,
  palavras_chave text, efeito_pratico text, situacao_processual text, proximo_marco text, prazo_relevante text, impacto_dimensionado text, campos_nao_informados text[], campos_nao_aplicaveis text[], origem_planilha_row int,
  created_at timestamptz default now(), updated_at timestamptz default now(), empresa_id uuid not null references public.empresas(id), regra_evento_id uuid references public.regras_evento(id), regra_evento_versao int,
  estado_processual text, empreendimento text, estrutura text, instrumento text, carteira_id uuid references public.carteiras(id), unique (empresa_id, id_evento));
create table public.event_scores (id uuid primary key default gen_random_uuid(), event_id uuid not null references public.events(id), score_bruto numeric(6,2), versao_score text not null, score_normalizado numeric, componentes jsonb,
  score_relevancia int check (score_relevancia between 0 and 100), prioridade public.prioridade_editorial, justificativa_score text, vigente boolean default true, created_at timestamptz default now(), empresa_id uuid not null,
  regra_evento_id uuid references public.regras_evento(id), regra_evento_versao int, gatilhos_aplicados jsonb, redutores_aplicados jsonb, piso_aplicado numeric(6,2), teto_aplicado numeric(6,2),
  estagio text not null default 'final' check (estagio in ('preliminar','final')), confianca_evidencial text);
create table public.documentos (id uuid primary key default gen_random_uuid(), event_id uuid references public.events(id), url text not null, hash_documento text not null, versao int default 1, tipo text, orgao text, data_documento date,
  paginas_ocr int, tamanho_paginas int, status text default 'pendente', superseded boolean default false, created_at timestamptz default now(), empresa_id uuid not null, unique (empresa_id, url, hash_documento));
create table public.evidencias (id uuid primary key default gen_random_uuid(), event_id uuid references public.events(id), documento_id uuid references public.documentos(id), trecho_literal text not null, resumo_extraido text, pagina_secao text,
  tipo_afirmacao public.tipo_afirmacao default 'fato', metodo_extracao text, confianca numeric(3,2), data_hora_consulta timestamptz, hash_evidencia text, superseded boolean default false, created_at timestamptz default clock_timestamp(),
  empresa_id uuid not null, campo_sustentado text);
create table public.timeline_processual (id uuid primary key default gen_random_uuid(), event_id uuid not null references public.events(id), tipo_marco text not null, data_marco date, data_publicacao date, source_id uuid, url_documento text,
  evidencia_id uuid, trecho_literal text, hash_versao text, confianca numeric(3,2), created_at timestamptz default now(), empresa_id uuid);
create table public.log_coleta (id uuid primary key default gen_random_uuid(), execucao_id uuid not null references public.execucoes(id), source_id uuid not null references public.sources(id), brutos int, filtrados int, analisados int,
  identicos int, atualizados int, novos int, duplicatas_bloqueadas int, descartados int, erros int, tempo_segundos int, created_at timestamptz default now(), empresa_id uuid,
  constraint chk_analisados_soma check (analisados = coalesce(identicos,0)+coalesce(atualizados,0)+coalesce(novos,0)+coalesce(duplicatas_bloqueadas,0)+coalesce(descartados,0)));
create table public.log_busca (id uuid primary key default gen_random_uuid(), execucao_id uuid not null references public.execucoes(id), source_id uuid, url_requisitada text not null, parametros jsonb, data_hora timestamptz, codigo_http int,
  url_final text, hash_conteudo text, origem_vinculo text, erro text, empresa_id uuid);
create table public.carteira_membros (carteira_id uuid references public.carteiras(id), event_id uuid references public.events(id), origem public.origem_membro_carteira not null default 'manual', adicionado_em timestamptz default now(),
  removido_em timestamptz, empresa_id uuid not null, primary key (carteira_id, event_id));
create table public.admin_auditoria (id uuid primary key default gen_random_uuid(), usuario_id uuid, empresa_id uuid, acao text not null, entidade text not null, entidade_id text, valor_anterior jsonb, valor_novo jsonb, ip text, created_at timestamptz default now());

create function app_private.deriva_empresa_da_carteira() returns trigger language plpgsql security definer set search_path to 'public','pg_catalog' as $$
declare v_emp uuid;
begin
  select empresa_id into v_emp from public.carteiras where id = new.carteira_id;
  if v_emp is null then raise exception 'carteira_inexistente_ou_sem_empresa' using errcode = '42501'; end if;
  if new.empresa_id is not null and new.empresa_id <> v_emp then raise exception 'empresa_id_diverge_da_carteira' using errcode = '42501'; end if;
  new.empresa_id := v_emp;
  if tg_table_name = 'carteira_membros' then
    if not exists (select 1 from public.events e where e.id = new.event_id and e.empresa_id = v_emp) then raise exception 'evento_de_outra_empresa' using errcode = '42501'; end if;
  elsif tg_table_name = 'carteira_fontes' then
    if not exists (select 1 from public.sources s where s.id = new.source_id and s.empresa_id = v_emp) then raise exception 'fonte_de_outra_empresa' using errcode = '42501'; end if;
  end if;
  return new;
end $$;
create trigger t1 before insert or update on public.carteira_membros for each row execute function app_private.deriva_empresa_da_carteira();
create trigger t1 before insert or update on public.carteira_fontes for each row execute function app_private.deriva_empresa_da_carteira();
create function public.trg_evento_carteira_herda_e_valida() returns trigger language plpgsql set search_path to 'public','pg_catalog' as $$
declare v_carteira_regra uuid; v_empresa_carteira uuid;
begin
  if new.regra_evento_id is null then return new; end if;
  select carteira_id into v_carteira_regra from regras_evento where id = new.regra_evento_id;
  if new.carteira_id is null then new.carteira_id := v_carteira_regra;
  elsif new.carteira_id is distinct from v_carteira_regra then raise exception 'Hierarquia violada: evento % diverge da carteira da regra', new.id_evento; end if;
  select empresa_id into v_empresa_carteira from carteiras where id = new.carteira_id;
  if v_empresa_carteira <> new.empresa_id then raise exception 'Hierarquia violada: carteira de outra empresa'; end if;
  return new;
end $$;
create trigger t1 before insert or update on public.events for each row execute function public.trg_evento_carteira_herda_e_valida();
-- Função como estava em produção em 26/12/2026.
create or replace function public.trg_regra_evento_carteira_herda_e_valida()
returns trigger language plpgsql set search_path to 'public', 'pg_catalog' as $function$
declare
  v_carteira_fonte uuid;
begin
  select carteira_id into v_carteira_fonte from sources where id = new.fonte_id;
  if new.carteira_id is null then
    new.carteira_id := v_carteira_fonte;
    return new;
  end if;
  if v_carteira_fonte is null then
    raise exception
      'regra_evento % não pode ter carteira_id (%) sem que a fonte % '
      'já tenha essa carteira definida em sources.carteira_id — '
      'preencha a fonte primeiro.', new.nome, new.carteira_id, new.fonte_id;
  end if;
  if new.carteira_id is distinct from v_carteira_fonte then
    raise exception
      'Hierarquia violada: regra_evento % tem carteira_id % mas sua fonte % '
      'pertence à carteira % — regra sempre herda a carteira da fonte, '
      'nunca diverge.', new.nome, new.carteira_id, new.fonte_id, v_carteira_fonte;
  end if;
  return new;
end;
$function$;
create trigger trg_regra_evento_carteira before insert or update of carteira_id, fonte_id on public.regras_evento for each row execute function public.trg_regra_evento_carteira_herda_e_valida();
do $$ declare t text; begin
  foreach t in array array['empresas','carteiras','sources','carteira_fontes','carteira_pesos','regras_evento','execucoes','log_coleta','carteira_membros','events','admin_auditoria'] loop
    execute format('alter table public.%I enable row level security', t);
  end loop;
end $$;
grant all on all tables in schema public to anon, authenticated, service_role;
create policy s on public.admin_auditoria for select to authenticated using (app_private.is_master()); -- como em produção: só o master lê
create policy s on public.carteiras for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
create policy s on public.sources for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));

-- Tabelas de produção de texto e de custo, também lidas do catálogo (27/12/2026).
create function auth.role() returns text language sql stable as $$ select coalesce(nullif(current_setting('t.role', true), ''), 'authenticated') $$;
create table public.fila_pre_release_aplicacoes (id bigint generated always as identity primary key, event_id uuid not null, empresa_id uuid, execucao_id uuid not null, usuario_id uuid not null,
  pre_release_anterior text, pre_release_novo text not null, substituiu boolean not null, aplicado_em timestamptz not null default now());
create table public.fila_pre_release_manuales (id uuid primary key default gen_random_uuid(), event_id uuid not null, empresa_id uuid not null, usuario_id uuid not null, pre_release_anterior text,
  pre_release_novo text not null, criado_em timestamptz not null default now());
create table public.api_execucoes (id uuid primary key default gen_random_uuid(), empresa_id uuid not null, event_id uuid, carteira_id uuid, status text not null, custo_estimado_usd numeric, data_inicio timestamptz not null default now());

create schema t; grant usage on schema t to anon, authenticated;
create table t.res (n serial, nome text, ok boolean, detalhe text); grant all on t.res to anon, authenticated; grant usage on sequence t.res_n_seq to anon, authenticated;
create function t.chk(p_nome text, p_ok boolean, p_det text default null) returns void language sql as $$ insert into t.res(nome, ok, detalhe) values (p_nome, coalesce(p_ok,false), p_det) $$;
create function t.falha(p_sql text) returns text language plpgsql as $$ begin execute p_sql; return null; exception when others then return sqlerrm; end $$;

insert into public.empresas (id, nome, slug) values ('a0000000-0000-0000-0000-000000000000','Empresa A','a'), ('b0000000-0000-0000-0000-000000000000','Empresa B','b');
insert into public.carteiras (id, nome, empresa_id) values ('a1000000-0000-0000-0000-000000000000','A1','a0000000-0000-0000-0000-000000000000'),
  ('a2000000-0000-0000-0000-000000000000','A2','a0000000-0000-0000-0000-000000000000'), ('b1000000-0000-0000-0000-000000000000','B1','b0000000-0000-0000-0000-000000000000');
insert into public.sources (id, nome, url_base, empresa_id) values ('af000000-0000-0000-0000-000000000000','Fonte 1','https://dados.exemplo.gov.br/api','a0000000-0000-0000-0000-000000000000'),
  ('af200000-0000-0000-0000-000000000000','Fonte 2','https://dados.exemplo.gov.br/2','a0000000-0000-0000-0000-000000000000');
insert into public.carteira_fontes (carteira_id, source_id) values ('a1000000-0000-0000-0000-000000000000','af000000-0000-0000-0000-000000000000'), ('a1000000-0000-0000-0000-000000000000','af200000-0000-0000-0000-000000000000');
insert into public.usuarios_perfil values ('00000000-0000-0000-0000-00000000000a','master'), ('00000000-0000-0000-0000-00000000000b','admin');
insert into public.usuario_empresas values ('00000000-0000-0000-0000-00000000000b','b0000000-0000-0000-0000-000000000000');
