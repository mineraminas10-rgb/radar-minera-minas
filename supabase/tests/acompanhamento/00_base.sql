-- O que a produção já tem e esta migração usa. Só para teste.
update public.carteiras set nome = '5 · Fiscalização e justiça' where nome = '5';
update public.carteiras set nome = '3 · Governo' where nome = 'P';
insert into public.carteiras values ('00000000-0000-4000-8000-0000000000c5', '0 · Descoberta (a triar)', '4a8f5089-7662-4b38-a07b-907b76428a88', true);
create function app_private.texto_simples(t text) returns text language sql immutable parallel safe set search_path to 'pg_catalog' as $f$
  select translate(lower(coalesce(t, '')), 'áàâãäéèêëíìîïóòôõöúùûüç', 'aaaaaeeeeiiiiooooouuuuc') $f$;
create table public.timeline_processual (id uuid primary key default gen_random_uuid(), event_id uuid not null references public.events(id),
  tipo_marco text not null check (tipo_marco in ('requerimento','documento','assinatura','decisao','publicacao','ciencia','recurso','julgamento','inicio_efeitos','vencimento')),
  data_marco date, data_publicacao date, source_id uuid, url_documento text, evidencia_id uuid, trecho_literal text, hash_versao text, confianca numeric(3,2), created_at timestamptz default now(), empresa_id uuid);
create table public.eventos_relacionados (event_origem_id uuid not null references public.events(id), event_relacionado_id uuid not null references public.events(id), criterio_vinculo text not null, status_relacao text, confianca numeric,
  evidencia_id uuid, empresa_id uuid, unique (event_origem_id, event_relacionado_id, criterio_vinculo));
-- o que a reavaliação da nota (20270107) usa; a própria tabela e as funções dela entram em rodar_testes.sh, tiradas da migração
create table public.regras_evento (id uuid primary key default gen_random_uuid(), versao int, carteira_id uuid, ativo boolean, status_homologacao text, config_json jsonb);
alter table public.events add column regra_evento_id uuid, add column regra_evento_versao int;
alter table public.event_scores add column regra_evento_id uuid, add column regra_evento_versao int;
alter table public.evidencias add column empresa_id uuid;
alter table public.carteiras add column banda_a_min numeric default 80, add column banda_b_min numeric default 60, add column banda_c_min numeric default 40;
