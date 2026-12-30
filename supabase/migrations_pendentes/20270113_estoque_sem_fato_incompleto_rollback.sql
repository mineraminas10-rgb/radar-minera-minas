-- Desfaz 20270113_estoque_sem_fato_incompleto.sql: o estoque volta a contar registro sem titular ou ato identificado.
begin;
do $$
declare d text; f text := 'public.carteira_estoque_elegivel(uuid)';
  de text := E'''fora_da_janela'' end,\n             case when btrim(coalesce(n.titulo_fato, '''')) = '''' or (n.linha).tipo_evento ilike ''indeterminad%'' or n.titulo_fato ilike ''%não identificado%'' then ''fato_incompleto'' end,\n             case when n.tipo = ''candidata'' and exists (select 1 from base p where p.tipo = ''pronta'' and p.fato = n.fato) then ''ja_ha_materia_deste_fato'' end,\n';
  para text := E'''fora_da_janela'' end,\n';
begin
  d := pg_get_functiondef(f::regprocedure);
  if position('fato_incompleto' in d) = 0 then return; end if;   -- já desfeita
  if (length(d) - length(replace(d, de, ''))) / length(de) <> 1 then raise exception 'a função % mudou: revise esta migração', f; end if;
  execute replace(d, de, para);
end $$;
commit;
