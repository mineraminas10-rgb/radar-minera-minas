-- Desfaz 20270136_prioridade_de_apuracao.sql: a tela volta a 20270134. Não apaga marcação, evidência nem nota.
-- Se alguém salvou outra versão da regra depois, ela fica, e só o bloco prioridade_apuracao deixa de ser lido.
begin;
do $do$
begin
  if not md5((select prosrc from pg_proc where oid = 'public.licenciamento_prova_abrir(uuid)'::regprocedure)) = any (array['3b4d568f58bbae924a7ed7b29e8000ea','47af2011366d1395b051d308473fa9f9']) then raise exception 'a função licenciamento_prova_abrir mudou: revise esta migração'; end if;
end $do$;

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
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;

drop trigger if exists trg_prioridade_apuracao_config on public.regras_editoriais_carteira;
do $do$ declare v record; begin
  for v in select * from public.regras_editoriais_carteira where observacao = 'PRIORIDADE_APURACAO_V1: desligada, para homologação' and vigente loop
    delete from public.regras_editoriais_carteira where id = v.id;
    update public.regras_editoriais_carteira set vigente = true where carteira_id = v.carteira_id and versao = v.versao - 1;
  end loop;
end $do$;
drop function app_private.licenciamento_prioridade_apuracao(uuid), app_private.licenciamento_sinal(jsonb, jsonb), app_private.licenciamento_supressao(text, jsonb), app_private.licenciamento_maior_medida(text, text), app_private.licenciamento_termos_afirmados(text, jsonb),
  app_private.prioridade_apuracao_confere_config(), app_private.prioridade_apuracao_config_erro(jsonb);
commit;
