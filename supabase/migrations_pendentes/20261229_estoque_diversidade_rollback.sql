-- Desfaz 20261229_estoque_diversidade.sql: volta a carteira_metas_salvar de 20261227 e retira a medição por tema.
-- Recusa se já há escolha editorial ou registro gravado, para não apagar trabalho de ninguém.
begin;
do $$ begin
  if exists (select 1 from public.carteira_metas where min_temas_estoque is not null or prioridade_obrigatoria is not null)
     or exists (select 1 from public.carteira_temas where estoque_minimo is not null or participacao_maxima is not null)
     or exists (select 1 from public.carteira_estoque_registros) then
    raise exception 'rollback_recusado: há carteira com diversidade configurada ou déficit registrado';
  end if;
end $$;
drop function if exists public.carteira_estoque_registrar(uuid, text), public.carteira_estoque_diversidade(uuid);
drop table if exists public.carteira_estoque_registros;
alter table public.carteira_temas drop column if exists estoque_minimo, drop column if exists participacao_maxima;
alter table public.carteira_metas drop column if exists min_temas_estoque, drop column if exists prioridade_obrigatoria;
create or replace function public.carteira_metas_salvar(p_carteira uuid, p_metas jsonb)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_metas; a public.carteira_metas; v_extra text;
begin
  if not app_private.is_master() then raise exception 'só o master altera metas' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(p_metas) k
   where k not in ('estoque_minimo','producao_diaria','janela_dias','dias_fato_novo','max_participacao_tema','max_participacao_fonte','status_estoque','observacao');
  if v_extra is not null then raise exception 'metas desconhecidas: %', v_extra using errcode = 'check_violation'; end if;
  select * into a from public.carteira_metas where carteira_id = p_carteira and vigente;
  update public.carteira_metas set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_metas (empresa_id, carteira_id, versao, estoque_minimo, producao_diaria, janela_dias, dias_fato_novo,
                                     max_participacao_tema, max_participacao_fonte, status_estoque, observacao)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira,
          coalesce((select max(versao) from public.carteira_metas where carteira_id = p_carteira), 0) + 1,
          coalesce((p_metas ->> 'estoque_minimo')::int, a.estoque_minimo, 10), coalesce((p_metas ->> 'producao_diaria')::int, a.producao_diaria, 10),
          coalesce((p_metas ->> 'janela_dias')::int, a.janela_dias, 21), coalesce((p_metas ->> 'dias_fato_novo')::int, a.dias_fato_novo, 7),
          coalesce((p_metas ->> 'max_participacao_tema')::numeric, a.max_participacao_tema, 60),
          coalesce((p_metas ->> 'max_participacao_fonte')::numeric, a.max_participacao_fonte, 70),
          coalesce(case when jsonb_typeof(p_metas -> 'status_estoque') = 'array' then array(select jsonb_array_elements_text(p_metas -> 'status_estoque')) end,
                   a.status_estoque, array['pronto_para_publicar','liberado_para_pre_release']),
          p_metas ->> 'observacao')
  returning * into v;
  return to_jsonb(v);
end $f$;
commit;
