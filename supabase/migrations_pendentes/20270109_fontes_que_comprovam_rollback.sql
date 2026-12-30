-- Desfaz 20270109_fontes_que_comprovam.sql. As notas já recalculadas ficam; a reavaliação dessas fontes para.
begin;
update public.sources set pode_comprovar = false
 where id in ('cda24b27-5a09-4b44-87f1-daa1100608d7', '0beecf35-fb53-49b7-a2ca-1a503c51911e');
commit;
