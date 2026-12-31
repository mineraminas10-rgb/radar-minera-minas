-- Desfaz 20270133_andamento_por_processo.sql: volta a função de 20270132. Nada foi gravado por ela, então não há dado a preservar.
begin;
do $do$
declare r record;
begin
  for r in select * from (values
    ('app_private.editorial_andamentos(uuid)', array['08c11b167d1720f4e56385d40bda73b8','cd17b2d152dd67fe3f10855cdc10a1f5'])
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
drop function if exists app_private.processo_do_marco(uuid);
commit;
