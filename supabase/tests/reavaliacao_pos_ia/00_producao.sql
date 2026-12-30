-- Completa a réplica com o que a reavaliação pós-IA usa e que existe em produção (catálogo lido em 30/12/2026, só leitura).
-- Dados fictícios. Nunca aplicar em produção.
create table public.revisoes_humanas_criticidade (id uuid primary key default gen_random_uuid(), empresa_id uuid, event_id uuid references public.events(id), campo text, decisao text check (decisao in ('confirmado','manter_pendente','fora_do_escopo')),
  justificativa text, revisor text, created_at timestamptz default clock_timestamp());
alter table public.m8_acidentes_detalhe add column protocolo_semad text, add column ano int, add column hash_documento text, add column descricao_literal text, add column produto text, add column empresa_citada text, add column data_hora_ocorrencia timestamptz,
  add column score_vinculo numeric, add column score_gravidade numeric, add column status_processamento text, add column empresa_id uuid, add unique (empresa_id, protocolo_semad, ano);
alter table public.api_execucoes add constraint api_execucoes_status_check check (status in ('pendente','sucesso','erro','bloqueado_limite','bloqueado_config','bloqueado_pre_ia','reutilizado'));
create table public.auditoria_correcoes (id bigint generated always as identity primary key, event_id uuid, campo_alterado text, valor_anterior text, valor_novo text, metodo_extracao text, versao_regra text, created_at timestamptz default now());
create table public.m9a_movimentacao_estado (event_id uuid primary key references public.events(id), familia_chave text, estado_editorial text, efeito_operacional text, pendencia_apuracao text, versao_regra_score text);
create table public.checklist_editorial (event_id uuid, pergunta_numero int, resposta text, prioridade text, empresa_id uuid, evidencia_id uuid, observacao text, primary key (event_id, pergunta_numero));
create table public.job_enriquecimento (id uuid primary key default gen_random_uuid(), event_id uuid, hash_entrada text, versao_enriquecedor text, tentativas int, status text, tempo_gasto_segundos int, erro text, empresa_id uuid);
create table if not exists public.eventos_relacionados (event_origem_id uuid, event_relacionado_id uuid, criterio_vinculo text, status_relacao text, confianca numeric, evidencia_id uuid, empresa_id uuid, primary key (event_origem_id, event_relacionado_id, criterio_vinculo));
create unique index uq_event_scores_vigente_familia on public.event_scores (event_id, estagio, (regexp_replace(versao_score, '-[vV][0-9.]+$', ''))) where vigente;
create index idx_event_scores_event_latest on public.event_scores (event_id, vigente desc nulls last, created_at desc nulls last);
-- a trava do PR 68, já em produção: roda antes de cada nota nova
create function app_private.m9a_coerencia_nota_preliminar() returns trigger language plpgsql set search_path = pg_catalog as $fn$
begin
  if new.estagio = 'preliminar' and new.versao_score like 'SCORE-M9A-%' and new.score_relevancia is null
     and new.componentes #>> '{elegibilidade_fila_editorial,selecionavel}' = 'false'
     and new.componentes #>> '{elegibilidade_fila_editorial,motivo}' = 'ato_de_titularidade_sem_impacto_publico_explicito'
     and (coalesce(new.score_normalizado,0)>0 or coalesce(new.score_bruto,0)>0 or new.prioridade::text in ('A','B','C')) then
    new.componentes := new.componentes || jsonb_build_object('correcao_coerencia','M9A-COERENCIA-V1');
    new.score_bruto := 0; new.score_normalizado := 0; new.prioridade := 'D';
  end if;
  return new;
end; $fn$;
create trigger trg_m9a_coerencia_nota_preliminar before insert on public.event_scores for each row execute function app_private.m9a_coerencia_nota_preliminar();
-- como em produção: o editor lê os eventos da própria empresa
create policy s on public.events for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
-- os parâmetros da fila (20261019) entram só com o que fila_decisao_score lê
create table if not exists public.fila_parametros (id int generated always as identity primary key, parametros jsonb, observacao text, vigente boolean default true);
create or replace function public.fila_parametros_vigentes() returns jsonb language sql stable as $$ select coalesce((select parametros from public.fila_parametros where vigente limit 1), '{}'::jsonb) $$;
grant all on all tables in schema public to service_role; grant usage on all sequences in schema public to service_role;
