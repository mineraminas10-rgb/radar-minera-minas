-- PENDENTE: não aplicada. Exige 20261229_estoque_diversidade.sql. Desfaz com 20261229_estoque_elegivel_rollback.sql.
--
-- Estoque bruto x estoque elegível (RAD-006, RAD-029). Ter texto pronto não basta: pedaço de tabela, fato velho ou sem nota
-- também tem texto. A carteira continua com o total de sempre (bruto) e passa a ver quantas matérias servem hoje e, das
-- outras, por que não servem.
--   evento_ressalvas_estoque              o que uma pessoa apontou como impróprio para o estoque; o evento não é tocado
--   carteira_metas.criterios_estoque      o que a carteira exige (vazio: só ressalva, prova, data e janela da própria carteira)
--       {"janela_dias": 30, "prioridades": ["A","B"], "exigir_nota": true}
--   carteira_estoque_elegivel(carteira)   só leitura: bruto, elegível, motivos, teto por tema, dias de produção e causa da falta
-- Nada é coletado, publicado, enviado à IA, e nenhum evento ou score é alterado.
begin;
alter table public.carteira_metas
  add column if not exists criterios_estoque jsonb constraint carteira_metas_criterios_estoque_check check (criterios_estoque is null or jsonb_typeof(criterios_estoque) = 'object');

create table if not exists public.evento_ressalvas_estoque (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  event_id uuid not null references public.events(id),
  motivo text not null check (motivo in ('fragmento_de_tabela','fato_repetido','fora_do_tema','outro')),
  observacao text,
  registrado_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  retirada_em timestamptz
);
create unique index if not exists evento_ressalvas_estoque_ativa on public.evento_ressalvas_estoque (event_id, motivo) where retirada_em is null;
alter table public.evento_ressalvas_estoque enable row level security;
revoke all on public.evento_ressalvas_estoque from public, anon, authenticated;
drop policy if exists leitura_da_empresa on public.evento_ressalvas_estoque;
create policy leitura_da_empresa on public.evento_ressalvas_estoque for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
grant select on public.evento_ressalvas_estoque to authenticated, service_role;

-- a mesma função de 20261229_estoque_diversidade.sql, que passa a aceitar e herdar os critérios de estoque
create or replace function public.carteira_metas_salvar(p_carteira uuid, p_metas jsonb)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_metas; a public.carteira_metas; v_extra text;
begin
  if not app_private.is_master() then raise exception 'só o master altera metas' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(p_metas) k
   where k not in ('estoque_minimo','producao_diaria','janela_dias','dias_fato_novo','max_participacao_tema','max_participacao_fonte','status_estoque','min_temas_estoque','prioridade_obrigatoria','observacao','criterios_estoque');
  if v_extra is not null then raise exception 'metas desconhecidas: %', v_extra using errcode = 'check_violation'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(case when jsonb_typeof(p_metas -> 'criterios_estoque') = 'object' then p_metas -> 'criterios_estoque' else '{}'::jsonb end) k
   where k not in ('janela_dias','prioridades','exigir_nota');
  if v_extra is not null then raise exception 'critérios de estoque desconhecidos: %', v_extra using errcode = 'check_violation'; end if;
  select * into a from public.carteira_metas where carteira_id = p_carteira and vigente;
  update public.carteira_metas set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_metas (empresa_id, carteira_id, versao, estoque_minimo, producao_diaria, janela_dias, dias_fato_novo,
                                     max_participacao_tema, max_participacao_fonte, status_estoque, min_temas_estoque, prioridade_obrigatoria, observacao, criterios_estoque)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira,
          coalesce((select max(versao) from public.carteira_metas where carteira_id = p_carteira), 0) + 1,
          coalesce((p_metas ->> 'estoque_minimo')::int, a.estoque_minimo, 10), coalesce((p_metas ->> 'producao_diaria')::int, a.producao_diaria, 10),
          coalesce((p_metas ->> 'janela_dias')::int, a.janela_dias, 21), coalesce((p_metas ->> 'dias_fato_novo')::int, a.dias_fato_novo, 7),
          coalesce((p_metas ->> 'max_participacao_tema')::numeric, a.max_participacao_tema, 60),
          coalesce((p_metas ->> 'max_participacao_fonte')::numeric, a.max_participacao_fonte, 70),
          coalesce(case when jsonb_typeof(p_metas -> 'status_estoque') = 'array' then array(select jsonb_array_elements_text(p_metas -> 'status_estoque')) end,
                   a.status_estoque, array['pronto_para_publicar','liberado_para_pre_release']),
          -- vazio é resposta válida: a carteira deixa de exigir. Só a ausência da chave herda da versão anterior.
          case when p_metas ? 'min_temas_estoque' then (p_metas ->> 'min_temas_estoque')::int else a.min_temas_estoque end,
          case when p_metas ? 'prioridade_obrigatoria' then (p_metas ->> 'prioridade_obrigatoria')::int else a.prioridade_obrigatoria end, p_metas ->> 'observacao',
          case when p_metas ? 'criterios_estoque' then nullif(p_metas -> 'criterios_estoque', 'null'::jsonb) else a.criterios_estoque end)
  returning * into v;
  return to_jsonb(v);
end $f$;

create or replace function public.carteira_estoque_elegivel(p_carteira uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  m public.carteira_metas; c jsonb; v_div jsonb; v_regras jsonb; v_janela int; v_teto int; v_prioridades text[]; v_exige_nota boolean; v jsonb;
begin
  select * into m from public.carteira_metas where carteira_id = p_carteira and vigente;
  if not found then
    m.estoque_minimo := 10; m.producao_diaria := 10; m.max_participacao_tema := 60; m.janela_dias := 21;
    m.status_estoque := array['pronto_para_publicar','liberado_para_pre_release'];
  end if;
  c := coalesce(m.criterios_estoque, '{}'::jsonb);
  v_janela := coalesce((c ->> 'janela_dias')::int, m.janela_dias);
  v_prioridades := case when jsonb_typeof(c -> 'prioridades') = 'array' then array(select jsonb_array_elements_text(c -> 'prioridades')) end;
  v_exige_nota := coalesce((c ->> 'exigir_nota')::boolean, v_prioridades is not null);
  v_div := public.carteira_estoque_diversidade(p_carteira);   -- de lá vem a causa da falta de cada tema
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras from public.regras_evento where carteira_id = p_carteira;
  with base as materialized (
    select distinct on (tipo, fato) z.* from (
      select e as linha, e.id, e.id_evento, e.titulo_fato, e.data_evento, e.created_at, e.modulo::text as modulo,
             coalesce(nullif(app_private.texto_simples(e.titulo_fato), ''), e.id::text) || coalesce(e.processo, '') || coalesce(e.data_evento::text, '') as fato,
             case when e.status_editorial::text = any (m.status_estoque) and btrim(coalesce(e.pre_release, '')) <> '' then 'pronta'
                  when e.status_editorial::text in ('novo','em_apuracao','rascunho','pendente') and coalesce(e.revisao_humana, '') not ilike 'dispensad%' then 'candidata' end as tipo
        from public.events e
       where e.empresa_id = v_emp
         and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
    ) z where tipo is not null order by tipo, fato, created_at, id
  ), notas as materialized (
    select b.*, s.prioridade, s.score_normalizado, s.tem from base b
      left join lateral (select prioridade::text as prioridade, score_normalizado, true as tem from public.event_scores
                          where event_id = b.id and vigente order by created_at desc limit 1) s on true
  ), motivos as materialized (
    select n.*, array_remove(array(select 'ressalva:' || r.motivo from public.evento_ressalvas_estoque r where r.event_id = n.id and r.retirada_em is null order by 1) || array[
             case when not exists (select 1 from public.evidencias v where v.event_id = n.id and not coalesce(v.superseded, false)) then 'sem_evidencia' end,
             case when n.data_evento is null then 'sem_data' when n.data_evento < current_date - v_janela then 'fora_da_janela' end,
             case when v_exige_nota and n.tem is null then 'sem_nota' when v_prioridades is not null and not coalesce(n.prioridade = any (v_prioridades), false) then 'abaixo_da_prioridade' end
           ], null) as porque from notas n
  ), tm as materialized (
    select t, coalesce((t).tema_pai_id, (t).id) as principal from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), tema as materialized (  -- cada matéria ocupa a vaga de um tema só: o mais prioritário com que casa
    select n.id, x.principal, x.nome, x.teto from motivos n
      left join lateral (select p.id as principal, p.nome, greatest(1, floor(m.estoque_minimo * coalesce(p.participacao_maxima, m.max_participacao_tema) / 100.0))::int as teto
                           from tm join public.carteira_temas p on p.id = tm.principal
                          where app_private.evento_no_tema(n.linha, tm.t, v_regras) order by p.prioridade, p.nome limit 1) x on true
     where cardinality(n.porque) = 0 or n.tipo = 'pronta'
  ), vaga as materialized (  -- teto do tema: o excedente continua pronto, mas não conta para completar o mínimo
    select n.id, row_number() over (partition by n.tipo, t.principal order by n.prioridade nulls last, n.score_normalizado desc nulls last, n.data_evento desc, n.id) as ordem
      from motivos n join tema t on t.id = n.id where cardinality(n.porque) = 0 and t.principal is not null
  ), final as materialized (
    select n.tipo, n.id, n.id_evento, n.titulo_fato, n.data_evento, n.prioridade, n.modulo, t.principal, t.nome as tema,
           n.porque || case when g.ordem > t.teto then array['acima_do_teto_do_tema'] else '{}'::text[] end as porque
      from motivos n left join tema t on t.id = n.id left join vaga g on g.id = n.id
  ), contas as (
    select count(*) filter (where tipo = 'pronta')::int as bruto, count(*) filter (where tipo = 'pronta' and cardinality(porque) = 0)::int as elegivel,
           count(*) filter (where tipo = 'candidata')::int as cand, count(*) filter (where tipo = 'candidata' and cardinality(porque) = 0)::int as cand_ok,
           count(distinct principal) filter (where tipo = 'pronta' and cardinality(porque) = 0)::int as temas_ok from final
  )
  select jsonb_build_object('carteira_id', p_carteira, 'bruto', k.bruto, 'elegivel', k.elegivel, 'estoque_minimo', m.estoque_minimo, 'faltam', greatest(m.estoque_minimo - k.elegivel, 0),
    'producao_diaria', m.producao_diaria, 'dias_de_producao', round(k.elegivel::numeric / nullif(m.producao_diaria, 0), 1), 'temas_com_materia_elegivel', k.temas_ok,
    'criterios', jsonb_build_object('janela_dias', v_janela, 'prioridades', to_jsonb(v_prioridades), 'exigir_nota', v_exige_nota, 'configurados', m.criterios_estoque is not null),
    'motivos', coalesce((select jsonb_object_agg(q.p, q.n) from (select p, count(*) n from final, unnest(porque) p where tipo = 'pronta' group by p) q), '{}'::jsonb),
    'prontas', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema, 'prioridade', prioridade,
                 'elegivel', cardinality(porque) = 0, 'motivos', to_jsonb(porque)) order by cardinality(porque), data_evento desc nulls last, id_evento) from final where tipo = 'pronta'), '[]'::jsonb),
    'candidatas', k.cand, 'candidatas_elegiveis', k.cand_ok,
    'motivos_das_candidatas', coalesce((select jsonb_object_agg(q.p, q.n) from (select p, count(*) n from final, unnest(porque) p where tipo = 'candidata' group by p) q), '{}'::jsonb),
    'repor_com', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema, 'prioridade', prioridade) order by o)
                   from (select f.*, row_number() over (order by prioridade nulls last, data_evento desc, id) o from final f where tipo = 'candidata' and cardinality(porque) = 0 order by o limit 20) y), '[]'::jsonb),
    -- três coisas diferentes: não houve fato, a leitura falhou, ou ninguém está olhando o tema
    'falta_por_causa', coalesce((select jsonb_object_agg(q.grupo, q.temas) from (
        select case x ->> 'causa' when 'sem_fato_novo' then 'ausencia_de_fato_relevante' when 'fonte_indisponivel' then 'falha_de_coleta' when 'leitura_atrasada' then 'falha_de_coleta'
                                  when 'sem_monitoramento' then 'falta_de_cobertura' else 'fato_sem_condicao_de_materia' end as grupo, jsonb_agg(x ->> 'nome' order by x ->> 'nome') as temas
          from jsonb_array_elements(v_div -> 'temas') x
         where not exists (select 1 from final f where f.tipo = 'pronta' and cardinality(f.porque) = 0 and f.principal = (x ->> 'id')::uuid)
           and not exists (select 1 from final f where f.tipo = 'candidata' and cardinality(f.porque) = 0 and f.principal = (x ->> 'id')::uuid)
         group by 1) q), '{}'::jsonb),
    'nota', 'Só leitura. O estoque bruto não muda; a falta é avisada, nunca preenchida.') into v from contas k;
  return v;
end $f$;

-- Apontar ou retirar uma ressalva é decisão de pessoa (master) e fica no histórico; o evento, o texto e o status não mudam.
create or replace function public.evento_ressalva_estoque_registrar(p_eventos uuid[], p_motivo text, p_observacao text default null, p_retirar boolean default false)
returns int language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_n int;
begin
  if not app_private.is_master() then raise exception 'só o master registra ressalva de estoque' using errcode = 'insufficient_privilege'; end if;
  if p_retirar then
    update public.evento_ressalvas_estoque set retirada_em = now() where event_id = any (p_eventos) and motivo = p_motivo and retirada_em is null;
  else
    insert into public.evento_ressalvas_estoque (empresa_id, event_id, motivo, observacao)
    select e.empresa_id, e.id, p_motivo, nullif(btrim(p_observacao), '') from public.events e where e.id = any (p_eventos)
    on conflict (event_id, motivo) where retirada_em is null do nothing;
  end if;
  get diagnostics v_n = row_count;
  return v_n;
end $f$;
revoke all on function public.carteira_estoque_elegivel(uuid), public.evento_ressalva_estoque_registrar(uuid[], text, text, boolean) from public, anon;
grant execute on function public.carteira_estoque_elegivel(uuid), public.evento_ressalva_estoque_registrar(uuid[], text, text, boolean) to authenticated, service_role;
commit;
