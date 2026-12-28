-- PENDENTE: não aplicada em produção. Desfaz com 20261229_empresas_sem_leitura_anonima_rollback.sql.
--
-- Por que: a policy listar_empresas_ativas deixa qualquer pessoa, sem login, ler id, nome, slug e data de cadastro das empresas ativas.
-- Conferido em 28/12/2026: neste repositório não há tela de cadastro, e as quatro consultas a "empresas" do index.html
-- acontecem depois do login. Quem está logado continua lendo por empresas_select_acesso.
-- Antes de aplicar: confirmar que nenhum outro site ou formulário fora deste repositório usa essa lista sem login.
begin;
drop policy if exists listar_empresas_ativas on public.empresas;
revoke all on public.empresas from anon;
commit;
