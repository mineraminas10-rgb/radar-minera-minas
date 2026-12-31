-- PENDENTE: não aplicada. Exige 20270124_regras_editoriais.sql e 20270125_acompanhamento_processos.sql. Desfaz com 20270132_situacao_sugerida_rollback.sql.
--
-- Situação atual (RAD-109): a tela passa a chegar preenchida com o último andamento que o Radar já guardou em timeline_processual.
--   apuracao_editorial_abrir  devolve também `andamentos`: por processo, o último marco datado, o próximo vencimento, o link e se há marco mais
--                             novo que a última conferência. É só leitura, calculada quando a pessoa abre o caso; nada é gravado e não há IA.
-- Movimentação não é vigência: um andamento diz que o processo andou, não que a decisão vale nem que produziu efeito. Por isso a resposta não
-- traz vigência, e um andamento sugerido NÃO conta como conferência. editorial_situacao, pendências, modo (prévia), nota e status não mudam.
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

create or replace function app_private.editorial_andamentos(p_event uuid) returns jsonb
language sql stable security definer set search_path = pg_catalog, public as $f$
  with ev as (select e.id, e.empresa_id, e.processo, e.url_oficial, e.fonte_id, e.situacao_processual, e.proximo_marco, e.prazo_relevante, (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date as hoje,
                     (select count(*) from app_private.processos_no_texto(e.processo)) > 1 as varios
                from public.events e where e.id = p_event),
  m as (select t.id, t.tipo_marco, t.trecho_literal, t.created_at, coalesce(t.data_marco, t.data_publicacao) as dia, a.fonte, p.processo as proc_acomp,
               coalesce(p.chave, app_private.processo_chave(ev.processo)) as chave, z.url, z.origem
          from ev join public.timeline_processual t on t.event_id = ev.id and coalesce(t.empresa_id, ev.empresa_id) = ev.empresa_id
          left join public.atos_acompanhados a on a.timeline_id = t.id
          left join public.processos_acompanhados p on p.id = a.acompanhado_id
          left join public.evidencias v on v.id = t.evidencia_id
          left join public.documentos d on d.id = v.documento_id
          left join public.sources f on f.id = coalesce(t.source_id, ev.fonte_id)
          left join lateral (select x.url, x.origem from (values (1, t.url_documento, 'ato'), (2, d.url, 'documento'), (3, ev.url_oficial, 'caso'), (4, f.url_base, 'fonte')) x(n, url, origem)
                              where x.url ~ '^https?://' order by x.n limit 1) z on true
         where a.retirado_em is null and coalesce(t.data_marco, t.data_publicacao) is not null),
  ult as (select distinct on (m.chave) m.* from m, ev where m.dia <= ev.hoje and m.tipo_marco <> 'vencimento' order by m.chave, m.dia desc, m.created_at desc, m.id),
  j as (select ult.*, c.data_ref, c.criada_em as conferida_em, (select min(x.dia) from m x, ev where x.chave = ult.chave and x.tipo_marco = 'vencimento' and x.dia >= ev.hoje) as prazo
          from ult left join lateral (select a.data_ref, a.criada_em from public.apuracao_editorial a where a.event_id = p_event and a.tipo = 'situacao' and a.retirada_em is null
                                        and app_private.processo_chave(a.dados ->> 'processo') = ult.chave order by a.criada_em desc, a.id desc limit 1) c on true)
  select jsonb_build_object(
    'processos', (select coalesce(jsonb_agg(jsonb_build_object('marco_id', j.id, 'processo', coalesce(j.proc_acomp, case when not ev.varios then nullif(btrim(ev.processo), '') end), 'varios_processos', j.proc_acomp is null and ev.varios,
        'tipo', j.tipo_marco, 'andamento', nullif(btrim(j.trecho_literal), ''), 'data', j.dia, 'url', j.url, 'url_origem', j.origem, 'prazo', j.prazo, 'so_sinaliza', coalesce(j.fonte in ('noticia_institucional','imprensa'), false),
        'conferencia', case when j.conferida_em is null then 'sem_conferencia' when j.dia > j.data_ref or (j.dia = j.data_ref and j.created_at > j.conferida_em) then 'andamento_novo' else 'ja_conferido' end) order by j.dia desc, j.chave), '[]') from j, ev),
    'anotado', (select jsonb_strip_nulls(jsonb_build_object('situacao', nullif(btrim(situacao_processual), ''), 'proximo_marco', nullif(btrim(proximo_marco), ''), 'prazo', nullif(btrim(prazo_relevante), ''))) from ev)) $f$;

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
    'prioridade', jsonb_build_object('atual', v_cod, 'com_a_regra', v_sug), 'situacao', app_private.editorial_situacao(p_event_id, r.config), 'andamentos', app_private.editorial_andamentos(p_event_id),
    'registros', (select coalesce(jsonb_agg(jsonb_build_object('id', a.id, 'tipo', a.tipo, 'descricao', a.descricao, 'url', a.url, 'data_ref', a.data_ref, 'dados', a.dados, 'evidencia_id', a.evidencia_id, 'criada_em', a.criada_em) order by a.criada_em desc, a.id), '[]')
                    from public.apuracao_editorial a where a.event_id = p_event_id and a.retirada_em is null),
    'evidencias', (select coalesce(jsonb_agg(jsonb_build_object('id', v.id, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 160)) order by v.created_at), '[]')
                     from public.evidencias v where v.event_id = p_event_id and not coalesce(v.superseded, false) and coalesce(v.trecho_literal, '') <> ''));
end $f$;

revoke all on function app_private.editorial_andamentos(uuid) from public, anon, authenticated;
commit;
