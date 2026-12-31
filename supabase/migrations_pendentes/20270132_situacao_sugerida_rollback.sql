-- Desfaz 20270132_situacao_sugerida.sql: volta a função de 20270124. Nada foi gravado por ela, então não há dado a preservar.
begin;
do $do$
declare r record;
begin
  for r in select * from (values
    ('public.apuracao_editorial_abrir(uuid)', array['5b99bd6131b45f0e094b4f5c696cc1cf','bbd4cf5c98ffba16b0c97ad110f0c5ba'])
  ) x(f, aceitos) loop
    if not md5((select prosrc from pg_proc where oid = r.f::regprocedure)) = any (r.aceitos) then raise exception 'a função % mudou: revise esta migração', r.f; end if;
  end loop;
end $do$;
create or replace function public.apuracao_editorial_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira; i jsonb; it jsonb; v_cod text; v_mot text; v_sug text;
begin
  perform app_private.editorial_acesso(p_event_id);
  r := app_private.editorial_regra(p_event_id);
  if r.id is null or r.modo = 'desligada' then return jsonb_build_object('modo', 'desligada'); end if;
  i := app_private.editorial_ineditismo(p_event_id, r.config); it := public.fila_item(p_event_id);
  v_cod := it #>> '{prioridade_editorial,codigo}'; v_mot := it #>> '{prioridade_editorial,motivo}'; v_sug := v_cod;
  if r.modo = 'previa' and i ->> 'codigo' = 'ja_publicado' and r.config #>> '{exclusividade,sem_diferencial}' = 'baixar_um_nivel' and v_cod in ('A','B')
     and v_mot not in ('ATUALIZACAO_MATERIAL_CRITICA','ATUALIZACAO_MATERIAL_RELEVANTE','CRITICIDADE_CRITICO') then v_sug := case v_cod when 'A' then 'B' else 'C' end; end if;
  return jsonb_build_object('modo', r.modo, 'versao', r.versao, 'config', r.config, 'relevancia', jsonb_build_object('nota', it #> '{decisao,score_valor}'), 'ineditismo', i,
    'prioridade', jsonb_build_object('atual', v_cod, 'com_a_regra', v_sug), 'situacao', app_private.editorial_situacao(p_event_id, r.config),
    'registros', (select coalesce(jsonb_agg(jsonb_build_object('id', a.id, 'tipo', a.tipo, 'descricao', a.descricao, 'url', a.url, 'data_ref', a.data_ref, 'dados', a.dados, 'evidencia_id', a.evidencia_id, 'criada_em', a.criada_em) order by a.criada_em desc, a.id), '[]')
                    from public.apuracao_editorial a where a.event_id = p_event_id and a.retirada_em is null),
    'evidencias', (select coalesce(jsonb_agg(jsonb_build_object('id', v.id, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 160)) order by v.created_at), '[]')
                     from public.evidencias v where v.event_id = p_event_id and not coalesce(v.superseded, false) and coalesce(v.trecho_literal, '') <> ''));
end $f$;
drop function if exists app_private.editorial_andamentos(uuid);
commit;
