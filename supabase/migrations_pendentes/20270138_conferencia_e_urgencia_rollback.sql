-- Desfaz 20270138_conferencia_e_urgencia.sql: a conta e a tela voltam a 20270136. Não apaga marcação, evidência nem nota.
-- Recusa se alguém já conferiu alguma marcação, para não perder a resposta.
begin;
do $do$
begin
  if not md5((select prosrc from pg_proc where oid = 'app_private.licenciamento_calcular(uuid)'::regprocedure)) = any (array['6ae7641354e8b268678d6c250e57c7a3','0577dcb3a45b5b981b7633528d811060']) then raise exception 'a função licenciamento_calcular mudou: revise esta migração'; end if;
  if not md5((select prosrc from pg_proc where oid = 'public.licenciamento_prova_abrir(uuid)'::regprocedure)) = any (array['47af2011366d1395b051d308473fa9f9','ff5dcdee6fbceabf729923fce6854152']) then raise exception 'a função licenciamento_prova_abrir mudou: revise esta migração'; end if;
end $do$;
do $do$ begin
  if exists (select 1 from public.licenciamento_marcacoes where conferencia is not null) then raise exception 'rollback_recusado: já existe marcação conferida'; end if;
end $do$;
create or replace function app_private.licenciamento_calcular(p_event uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare e record; r record; b record; cfg jsonb; campos jsonb; v_gat jsonb; v_red jsonb; v_ajuste numeric; v_pontos numeric := 0; v_base numeric; v_prior text; v_provas jsonb; v_grau text; v_total int;
begin
  select id, empresa_id, carteira_id, classe, atividade, regra_evento_id, regra_evento_versao into e from public.events where id = p_event;
  select id, versao, config_json, status_homologacao into r from public.regras_evento where id = e.regra_evento_id and versao = e.regra_evento_versao and carteira_id = e.carteira_id;
  if not found or r.config_json #> '{pontuacao,impacto,graus}' is null then return jsonb_build_object('situacao', 'sem_regra', 'pontos', 0); end if;
  cfg := r.config_json -> 'pontuacao';
  if coalesce(jsonb_array_length(cfg -> 'tetos'), 0) + coalesce(jsonb_array_length(cfg -> 'pisos'), 0) > 0 then
    raise exception 'regra com teto ou piso ainda não é calculada no licenciamento' using errcode = 'feature_not_supported'; end if;
  select banda_a_min as a, banda_b_min as b, banda_c_min as c into b from public.carteiras where id = e.carteira_id and empresa_id = e.empresa_id;
  campos := jsonb_build_object('classe', e.classe, 'atividade', e.atividade);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_gat from jsonb_array_elements(coalesce(cfg -> 'gatilhos', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_red from jsonb_array_elements(coalesce(cfg -> 'redutores', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce((cfg ->> 'base')::numeric, 0) + coalesce(sum(value::numeric), 0) into v_ajuste from (select value from jsonb_each_text(v_gat) union all select value from jsonb_each_text(v_red)) z;
  v_ajuste := least((cfg #>> '{impacto,ajuste_maximo}')::numeric, v_ajuste);
  select count(*), coalesce(jsonb_agg(jsonb_build_object('marcacao', m.id, 'tipo', m.tipo, 'grau', m.grau, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 300)) order by m.marcada_em, m.id), '[]'),
         max((cfg #>> array['impacto','graus',m.grau])::numeric), (array_agg(m.grau order by (cfg #>> array['impacto','graus',m.grau])::numeric desc, m.marcada_em))[1]
    into v_total, v_provas, v_base, v_grau
    from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id and not coalesce(v.superseded, false)
    join public.documentos d on d.id = m.documento_id and not coalesce(d.superseded, false)
   where m.event_id = e.id and m.retirada_em is null and m.ocorrencia = 'constatado' and m.do_empreendimento = 'sim' and m.novidade;
  if v_total > 0 then v_pontos := greatest(0, least(100, v_base + v_ajuste)); end if;
  v_prior := case when v_pontos >= b.a then 'A' when v_pontos >= b.b then 'B' when v_pontos >= b.c then 'C' else 'D' end;
  return jsonb_build_object('situacao', case when v_total > 0 then 'comprovado' else 'a_apurar' end, 'pontos', v_pontos, 'prioridade', v_prior, 'grau', v_grau, 'pontos_do_grau', coalesce(v_base, 0),
    'ajuste', case when v_total > 0 then v_ajuste else 0 end, 'gatilhos', v_gat, 'redutores', v_red, 'provas', v_provas, 'regra_homologada', r.status_homologacao = 'homologada',
    'regra_id', r.id, 'regra_versao', r.versao, 'versao_score', 'PROVA-' || (r.config_json ->> 'chave') || '-v' || r.versao,
    'na_fila', coalesce((r.config_json #> '{encaminhamento,prioridades_fila}') ? v_prior, false), 'ia', r.config_json #>> '{encaminhamento,ia}');
end $f$;

create or replace function public.licenciamento_prova_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  perform app_private.licenciamento_evento(p_event_id);
  return jsonb_build_object(
    'documentos', (select coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'url', d.url, 'tipo', d.tipo, 'data_documento', d.data_documento) order by array_position(array['parecer_tecnico','relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'], d.tipo) nulls last, d.created_at, d.id), '[]')
      from public.documentos d join public.events e on e.id = d.event_id and e.empresa_id = d.empresa_id where d.event_id = p_event_id and not coalesce(d.superseded, false) and app_private.licenciamento_documento_serve(d.tipo, d.url)),
    'marcacoes', (select coalesce(jsonb_agg(jsonb_build_object('id', m.id, 'documento_id', m.documento_id, 'pagina', v.pagina_secao, 'trecho', v.trecho_literal, 'ocorrencia', m.ocorrencia, 'do_empreendimento', m.do_empreendimento,
        'novidade', m.novidade, 'tipo', m.tipo, 'grau', m.grau, 'marcada_em', m.marcada_em) order by m.marcada_em, m.id), '[]')
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.event_id = p_event_id and m.retirada_em is null),
    'situacoes', '["constatado","risco","previsao","autorizado","alegacao"]'::jsonb,
    'sugestoes', app_private.licenciamento_sugestoes(p_event_id),
    'prioridade_apuracao', app_private.licenciamento_prioridade_apuracao(p_event_id),
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;

drop trigger if exists trg_prova_impacto_config on public.regras_editoriais_carteira;
drop function public.licenciamento_prova_conferir(uuid, text, uuid, text, text, uuid, date, text), app_private.prova_impacto_confere_config(), app_private.licenciamento_urgencia(uuid), app_private.licenciamento_retencao(uuid, jsonb), app_private.licenciamento_evidencias_do_caso(uuid, jsonb),
  app_private.licenciamento_prova_nexo(text, text), app_private.licenciamento_situacao_da_data(text, jsonb), app_private.licenciamento_datas_do_trecho(text, date), app_private.licenciamento_maior_data(text, date), app_private.prova_impacto_config(uuid);
alter table public.licenciamento_marcacoes drop column conferencia, drop column nexo_evidencia_id, drop column nexo_fundamento, drop column desdobramento_data, drop column desdobramento_data_origem, drop column consequencia, drop column desdobramento_evidencia_id;
commit;
