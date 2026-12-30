-- Desfaz 20270102_producao_automatica.sql. Recusa se já houve configuração ou tarefa. Para só parar: carteira_autonomia_salvar(carteira, '{"modo":"desligado"}').
begin;
do $$ begin
  if to_regclass('public.carteira_autonomia') is not null then
    if exists (select 1 from public.carteira_autonomia) or exists (select 1 from public.producao_tarefas) then raise exception 'rollback_recusado: há configuração ou tarefa registrada'; end if;
  end if;
end $$;
drop trigger if exists trg_zy_producao on public.api_execucoes;
drop index if exists public.idx_api_execucoes_tarefa;
drop function if exists public.producao_planejar(uuid), public.producao_reservar(uuid, text, int), public.producao_encerrar(uuid, text, jsonb, uuid), public.producao_texto_simples(uuid),
  public.carteira_autonomia_salvar(uuid, jsonb), public.producao_simular(uuid, jsonb, timestamptz), app_private.producao_autoriza_chamada();
drop function if exists app_private.producao_candidatos(public.carteira_autonomia, timestamptz);
drop function if exists app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz);
drop function if exists app_private.producao_parada(public.carteira_autonomia);
drop table if exists public.producao_tarefas;
drop table if exists public.carteira_autonomia;
drop function if exists app_private.producao_tarefa_imutavel(), app_private.carteira_autonomia_imutavel(), app_private.especialistas_erro(jsonb);
commit;
