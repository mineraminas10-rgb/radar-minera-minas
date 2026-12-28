-- APLICADA em produção em 28/12/2026 pelo SQL Editor, com autorização da Raphaela. Não reaplicar. Exige 20261227_metas_temas_dossies.sql. Desfaz com 20261229_estoque_diversidade_rollback.sql.
--
-- Estoque por carteira com diversidade de temas. Dez matérias prontas não bastam se forem todas do mesmo assunto ou se faltar
-- tema importante. Quanto e quais temas é decisão de cada carteira: não há número universal, e carteira sem configuração
-- aparece como "sem_configuracao", nunca como abastecida.
--   carteira_temas.estoque_minimo          quantas matérias prontas este tema precisa ter (vazio: não exige)
--   carteira_temas.participacao_maxima     teto do tema no estoque, em % (vazio: vale max_participacao_tema da carteira)
--   carteira_metas.prioridade_obrigatoria  temas até esta prioridade precisam de ao menos uma pronta (vazio: não exige)
--   carteira_metas.min_temas_estoque       em quantos temas diferentes o estoque precisa estar (vazio: não exige)
-- Só mede, avisa e registra: nada é coletado, publicado, enviado à IA, e nenhum evento ou score é alterado.
begin;
alter table public.carteira_metas
  add column if not exists min_temas_estoque int constraint carteira_metas_min_temas_estoque_check check (min_temas_estoque between 1 and 50),
  add column if not exists prioridade_obrigatoria int constraint carteira_metas_prioridade_obrigatoria_check check (prioridade_obrigatoria between 1 and 5);
alter table public.carteira_temas
  add column if not exists estoque_minimo int constraint carteira_temas_estoque_minimo_check check (estoque_minimo between 0 and 1000),
  add column if not exists participacao_maxima numeric(5,2) constraint carteira_temas_participacao_maxima_check check (participacao_maxima between 1 and 100);

create or replace function public.carteira_metas_salvar(p_carteira uuid, p_metas jsonb)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_metas; a public.carteira_metas; v_extra text;
begin
  if not app_private.is_master() then raise exception 'só o master altera metas' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(p_metas) k
   where k not in ('estoque_minimo','producao_diaria','janela_dias','dias_fato_novo','max_participacao_tema','max_participacao_fonte','status_estoque','min_temas_estoque','prioridade_obrigatoria','observacao');
  if v_extra is not null then raise exception 'metas desconhecidas: %', v_extra using errcode = 'check_violation'; end if;
  select * into a from public.carteira_metas where carteira_id = p_carteira and vigente;
  update public.carteira_metas set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_metas (empresa_id, carteira_id, versao, estoque_minimo, producao_diaria, janela_dias, dias_fato_novo,
                                     max_participacao_tema, max_participacao_fonte, status_estoque, min_temas_estoque, prioridade_obrigatoria, observacao)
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
          case when p_metas ? 'prioridade_obrigatoria' then (p_metas ->> 'prioridade_obrigatoria')::int else a.prioridade_obrigatoria end, p_metas ->> 'observacao')
  returning * into v;
  return to_jsonb(v);
end $f$;

-- Situação do estoque, déficit de cada tema em ordem de reposição e o que há no acervo para repor.
-- Cada matéria pronta conta uma vez no estoque e entra em todos os temas com que casa. O mesmo fato em dois eventos conta uma vez.
create or replace function public.carteira_estoque_diversidade(p_carteira uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  m public.carteira_metas; v_regras jsonb; v_ind jsonb; v_total int; v_sem_tema int; v_cobertos int; v_cadastrados int; v_minimo int; v_temas jsonb;
  v_configurada boolean; v_concentrado boolean := false; v_deficits jsonb; v_alertas jsonb := '[]'::jsonb; r jsonb;
begin
  select * into m from public.carteira_metas where carteira_id = p_carteira and vigente;
  if not found then
    m.versao := 0; m.estoque_minimo := 10; m.max_participacao_tema := 60; m.janela_dias := 21;
    m.status_estoque := array['pronto_para_publicar','liberado_para_pre_release'];
  end if;
  v_ind := public.carteira_indicadores(p_carteira);  -- de lá vem se a fonte de cada tema foi lida
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras
    from public.regras_evento where carteira_id = p_carteira;
  with base as materialized (
    select e as linha, e.id, e.id_evento, e.titulo_fato, e.data_evento, e.created_at, btrim(coalesce(e.pre_release, '')) <> '' as tem_texto,
           coalesce(nullif(app_private.texto_simples(e.titulo_fato), ''), e.id::text) || coalesce(e.processo, '') || coalesce(e.data_evento::text, '') as fato,
           e.status_editorial::text as status, coalesce(e.revisao_humana, '') not ilike 'dispensad%' as revisavel
      from public.events e
     where e.empresa_id = v_emp
       and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
  ), prontas as materialized (  -- mesma definição de estoque da carteira_indicadores
    select distinct on (fato) * from base where status = any (m.status_estoque) and tem_texto order by fato, created_at, id
  ), candidatas as materialized (  -- mesma definição de apto da carteira_reabastecimento, sem o que já está no estoque
    select distinct on (b.fato) b.*, s.score_normalizado, s.prioridade::text as prioridade from base b
      left join lateral (select score_normalizado, prioridade from public.event_scores where event_id = b.id and vigente order by created_at desc limit 1) s on true
     where b.status in ('novo','em_apuracao','rascunho','pendente') and b.revisavel and not exists (select 1 from prontas p where p.fato = b.fato)
       and exists (select 1 from public.evidencias v where v.event_id = b.id and not coalesce(v.superseded, false))
     order by b.fato, b.created_at, b.id
  ), tm as materialized (
    select t, coalesce((t).tema_pai_id, (t).id) as principal from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), casados as materialized (  -- o subtema já conta no tema principal: a diversidade é medida nos principais
    select distinct p.id, tm.principal as tema from prontas p cross join tm where app_private.evento_no_tema(p.linha, tm.t, v_regras)
  ), repor as materialized (
    select c.*, k.tema, row_number() over (partition by k.tema order by c.tem_texto desc, c.prioridade nulls last, c.score_normalizado desc nulls last, c.data_evento desc nulls last, c.id) as ordem
      from candidatas c join (select distinct c2.id, tm.principal as tema from candidatas c2 cross join tm where app_private.evento_no_tema(c2.linha, tm.t, v_regras)) k on k.id = c.id
  ), leitura as (  -- tema e subtemas: vale a melhor situação de leitura entre eles
    select tm.principal as tema, min(case a.tipo when 'tema_sem_monitoramento' then 4 when 'fonte_indisponivel' then 3 when 'tema_nao_verificado' then 2 when 'sem_fato_novo' then 1 else 0 end) as nivel,
           max((i ->> 'ultima_verificacao')::timestamptz) as ultima, sum((i ->> 'eventos_janela')::int)::int as eventos_janela
      from tm join jsonb_array_elements(v_ind -> 'temas') i on i ->> 'id' = (tm.t).id::text
      left join lateral (select x ->> 'tipo' as tipo from jsonb_array_elements(v_ind -> 'alertas') x where x ->> 'tema' = (tm.t).chave
                          and x ->> 'tipo' in ('tema_sem_monitoramento','fonte_indisponivel','tema_nao_verificado','sem_fato_novo') limit 1) a on true
     group by tm.principal
  ), por_tema as (
    select (tm.t).id, (tm.t).chave, (tm.t).nome, (tm.t).prioridade, (tm.t).estoque_minimo, (tm.t).participacao_maxima,
           coalesce((tm.t).estoque_minimo, case when (tm.t).prioridade <= m.prioridade_obrigatoria then 1 end, 0) as minimo,
           (select count(*)::int from casados k where k.tema = (tm.t).id) as n,
           (select count(*)::int from repor x where x.tema = (tm.t).id) as candidatas,
           (select coalesce(jsonb_agg(jsonb_build_object('event_id', x.id, 'id_evento', x.id_evento, 'titulo', x.titulo_fato, 'prioridade', x.prioridade,
                     'acao', case when x.tem_texto then 'revisar_texto_pronto' else 'enviar_para_ia_assistida' end) order by x.ordem), '[]'::jsonb)
              from repor x where x.tema = (tm.t).id and x.ordem <= 5) as sugestoes,
           l.nivel, l.ultima, l.eventos_janela
      from tm left join leitura l on l.tema = (tm.t).id where (tm.t).tema_pai_id is null
  )
  select (select count(*) from prontas), (select count(*) from prontas p where not exists (select 1 from casados k where k.id = p.id)),
         count(*) filter (where n > 0), count(*),
         coalesce(jsonb_agg(jsonb_build_object('id', id, 'chave', chave, 'nome', nome, 'prioridade', prioridade, 'prontas', n, 'minimo', minimo, 'faltam', greatest(minimo - n, 0),
           'estoque_minimo', estoque_minimo, 'participacao_maxima', participacao_maxima, 'eventos_janela', eventos_janela, 'ultima_verificacao', ultima,
           'candidatas', candidatas, 'sugestoes', sugestoes,
           -- "sem fato novo" só quando a fonte foi lida no prazo e não trouxe nada; o resto é falta de leitura
           'causa', case when candidatas > 0 then 'repor_do_acervo' when nivel = 4 then 'sem_monitoramento' when nivel = 3 then 'fonte_indisponivel'
                         when nivel = 2 then 'leitura_atrasada' when nivel = 1 then 'sem_fato_novo' else 'fatos_sem_condicao' end) order by prioridade, n, nome), '[]'::jsonb),
         coalesce(bool_or(coalesce(estoque_minimo, 0) > 0), false)
    into v_total, v_sem_tema, v_cobertos, v_cadastrados, v_temas, v_configurada from por_tema;
  v_configurada := v_cadastrados > 0 and (v_configurada or m.min_temas_estoque is not null or m.prioridade_obrigatoria is not null);
  -- carteira com dois temas não deve três; vazio não exige (least ignoraria o vazio e exigiria todos)
  v_minimo := case when m.min_temas_estoque is not null then least(m.min_temas_estoque, v_cadastrados) end;

  if v_total < m.estoque_minimo then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_abaixo_da_meta', 'texto', format('faltam %s matérias prontas para o mínimo de %s', m.estoque_minimo - v_total, m.estoque_minimo));
  end if;
  if not v_configurada then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_sem_configuracao', 'texto', 'esta carteira ainda não disse de quais temas precisa: a quantidade sozinha não mostra se ela está abastecida');
  end if;
  if v_cobertos < v_minimo then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_pouco_diverso', 'texto', format('matérias prontas em %s de %s temas desejados', v_cobertos, v_minimo));
  end if;
  for r in select * from jsonb_array_elements(v_temas) loop
    -- com menos matérias do que isso a porcentagem não diz nada
    if v_total >= greatest(2, least(5, m.estoque_minimo)) and v_cadastrados > 1
       and 100.0 * (r ->> 'prontas')::int / v_total > coalesce((r ->> 'participacao_maxima')::numeric, m.max_participacao_tema) then
      v_concentrado := true;
      v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_concentrado', 'tema', r ->> 'chave', 'texto', format('%s responde por %s de %s matérias prontas', r ->> 'nome', r ->> 'prontas', v_total));
    end if;
  end loop;

  -- déficits em ordem de reposição: prioridade do tema, tamanho da falta e, no empate, quem já tem o que repor
  select coalesce(jsonb_agg(d.x order by (d.x ->> 'prioridade')::int, (d.x ->> 'faltam')::int desc, ((d.x ->> 'candidatas')::int > 0) desc, d.x ->> 'nome'), '[]'::jsonb) into v_deficits
    from (select x || jsonb_build_object('motivo', 'minimo_do_tema') as x from jsonb_array_elements(v_temas) x where (x ->> 'faltam')::int > 0
          union all  -- a variedade da carteira não fechou: os temas vazios entram pela prioridade
          select x || jsonb_build_object('motivo', 'variedade', 'faltam', 1) from jsonb_array_elements(v_temas) x
           where v_cobertos < v_minimo and (x ->> 'prontas')::int = 0 and (x ->> 'faltam')::int = 0) d;
  for r in select * from jsonb_array_elements(v_deficits) loop
    v_alertas := v_alertas || jsonb_build_object('tipo', 'deficit_de_tema', 'tema', r ->> 'chave', 'texto', format('%s: %s, %s', r ->> 'nome',
      case when (r ->> 'faltam')::int = 1 then 'falta 1 matéria pronta' else format('faltam %s matérias prontas', r ->> 'faltam') end,
      case r ->> 'causa' when 'repor_do_acervo' then format('há %s no acervo para repor', r ->> 'candidatas') when 'sem_monitoramento' then 'nenhuma regra ligada ao tema'
        when 'fonte_indisponivel' then 'a última leitura da fonte falhou' when 'leitura_atrasada' then 'a fonte não foi lida no prazo'
        when 'sem_fato_novo' then format('a fonte foi lida e não trouxe fato relevante em %s dias', m.janela_dias) else 'há fatos na janela, mas nenhum com prova e livre para virar matéria' end));
  end loop;
  return jsonb_build_object('carteira_id', p_carteira, 'estoque', v_total, 'estoque_minimo', m.estoque_minimo, 'faltam', greatest(m.estoque_minimo - v_total, 0),
    'configurada', v_configurada, 'min_temas_estoque', v_minimo, 'min_temas_configurado', m.min_temas_estoque, 'prioridade_obrigatoria', m.prioridade_obrigatoria,
    'temas_cobertos', v_cobertos, 'temas_cadastrados', v_cadastrados, 'sem_tema', v_sem_tema, 'temas', v_temas, 'deficits', v_deficits,
    'situacao', case when v_total < m.estoque_minimo then 'abaixo_da_quantidade' when not v_configurada then 'sem_configuracao'
                     when jsonb_array_length(v_deficits) > 0 then 'com_lacunas' when v_concentrado then 'concentrada' else 'abastecida' end,
    'atendida', v_total >= m.estoque_minimo and v_configurada and jsonb_array_length(v_deficits) = 0 and not v_concentrado, 'alertas', v_alertas,
    'nota', 'Só mede o que já está pronto. Falta de matéria é avisada, nunca preenchida.');
end $f$;

-- Registro dos déficits por dia, com a causa. É aqui que fica escrito que a fonte foi lida e não havia fato novo relevante.
create table if not exists public.carteira_estoque_registros (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  tema_id uuid not null,
  dia date not null,
  causa text not null check (causa in ('repor_do_acervo','sem_monitoramento','fonte_indisponivel','leitura_atrasada','sem_fato_novo','fatos_sem_condicao')),
  prontas int not null, minimo int not null, faltam int not null, candidatas int not null, eventos_janela int,
  ultima_verificacao timestamptz, observacao text,
  registrado_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (carteira_id, tema_id, dia),
  foreign key (tema_id, carteira_id) references public.carteira_temas (id, carteira_id)
);
alter table public.carteira_estoque_registros enable row level security;
revoke all on public.carteira_estoque_registros from public, anon, authenticated;
drop policy if exists leitura_da_empresa on public.carteira_estoque_registros;
create policy leitura_da_empresa on public.carteira_estoque_registros for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
grant select on public.carteira_estoque_registros to authenticated, service_role;

-- Um registro por tema e dia: repetir no mesmo dia atualiza a linha; os dias anteriores nunca mudam e nada é apagado.
create or replace function public.carteira_estoque_registrar(p_carteira uuid, p_observacao text default null)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid := app_private.exige_acesso_carteira(p_carteira); v_dia date := (now() at time zone 'America/Sao_Paulo')::date; d jsonb; v_n int; v_sem int;
begin
  d := public.carteira_estoque_diversidade(p_carteira);
  insert into public.carteira_estoque_registros (empresa_id, carteira_id, tema_id, dia, causa, prontas, minimo, faltam, candidatas, eventos_janela, ultima_verificacao, observacao)
  select v_emp, p_carteira, (x ->> 'id')::uuid, v_dia, x ->> 'causa', (x ->> 'prontas')::int, (x ->> 'minimo')::int, (x ->> 'faltam')::int, (x ->> 'candidatas')::int,
         (x ->> 'eventos_janela')::int, (x ->> 'ultima_verificacao')::timestamptz, nullif(btrim(p_observacao), '')
    from jsonb_array_elements(d -> 'deficits') x
  on conflict (carteira_id, tema_id, dia) do update set causa = excluded.causa, prontas = excluded.prontas, minimo = excluded.minimo, faltam = excluded.faltam,
    candidatas = excluded.candidatas, eventos_janela = excluded.eventos_janela, ultima_verificacao = excluded.ultima_verificacao,
    observacao = coalesce(excluded.observacao, carteira_estoque_registros.observacao), registrado_por = excluded.registrado_por, created_at = now();
  select count(*), count(*) filter (where x ->> 'causa' = 'sem_fato_novo') into v_n, v_sem from jsonb_array_elements(d -> 'deficits') x;
  return jsonb_build_object('dia', v_dia, 'registrados', v_n, 'sem_fato_novo', v_sem, 'situacao', d ->> 'situacao');
end $f$;
revoke all on function public.carteira_estoque_diversidade(uuid), public.carteira_estoque_registrar(uuid, text) from public, anon;
grant execute on function public.carteira_estoque_diversidade(uuid), public.carteira_estoque_registrar(uuid, text) to authenticated, service_role;
commit;
