-- APLICADA em produção em 28/12/2026 pelo SQL Editor, com autorização da Raphaela. Não reaplicar. Desfaz com 20261229_funcoes_sem_acesso_anonimo_rollback.sql.
--
-- Por que: no catálogo de produção (28/12/2026, só leitura) cinco funções aceitam execução sem login. Duas rodam com o acesso
-- do dono do banco e respondem, a quem souber o id do evento, se ele tem exceção de revisão e o que impede a publicação:
--   fila_excecao_revisao_ativa(uuid) e fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb)
-- As outras três são funções de gatilho de regras_evento: o gatilho dispara sem que ninguém precise da permissão.
-- O que muda: só anon e o acesso público perdem a execução. authenticated e service_role mantêm nas duas primeiras, porque a
-- fila e a trava de publicação as chamam com a permissão de quem está logado. Nenhum dado, função ou gatilho é alterado.
begin;
revoke execute on function public.fila_excecao_revisao_ativa(uuid),
  public.fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb),
  public.trg_regra_evento_carteira_herda_e_valida(), public.trg_regra_evento_versao_imutavel(), public.trg_regra_evento_auditoria()
  from public, anon;
grant execute on function public.fila_excecao_revisao_ativa(uuid),
  public.fila_bloqueios_por_evento(uuid, text, text, text, text, jsonb, jsonb) to authenticated, service_role;
commit;
