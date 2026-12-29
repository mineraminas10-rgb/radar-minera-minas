-- Desfaz 20261229_estoque_elegivel.sql. Recusa se já houver ressalva registrada ou critério escolhido por uma pessoa.
begin;
do $$ begin
  if to_regclass('public.evento_ressalvas_estoque') is not null then
    if exists (select 1 from public.evento_ressalvas_estoque) or exists (select 1 from public.carteira_metas where criterios_estoque is not null) then
      raise exception 'rollback_recusado: há ressalvas ou critérios de estoque registrados';
    end if;
  end if;
end $$;
drop function if exists public.evento_ressalva_estoque_registrar(uuid[], text, text, boolean);
drop function if exists public.carteira_estoque_elegivel(uuid);
drop table if exists public.evento_ressalvas_estoque;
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
alter table public.carteira_metas drop column if exists criterios_estoque;
commit;
