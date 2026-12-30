-- Desfaz 20270114_m7_prova_do_item.sql. As provas já registradas ficam: são histórico conferido por uma pessoa.
begin;
drop function if exists public.m7_prova_do_item_retirar(uuid);
drop function if exists public.m7_prova_do_item_registrar(uuid, uuid, text, date, text, text, text);
drop function if exists public.m7_documentos_do_item(uuid);
commit;
