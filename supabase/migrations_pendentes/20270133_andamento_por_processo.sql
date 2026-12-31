-- PENDENTE: não aplicada. Exige 20270132_situacao_sugerida.sql. Desfaz com 20270133_andamento_por_processo_rollback.sql.
--
-- Casos com vários processos (RAD-012, RAD-109): cada andamento passa a dizer de qual processo é, e a tela mostra o último de cada um. O caso
-- continua um só, com a linha do tempo inteira: nada é dividido, regravado ou reprocessado. Só leitura, quando a pessoa abre o caso; sem IA.
-- O processo de cada ato já está guardado. Ordem de busca, da prova mais direta para a menos direta:
--   1. o número escrito no próprio texto do ato, se for um só dos processos do caso;
--   2. o processo anotado pelo coletor na evidência do ato (`resumo_extraido` = "Processo ...", gravado a partir deste PR);
--   3. a planilha da ANM: o coletor grava, em sequência, a evidência `processo` e a `evento_tipo` de cada ato. A `processo` imediatamente
--      anterior à evidência do marco é a daquele ato. Só vale para marco ligado a evidência `evento_tipo` da planilha.
-- Atribuição ambígua fica `nao_confirmada`, sem processo preenchido: num caso com vários processos sem nenhuma das três provas; quando o texto do
-- ato e o coletor apontam processos diferentes; ou quando o processo do ato não está na lista do caso (o número é mostrado, com o aviso).
-- Nunca se escolhe um por aproximação.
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

create or replace function app_private.processo_do_marco(p_marco uuid) returns table (processo text, chave text, conflito boolean)
language sql stable security definer set search_path = pg_catalog, public as $f$
  with t as (select tl.event_id, tl.trecho_literal, e.processo as do_caso, v.resumo_extraido, v.campo_sustentado, v.metodo_extracao, v.created_at as em
               from public.timeline_processual tl join public.events e on e.id = tl.event_id left join public.evidencias v on v.id = tl.evidencia_id and v.event_id = tl.event_id where tl.id = p_marco),
  noc as (select n.processo, n.chave from t, app_private.processos_no_texto(t.do_caso) n),
  tx as (select n.processo, n.chave from t, app_private.processos_no_texto(t.trecho_literal) n where n.chave in (select noc.chave from noc)),
  c as (select 1 as o, min(tx.processo) as processo from tx having count(*) = 1
        union all select 2, btrim(substr(t.resumo_extraido, 10)) from t where t.resumo_extraido like 'Processo %'
        union all select 3, (select btrim(x.trecho_literal) from public.evidencias x where x.event_id = t.event_id and x.campo_sustentado = 'processo' and x.metodo_extracao = 'planilha_scm' and x.created_at <= t.em order by x.created_at desc, x.id limit 1)
                    from t where t.campo_sustentado = 'evento_tipo' and t.metodo_extracao = 'planilha_scm'),
  k as (select c.o, c.processo, app_private.processo_chave(c.processo) as chave from c where coalesce(c.processo, '') <> '')
  select case when n = 1 then p end, case when n = 1 then ch else 'CONFLITO' end, n > 1
    from (select count(distinct k.chave) as n, (array_agg(k.processo order by k.o))[1] as p, min(k.chave) as ch from k) z where n > 0 $f$;

create or replace function app_private.editorial_andamentos(p_event uuid) returns jsonb
language sql stable security definer set search_path = pg_catalog, public as $f$
  with ev as (select e.id, e.empresa_id, e.processo, e.url_oficial, e.fonte_id, e.situacao_processual, e.proximo_marco, e.prazo_relevante, (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date as hoje,
                     (select count(*) from app_private.processos_no_texto(e.processo)) > 1 as varios
                from public.events e where e.id = p_event),
  m as (select t.id, t.tipo_marco, t.trecho_literal, t.created_at, coalesce(t.data_marco, t.data_publicacao) as dia, a.fonte, coalesce(p.processo, i.processo) as proc_acomp, p.id is null as do_marco, p.id is null and coalesce(i.conflito, false) as conflito,
               coalesce(p.chave, i.chave, app_private.processo_chave(ev.processo)) as chave, z.url, z.origem
          from ev join public.timeline_processual t on t.event_id = ev.id and coalesce(t.empresa_id, ev.empresa_id) = ev.empresa_id
          left join public.atos_acompanhados a on a.timeline_id = t.id
          left join public.processos_acompanhados p on p.id = a.acompanhado_id
          left join public.evidencias v on v.id = t.evidencia_id
          left join public.documentos d on d.id = v.documento_id
          left join public.sources f on f.id = coalesce(t.source_id, ev.fonte_id)
          left join lateral app_private.processo_do_marco(t.id) i on true
          left join lateral (select x.url, x.origem from (values (1, t.url_documento, 'ato'), (2, d.url, 'documento'), (3, ev.url_oficial, 'caso'), (4, f.url_base, 'fonte')) x(n, url, origem)
                              where x.url ~ '^https?://' order by x.n limit 1) z on true
         where a.retirado_em is null and coalesce(t.data_marco, t.data_publicacao) is not null),
  ult as (select distinct on (m.chave) m.* from m, ev where m.dia <= ev.hoje and m.tipo_marco <> 'vencimento' order by m.chave, m.dia desc, m.created_at desc, m.id),
  j as (select ult.*, c.data_ref, c.criada_em as conferida_em, (select min(x.dia) from m x, ev where x.chave = ult.chave and x.tipo_marco = 'vencimento' and x.dia >= ev.hoje) as prazo
          from ult left join lateral (select a.data_ref, a.criada_em from public.apuracao_editorial a where a.event_id = p_event and a.tipo = 'situacao' and a.retirada_em is null
                                        and app_private.processo_chave(a.dados ->> 'processo') = ult.chave order by a.criada_em desc, a.id desc limit 1) c on true)
  select jsonb_build_object(
    'processos', (select coalesce(jsonb_agg(jsonb_build_object('marco_id', j.id, 'processo', coalesce(j.proc_acomp, case when not ev.varios and not j.conflito then nullif(btrim(ev.processo), '') end), 'varios_processos', j.proc_acomp is null and ev.varios,
        'fora_da_lista', x.fora, 'conflito', j.conflito, 'atribuicao', case when x.fora or j.conflito or (j.proc_acomp is null and ev.varios) then 'nao_confirmada' else 'confirmada' end,
        'tipo', j.tipo_marco, 'andamento', nullif(btrim(j.trecho_literal), ''), 'data', j.dia, 'url', j.url, 'url_origem', j.origem, 'prazo', j.prazo, 'so_sinaliza', coalesce(j.fonte in ('noticia_institucional','imprensa'), false),
        'conferencia', case when j.conferida_em is null then 'sem_conferencia' when j.dia > j.data_ref or (j.dia = j.data_ref and j.created_at > j.conferida_em) then 'andamento_novo' else 'ja_conferido' end) order by j.dia desc, j.chave), '[]') from j, ev, lateral (select j.do_marco and j.proc_acomp is not null and j.chave <> app_private.processo_chave(ev.processo) and j.chave not in (select n.chave from app_private.processos_no_texto(ev.processo) n) as fora) x),
    'anotado', (select jsonb_strip_nulls(jsonb_build_object('situacao', nullif(btrim(situacao_processual), ''), 'proximo_marco', nullif(btrim(proximo_marco), ''), 'prazo', nullif(btrim(prazo_relevante), ''))) from ev)) $f$;

revoke all on function app_private.processo_do_marco(uuid) from public, anon, authenticated;
commit;
