-- APLICADA em produção em 28/12/2026, com autorização da Raphaela. Desfaz com 20261228_views_respeitam_acesso_rollback.sql.
--
-- Por que: em 28/12/2026 (leitura do catálogo de produção) duas views rodam com o acesso do dono do banco, que ignora o RLS,
-- e o papel anon pode ler as duas. Com a chave pública do site dá para ler, sem login e de todas as empresas:
--   vw_card_editor              título, score, justificativa e situação editorial de cada evento
--   vw_hierarquia_configuracao  empresas, carteiras, fontes e regras
-- O que muda: as duas passam a obedecer ao RLS de quem consulta, e anon perde o acesso a elas.
-- Nenhum registro, tabela ou policy é alterado. O index.html não usa nenhuma das duas.
begin;
alter view public.vw_card_editor set (security_invoker = true);
alter view public.vw_hierarquia_configuracao set (security_invoker = true);
revoke all on public.vw_card_editor, public.vw_hierarquia_configuracao from anon;
revoke insert, update, delete, truncate, references, trigger
  on public.vw_card_editor, public.vw_hierarquia_configuracao from authenticated;
commit;
