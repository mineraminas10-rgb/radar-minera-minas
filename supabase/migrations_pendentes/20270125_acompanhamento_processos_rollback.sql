-- Desfaz 20270125_acompanhamento_processos.sql. Recusa se já houver processo acompanhado ou ato registrado: exporte antes.
begin;
do $do$ begin
  if exists (select 1 from public.processos_acompanhados) or exists (select 1 from public.atos_acompanhados) or exists (select 1 from public.reavaliacoes_pos_ia where origem <> 'analise_ia') then raise exception 'rollback_recusado: há acompanhamento registrado'; end if;
end $do$;
drop trigger if exists trg_acompanhamento_config on public.regras_editoriais_carteira;
do $do$ declare v record; begin   -- a versão que só acrescentou o acompanhamento sai e a anterior volta; versão que alguém salvou depois fica
  for v in select * from public.regras_editoriais_carteira r where r.observacao = 'ACOMPANHAMENTO_V1: desligado, para homologação' and r.vigente loop
    delete from public.regras_editoriais_carteira where id = v.id;
    update public.regras_editoriais_carteira set vigente = true where carteira_id = v.carteira_id and versao = v.versao - 1;
  end loop;
end $do$;
drop function app_private.prioridade_de_apuracao(uuid), public.acompanhamento_abrir(uuid), public.acompanhamento_incluir(uuid, text, text, text), public.acompanhamento_decidir(uuid, text, text), public.acompanhamento_ato(uuid, jsonb), public.acompanhamento_ato_retirar(uuid, text),
  public.acompanhamento_agenda(uuid), public.acompanhamento_sugerir(uuid, int), public.acompanhamento_a_ler(uuid), public.acompanhamento_lido(uuid, text),
  public.acompanhamento_reavaliar(uuid, text), app_private.acompanhamento_pedir_reavaliacao(uuid, uuid), app_private.acompanhamento_movimento(uuid, jsonb), app_private.marcos_a_classificar(uuid),
  app_private.ato_relevancia(text, text, boolean), app_private.termos_no_texto(text, jsonb), app_private.acompanhamento_linha(uuid), app_private.acompanhamento_agenda_evento(uuid), app_private.ato_vigencia(uuid), app_private.acompanhamento_avaliar(uuid, jsonb), app_private.acompanhamento_exige_ativo(uuid),
  app_private.acompanhamento_audita(text, uuid, uuid, jsonb), app_private.processos_no_texto(text), app_private.processo_chave(text), app_private.acompanhamento_config(uuid),
  app_private.acompanhamento_confere_config(), app_private.acompanhamento_config_erro(jsonb);
drop table public.reavaliacoes_acompanhamento, public.atos_acompanhados, public.processos_acompanhados;
alter table public.reavaliacoes_pos_ia drop column execucao_ref, drop column origem;
alter table public.reavaliacoes_pos_ia add constraint reavaliacoes_pos_ia_api_execucao_id_fkey foreign key (api_execucao_id) references public.api_execucoes(id);
commit;
