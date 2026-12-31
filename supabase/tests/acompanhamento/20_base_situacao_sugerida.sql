-- Colunas de produção que a sugestão de andamento lê e que faltam nos stubs. Só para teste.
alter table public.events add column situacao_processual text, add column proximo_marco text, add column prazo_relevante text, add column fonte_id uuid;
alter table public.evidencias add column documento_id uuid;
alter table public.documentos add column url text;
create table public.sources (id uuid primary key default gen_random_uuid(), nome text, url_base text not null);
alter table public.evidencias add column if not exists campo_sustentado text, add column if not exists metodo_extracao text, add column if not exists resumo_extraido text;
