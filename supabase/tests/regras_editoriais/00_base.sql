-- Colunas e tabelas de produção que faltam nos stubs da fila. Só para teste.
create table public.empresas (id uuid primary key);
create table public.carteiras (id uuid primary key, nome text, empresa_id uuid not null references public.empresas(id), ativa boolean default true);
insert into public.empresas values ('4a8f5089-7662-4b38-a07b-907b76428a88'), ('c1206378-5d2e-4e9a-ac0a-3e1d7f49da83'), ('00000000-0000-4000-8000-00000000000e');
insert into public.carteiras values ('914bc570-d828-49f2-88c6-8ac116275c8e', '5', '4a8f5089-7662-4b38-a07b-907b76428a88', true), ('00000000-0000-4000-8000-0000000000c2', 'P', 'c1206378-5d2e-4e9a-ac0a-3e1d7f49da83', true),
  ('00000000-0000-4000-8000-0000000000c3', 'inativa', 'c1206378-5d2e-4e9a-ac0a-3e1d7f49da83', false), ('00000000-0000-4000-8000-0000000000c4', 'outra', '00000000-0000-4000-8000-00000000000e', true);
alter table public.events add column id_evento text, add column carteira_id uuid references public.carteiras(id), add column processo text, add column url_oficial text, add column data_evento date, add column data_publicacao date, add column created_at timestamptz default now();
alter table public.event_scores add column created_at timestamptz default now(), add column justificativa_score text;
alter table public.evidencias add column trecho_literal text, add column pagina_secao text, add column superseded boolean, add column created_at timestamptz default now();
create table public.documentos (id uuid primary key default gen_random_uuid(), event_id uuid);
create table public.api_execucoes (id uuid primary key default gen_random_uuid(), event_id uuid, operacao text, status text, data_inicio timestamptz, resposta_texto text);
create table public.admin_auditoria (id bigserial primary key, usuario_id uuid, empresa_id uuid, acao text, entidade text, entidade_id text, valor_anterior jsonb, valor_novo jsonb, criado_em timestamptz default now());
create schema if not exists auth;
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('t.uid', true), '')::uuid $$;
create function app_private.is_master() returns boolean language sql stable as $$ select coalesce(current_setting('t.master', true) = 'sim', false) $$;
create function app_private.usuario_tem_acesso_empresa(p uuid) returns boolean language sql stable as $$ select true $$;
create function public.tem_permissao(p text) returns boolean language sql stable as $$ select true $$;
