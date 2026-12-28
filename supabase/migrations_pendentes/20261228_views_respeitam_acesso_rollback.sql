-- Volta as views ao estado lido em produção em 28/12/2026. ATENÇÃO: reabre a leitura sem login das duas views.
begin;
alter view public.vw_card_editor reset (security_invoker);
alter view public.vw_hierarquia_configuracao reset (security_invoker);
grant all on public.vw_card_editor, public.vw_hierarquia_configuracao to anon, authenticated;
commit;
