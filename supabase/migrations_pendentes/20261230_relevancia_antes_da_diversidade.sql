-- PENDENTE: não aplicada. Exige 20261229_estoque_elegivel.sql. Desfaz com 20261230_relevancia_antes_da_diversidade_rollback.sql.
--
-- A relevância decide; tema e quantidade só orientam (RAD-029, diretriz da Raphaela de 29/12/2026).
--   carteira_estoque_elegivel      nenhuma matéria deixa de servir por causa do tema: o limite por tema vira aviso ("concentracao").
--                                  Abaixo do mínimo, separa "sem fato relevante" de "falha de coleta" e lista onde procurar mais
--   carteira_estoque_diversidade   concentração não tira a carteira de "abastecida"; tema vazio só é lacuna se a fonte não foi lida
--   carteira_reabastecimento       o acervo vem do mais relevante para o menos; a cobertura do tema só desempata
--   carteira_metas_salvar          aceita criterios_estoque.cobertura_minima_tema: abaixo disso o tema pede mais busca (vazio: 1; 0 desliga)
-- Só leitura e parâmetro de carteira: nada é coletado, publicado, enviado à IA, e nenhum evento, score ou meta gravada é alterado.
begin;
-- a mesma função de 20261229_estoque_elegivel.sql, com um critério a mais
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
   where k not in ('janela_dias','prioridades','exigir_nota','cobertura_minima_tema');
  if v_extra is not null then raise exception 'critérios de estoque desconhecidos: %', v_extra using errcode = 'check_violation'; end if;
  if p_metas #> '{criterios_estoque,cobertura_minima_tema}' is not null and coalesce(p_metas #>> '{criterios_estoque,cobertura_minima_tema}', '') !~ '^[0-9]{1,3}$' then
    raise exception 'critérios de estoque: cobertura_minima_tema é um número inteiro de 0 a 999' using errcode = 'check_violation';
  end if;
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

create or replace function public.carteira_estoque_diversidade(p_carteira uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  m public.carteira_metas; v_regras jsonb; v_ind jsonb; v_total int; v_sem_tema int; v_cobertos int; v_cadastrados int; v_minimo int; v_temas jsonb;
  v_configurada boolean; v_concentrado boolean := false; v_falhas boolean; v_deficits jsonb; v_alertas jsonb := '[]'::jsonb; r jsonb;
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
    select c.*, k.tema, row_number() over (partition by k.tema order by c.prioridade nulls last, c.score_normalizado desc nulls last, c.data_evento desc nulls last, c.tem_texto desc, c.id) as ordem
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
           -- como está a leitura da fonte, mesmo quando há o que repor no acervo
           'leitura', case nivel when 4 then 'sem_monitoramento' when 3 then 'fonte_indisponivel' when 2 then 'leitura_atrasada' when 1 then 'sem_fato_novo' else 'com_fatos' end,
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
      v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_concentrado', 'tema', r ->> 'chave', 'texto', format('%s responde por %s de %s matérias prontas; é só um aviso, nenhuma sai do estoque', r ->> 'nome', r ->> 'prontas', v_total));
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
  -- tema vazio com a fonte lida é ausência de fato relevante, não falha da carteira: só a falta de leitura deixa lacuna
  v_falhas := exists (select 1 from jsonb_array_elements(v_deficits) x where x ->> 'leitura' in ('sem_monitoramento','fonte_indisponivel','leitura_atrasada'));
  return jsonb_build_object('carteira_id', p_carteira, 'estoque', v_total, 'estoque_minimo', m.estoque_minimo, 'faltam', greatest(m.estoque_minimo - v_total, 0),
    'configurada', v_configurada, 'min_temas_estoque', v_minimo, 'min_temas_configurado', m.min_temas_estoque, 'prioridade_obrigatoria', m.prioridade_obrigatoria,
    'temas_cobertos', v_cobertos, 'temas_cadastrados', v_cadastrados, 'sem_tema', v_sem_tema, 'temas', v_temas, 'deficits', v_deficits,
    'situacao', case when v_total < m.estoque_minimo then 'abaixo_da_quantidade' when not v_configurada then 'sem_configuracao'
                     when v_falhas then 'com_lacunas' else 'abastecida' end,
    'concentrada', v_concentrado,
    'atendida', v_total >= m.estoque_minimo and v_configurada and not v_falhas, 'alertas', v_alertas,
    'nota', 'Só mede o que já está pronto. Falta de matéria é avisada, nunca preenchida.');
end $f$;

create or replace function public.carteira_estoque_elegivel(p_carteira uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  m public.carteira_metas; c jsonb; v_div jsonb; v_regras jsonb; v_janela int; v_cobertura int; v_prioridades text[]; v_exige_nota boolean; v jsonb;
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
  v_cobertura := coalesce((c ->> 'cobertura_minima_tema')::int, 1);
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
  ), final as materialized (  -- cada matéria conta num tema só: o mais prioritário com que casa. O tema informa, não decide se ela serve
    select n.tipo, n.id, n.id_evento, n.titulo_fato, n.data_evento, n.prioridade, n.score_normalizado, n.modulo, x.principal, x.nome as tema, n.porque from motivos n
      left join lateral (select p.id as principal, p.nome
                           from tm join public.carteira_temas p on p.id = tm.principal
                          where app_private.evento_no_tema(n.linha, tm.t, v_regras) order by p.prioridade, p.nome limit 1) x on true
  ), contas as (
    select count(*) filter (where tipo = 'pronta')::int as bruto, count(*) filter (where tipo = 'pronta' and cardinality(porque) = 0)::int as elegivel,
           count(*) filter (where tipo = 'candidata')::int as cand, count(*) filter (where tipo = 'candidata' and cardinality(porque) = 0)::int as cand_ok,
           count(distinct principal) filter (where tipo = 'pronta' and cardinality(porque) = 0)::int as temas_ok from final
  ), cobertura as (  -- situação de cada tema: quantas servem e como está a leitura da fonte dele
    select x ->> 'chave' as chave, x ->> 'nome' as nome, (x ->> 'prioridade')::int as prioridade, x ->> 'leitura' as leitura, x ->> 'ultima_verificacao' as ultima,
           coalesce((x ->> 'participacao_maxima')::numeric, m.max_participacao_tema) as referencia, f.prontas, f.candidatas,
           case when x ->> 'leitura' in ('fonte_indisponivel','leitura_atrasada') then 'falha_de_coleta' when x ->> 'leitura' = 'sem_monitoramento' then 'falta_de_cobertura'
                when x ->> 'leitura' = 'sem_fato_novo' then 'ausencia_de_fato_relevante' else 'fato_sem_condicao_de_materia' end as grupo
      from jsonb_array_elements(v_div -> 'temas') x
      cross join lateral (select count(*) filter (where tipo = 'pronta')::int as prontas, count(*) filter (where tipo = 'candidata')::int as candidatas
                            from final where cardinality(porque) = 0 and principal = (x ->> 'id')::uuid) f
  ), falha as (select exists (select 1 from cobertura where prontas + candidatas = 0 and grupo in ('falha_de_coleta','falta_de_cobertura')) as ha
  )
  select jsonb_build_object('carteira_id', p_carteira, 'bruto', k.bruto, 'elegivel', k.elegivel, 'estoque_minimo', m.estoque_minimo, 'faltam', greatest(m.estoque_minimo - k.elegivel, 0),
    -- o mínimo é meta: abaixo dele com as fontes lidas é ausência de fato relevante, e não se completa com matéria fraca
    'situacao', case when k.elegivel >= m.estoque_minimo then 'abastecida' when not exists (select 1 from cobertura) then 'abaixo_sem_temas' when (select ha from falha) then 'abaixo_com_falha_de_coleta'
                     when k.cand_ok > 0 then 'abaixo_com_fatos_a_revisar' else 'abaixo_sem_fato_relevante' end,
    'producao_diaria', m.producao_diaria, 'dias_de_producao', round(k.elegivel::numeric / nullif(m.producao_diaria, 0), 1), 'temas_com_materia_elegivel', k.temas_ok,
    'criterios', jsonb_build_object('janela_dias', v_janela, 'prioridades', to_jsonb(v_prioridades), 'exigir_nota', v_exige_nota, 'cobertura_minima_tema', v_cobertura, 'configurados', m.criterios_estoque is not null),
    'motivos', coalesce((select jsonb_object_agg(q.p, q.n) from (select p, count(*) n from final, unnest(porque) p where tipo = 'pronta' group by p) q), '{}'::jsonb),
    'prontas', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema, 'prioridade', prioridade, 'score', score_normalizado,
                 'elegivel', cardinality(porque) = 0, 'motivos', to_jsonb(porque)) order by cardinality(porque) > 0, prioridade nulls last, score_normalizado desc nulls last, data_evento desc nulls last, id_evento) from final where tipo = 'pronta'), '[]'::jsonb),
    'candidatas', k.cand, 'candidatas_elegiveis', k.cand_ok,
    'motivos_das_candidatas', coalesce((select jsonb_object_agg(q.p, q.n) from (select p, count(*) n from final, unnest(porque) p where tipo = 'candidata' group by p) q), '{}'::jsonb),
    'repor_com', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema, 'prioridade', prioridade, 'score', score_normalizado) order by o)
                   from (select f.*, row_number() over (order by prioridade nulls last, score_normalizado desc nulls last, data_evento desc, id) o from final f where tipo = 'candidata' and cardinality(porque) = 0 order by o limit 20) y), '[]'::jsonb),
    -- concentração só informa: fato relevante não sai do estoque para equilibrar os temas
    'concentracao', coalesce((select jsonb_agg(jsonb_build_object('tema', nome, 'elegiveis', prontas, 'participacao', round(100.0 * prontas / k.elegivel), 'referencia', referencia) order by prontas desc, nome)
                      from cobertura where k.elegivel >= 5 and 100.0 * prontas / k.elegivel > referencia), '[]'::jsonb),
    -- onde procurar mais: tema com menos fatos que servem do que a carteira quer ver, com a causa. Não baixa critério nem cria matéria
    'buscar_mais', coalesce((select jsonb_agg(jsonb_build_object('chave', chave, 'nome', nome, 'prioridade', prioridade, 'elegiveis', prontas, 'candidatas_elegiveis', candidatas, 'referencia', v_cobertura,
                      'causa', grupo, 'leitura', leitura, 'ultima_verificacao', ultima,
                      'acao', case leitura when 'sem_monitoramento' then 'ligar_regra' when 'fonte_indisponivel' then 'recuperar_fonte' when 'leitura_atrasada' then 'ler_a_fonte' else 'procurar_mais' end)
                      order by prioridade, prontas + candidatas, nome) from cobertura where prontas + candidatas < v_cobertura), '[]'::jsonb),
    -- três coisas diferentes: não houve fato, a leitura falhou, ou ninguém está olhando o tema
    'falta_por_causa', coalesce((select jsonb_object_agg(q.grupo, q.temas) from (
        select grupo, jsonb_agg(nome order by nome) as temas from cobertura where prontas + candidatas = 0 group by grupo) q), '{}'::jsonb),
    'nota', 'Só leitura. O estoque bruto não muda; a falta é avisada, nunca preenchida.') into v from contas k;
  return v;
end $f$;

create or replace function public.carteira_reabastecimento(p_carteira uuid, p_limite int default 20)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid := app_private.exige_acesso_carteira(p_carteira); v_regras jsonb; v jsonb; v_dias int;
begin
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras from public.regras_evento where carteira_id = p_carteira;
  select coalesce((select janela_dias from public.carteira_metas where carteira_id = p_carteira and vigente), 21) into v_dias;
  with base as materialized (
    select e as linha, e.id, e.id_evento, e.titulo_fato, e.processo, e.data_evento, e.created_at, e.status_editorial::text as status, e.revisao_humana, e.carteira_id,
           btrim(coalesce(e.pre_release, '')) <> '' as tem_texto, s.score_normalizado, s.prioridade::text as prioridade,
           row_number() over (partition by app_private.texto_simples(e.titulo_fato), coalesce(e.processo, ''), e.data_evento order by e.created_at, e.id) as repeticao
      from public.events e
      left join lateral (select score_normalizado, prioridade from public.event_scores where event_id = e.id and vigente order by created_at desc limit 1) s on true
     where e.empresa_id = v_emp and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
  ), aptos as materialized (
    select * from base b where status in ('novo','em_apuracao','rascunho','pendente') and repeticao = 1 and coalesce(revisao_humana, '') not ilike 'dispensad%'
       and exists (select 1 from public.evidencias v where v.event_id = b.id and not coalesce(v.superseded, false))
  ), tm as materialized (
    select t, (select count(*) from base b where b.created_at >= now() - make_interval(days => v_dias) and b.status not in ('arquivado','descartado') and app_private.evento_no_tema(b.linha, t, v_regras)) as q
      from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), ordenados as (
    select a.*, x.nome as tema, x.q from aptos a
      left join lateral (select (tm.t).nome as nome, tm.q from tm where app_private.evento_no_tema(a.linha, tm.t, v_regras) order by tm.q, (tm.t).prioridade limit 1) x on true
     order by a.prioridade nulls last, a.score_normalizado desc nulls last, x.q nulls last, a.data_evento desc nulls last, a.tem_texto desc, a.id
     limit greatest(1, least(p_limite, 200))
  )
  select jsonb_build_object(
    'totais', (select jsonb_build_object('no_acervo', (select count(*) from base), 'aptos', count(*), 'aguardam_revisao_do_texto', count(*) filter (where tem_texto),
                                         'sem_texto', count(*) filter (where not tem_texto)) from aptos),
    'itens', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema,
                'eventos_do_tema', q, 'prioridade', prioridade, 'score', score_normalizado, 'acao', case when tem_texto then 'revisar_texto_pronto' else 'enviar_para_ia_assistida' end)
                order by prioridade nulls last, score_normalizado desc nulls last, q nulls last, data_evento desc nulls last, tem_texto desc, id) from ordenados), '[]'::jsonb),
    'nota', 'Lista para uma pessoa decidir. Nada foi coletado, enviado à IA nem alterado.') into v;
  return v;
end $f$;
commit;
