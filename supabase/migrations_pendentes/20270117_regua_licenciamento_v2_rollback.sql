-- Desfaz 20270117: religa a versão 1 dos quatro textos e devolve o dossiê anterior. A versão 2 fica guardada, desligada.
begin;
update public.carteira_ia set vigente = false where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and vigente and observacao = 'REGUA_LICENCIAMENTO_V2 — relevância comprovada, potencial ou indeterminada';
update public.carteira_ia a set vigente = true where a.carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and a.modulo in ('m1','m5','m6','m7') and a.versao = 1
  and not exists (select 1 from public.carteira_ia x where x.carteira_id = a.carteira_id and x.modulo = a.modulo and x.vigente);
create or replace function public.ia_dossie_evento(p_event_id uuid, p_max_evidencias int default 12) returns jsonb
language plpgsql security definer set search_path = public, pg_catalog as $$
declare ev record; ev_json jsonb;
begin
  select id, empresa_id, carteira_id, execucao_criacao_id, modulo::text as modulo, id_evento, tipo_evento, titulo_fato, resumo_factual,
         empresa, cnpj, municipio, atividade, decisao, processo, data_evento, data_publicacao, url_oficial, estrutura, instrumento,
         empreendimento, status_editorial::text as status_editorial, revisao_humana
    into ev from public.events where id = p_event_id;
  if not found then return null; end if;
  select coalesce(jsonb_agg(jsonb_build_object('n', r.rn, 'campo', r.campo_sustentado, 'tipo', r.tipo, 'trecho', r.trecho, 'pagina_secao', r.pagina_secao) order by r.rn), '[]'::jsonb)
    into ev_json
  from (
    select row_number() over (order by d.prio, d.created_at, d.id) as rn, d.campo_sustentado, d.tipo, left(d.trecho_literal, 700) as trecho, d.pagina_secao
    from (
      select distinct on (v.campo_sustentado, v.trecho_literal) v.id, v.created_at, v.campo_sustentado, v.tipo_afirmacao::text as tipo,
             v.trecho_literal, v.pagina_secao,
             case when v.campo_sustentado in ('verbo_decisorio_literal', 'evento_tipo', 'descricao_tipo_evento') then 0 else 1 end as prio
      from public.evidencias v
      where v.event_id = p_event_id and not coalesce(v.superseded, false) and v.trecho_literal is not null and length(trim(v.trecho_literal)) > 0
      order by v.campo_sustentado, v.trecho_literal, v.created_at
    ) d
    order by d.prio, d.created_at, d.id
    limit greatest(1, least(coalesce(p_max_evidencias, 12), 20))
  ) r;
  return jsonb_build_object(
    'event_id', ev.id, 'empresa_id', ev.empresa_id, 'carteira_id', ev.carteira_id, 'execucao_criacao_id', ev.execucao_criacao_id,
    'modulo', ev.modulo, 'id_evento', ev.id_evento,
    'evento', jsonb_build_object(
      'tipo_evento', ev.tipo_evento, 'titulo_fato', ev.titulo_fato, 'resumo_factual', ev.resumo_factual, 'empresa', ev.empresa, 'cnpj', ev.cnpj,
      'municipio', ev.municipio, 'atividade', ev.atividade, 'decisao', ev.decisao, 'processo', ev.processo, 'data_evento', ev.data_evento,
      'data_publicacao', ev.data_publicacao, 'url_oficial', ev.url_oficial, 'estrutura', ev.estrutura, 'instrumento', ev.instrumento,
      'empreendimento', ev.empreendimento),
    'evidencias', ev_json);
end $$;
commit;
