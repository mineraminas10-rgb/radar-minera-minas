-- PENDENTE: não aplicada em produção. Exige 20261227_metas_temas_dossies.sql. Desfaz com 20261229_estoque_diversidade_rollback.sql.
--
-- Estoque mínimo por carteira com diversidade de temas. O estoque mínimo (10) e a meta diária já eram configuráveis;
-- faltava medir de quantos temas são as matérias prontas. Só mede e avisa: nada é criado, publicado, enviado à IA ou alterado.
-- min_temas_estoque: em quantos temas diferentes o estoque precisa estar (3 enquanto ninguém configurar).
begin;
alter table public.carteira_metas add column if not exists min_temas_estoque int not null default 3
  constraint carteira_metas_min_temas_estoque_check check (min_temas_estoque between 1 and 50);

create or replace function public.carteira_metas_salvar(p_carteira uuid, p_metas jsonb)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_metas; a public.carteira_metas; v_extra text;
begin
  if not app_private.is_master() then raise exception 'só o master altera metas' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(p_metas) k
   where k not in ('estoque_minimo','producao_diaria','janela_dias','dias_fato_novo','max_participacao_tema','max_participacao_fonte','status_estoque','min_temas_estoque','observacao');
  if v_extra is not null then raise exception 'metas desconhecidas: %', v_extra using errcode = 'check_violation'; end if;
  select * into a from public.carteira_metas where carteira_id = p_carteira and vigente;
  update public.carteira_metas set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_metas (empresa_id, carteira_id, versao, estoque_minimo, producao_diaria, janela_dias, dias_fato_novo,
                                     max_participacao_tema, max_participacao_fonte, status_estoque, min_temas_estoque, observacao)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira,
          coalesce((select max(versao) from public.carteira_metas where carteira_id = p_carteira), 0) + 1,
          coalesce((p_metas ->> 'estoque_minimo')::int, a.estoque_minimo, 10), coalesce((p_metas ->> 'producao_diaria')::int, a.producao_diaria, 10),
          coalesce((p_metas ->> 'janela_dias')::int, a.janela_dias, 21), coalesce((p_metas ->> 'dias_fato_novo')::int, a.dias_fato_novo, 7),
          coalesce((p_metas ->> 'max_participacao_tema')::numeric, a.max_participacao_tema, 60),
          coalesce((p_metas ->> 'max_participacao_fonte')::numeric, a.max_participacao_fonte, 70),
          coalesce(case when jsonb_typeof(p_metas -> 'status_estoque') = 'array' then array(select jsonb_array_elements_text(p_metas -> 'status_estoque')) end,
                   a.status_estoque, array['pronto_para_publicar','liberado_para_pre_release']),
          coalesce((p_metas ->> 'min_temas_estoque')::int, a.min_temas_estoque, 3), p_metas ->> 'observacao')
  returning * into v;
  return to_jsonb(v);
end $f$;

-- Cada matéria pronta conta uma vez no estoque e entra em todos os temas com que casa. O mesmo fato em dois eventos conta uma vez.
create or replace function public.carteira_estoque_diversidade(p_carteira uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  m public.carteira_metas; v_regras jsonb; v_total int; v_sem_tema int; v_cobertos int; v_cadastrados int; v_minimo int; v_temas jsonb;
  v_alertas jsonb := '[]'::jsonb; r jsonb;
begin
  select * into m from public.carteira_metas where carteira_id = p_carteira and vigente;
  if not found then
    m.versao := 0; m.estoque_minimo := 10; m.min_temas_estoque := 3; m.max_participacao_tema := 60;
    m.status_estoque := array['pronto_para_publicar','liberado_para_pre_release'];
  end if;
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras
    from public.regras_evento where carteira_id = p_carteira;
  with prontas as materialized (  -- mesma definição de estoque da carteira_indicadores
    select distinct on (coalesce(nullif(app_private.texto_simples(e.titulo_fato), ''), e.id::text) || coalesce(e.processo, '') || coalesce(e.data_evento::text, '')) e as linha, e.id
      from public.events e
     where e.empresa_id = v_emp and e.status_editorial::text = any (m.status_estoque) and btrim(coalesce(e.pre_release, '')) <> ''
       and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
     order by coalesce(nullif(app_private.texto_simples(e.titulo_fato), ''), e.id::text) || coalesce(e.processo, '') || coalesce(e.data_evento::text, ''), e.created_at, e.id
  ), tm as materialized (
    select t from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), casados as materialized (
    select p.id, (tm.t).id as tema from prontas p cross join tm where app_private.evento_no_tema(p.linha, tm.t, v_regras)
  ), por_tema as (  -- o subtema já conta no tema principal: a diversidade é medida nos principais
    select (tm.t).chave as chave, (tm.t).nome as nome, (tm.t).prioridade as prioridade,
           (select count(distinct k.id)::int from casados k join tm f on (f.t).id = k.tema where k.tema = (tm.t).id or (f.t).tema_pai_id = (tm.t).id) as n
      from tm where (tm.t).tema_pai_id is null
  )
  select (select count(*) from prontas), (select count(*) from prontas p where not exists (select 1 from casados k where k.id = p.id)),
         count(*) filter (where n > 0), count(*),
         coalesce(jsonb_agg(jsonb_build_object('chave', chave, 'nome', nome, 'prontas', n) order by n, prioridade, nome), '[]'::jsonb)
    into v_total, v_sem_tema, v_cobertos, v_cadastrados, v_temas from por_tema;
  v_minimo := least(m.min_temas_estoque, greatest(v_cadastrados, 1));  -- carteira com dois temas não deve três

  if v_total < m.estoque_minimo then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_abaixo_da_meta', 'texto', format('faltam %s matérias prontas para o mínimo de %s', m.estoque_minimo - v_total, m.estoque_minimo));
  end if;
  if v_cobertos < v_minimo then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_pouco_diverso', 'texto', format('matérias prontas em %s de %s temas desejados', v_cobertos, v_minimo));
  end if;
  for r in select * from jsonb_array_elements(v_temas) loop
    if v_total >= 5 and v_cadastrados > 1 and 100.0 * (r ->> 'prontas')::int / v_total > m.max_participacao_tema then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_concentrado', 'tema', r ->> 'chave', 'texto', format('%s responde por %s de %s matérias prontas', r ->> 'nome', r ->> 'prontas', v_total));
    end if;
  end loop;
  return jsonb_build_object('carteira_id', p_carteira, 'estoque', v_total, 'estoque_minimo', m.estoque_minimo, 'faltam', greatest(m.estoque_minimo - v_total, 0),
    'min_temas_estoque', v_minimo, 'min_temas_configurado', m.min_temas_estoque, 'temas_cobertos', v_cobertos, 'temas_cadastrados', v_cadastrados,
    'sem_tema', v_sem_tema, 'temas', v_temas, 'atendida', v_total >= m.estoque_minimo and v_cobertos >= v_minimo, 'alertas', v_alertas,
    'nota', 'Só mede o que já está pronto. Falta de matéria é avisada, nunca preenchida.');
end $f$;
revoke all on function public.carteira_estoque_diversidade(uuid) from public, anon;
grant execute on function public.carteira_estoque_diversidade(uuid) to authenticated, service_role;
commit;
