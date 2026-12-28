-- Desfaz 20261229_funcoes_sem_acesso_anonimo.sql. ATENÇÃO: reabre a execução sem login; usar só se a fila parar por causa dela.
begin;
grant execute on function public.fila_excecao_revisao_ativa(uuid),
  public.fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb),
  public.trg_regra_evento_carteira_herda_e_valida(), public.trg_regra_evento_versao_imutavel(), public.trg_regra_evento_auditoria()
  to public, anon;
commit;
