-- Desfaz só a parte do site. As decisões já gravadas ficam. Antes, volte a tela para a versão anterior.
begin;
drop trigger trg_registrar_decisao_editorial on public.events;
drop function app_private.registrar_decisao_editorial, public.decisao_editorial_registrar, public.motivos_editoriais;
commit;
