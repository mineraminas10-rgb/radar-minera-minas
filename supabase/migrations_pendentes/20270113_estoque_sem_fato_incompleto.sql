-- PENDENTE: não aplicada. Exige 20270108_fila_e_estoque_pos_ia.sql. Desfaz com 20270113_estoque_sem_fato_incompleto_rollback.sql.
--
-- O estoque elegível contava registro que não diz quem ou o quê ("titular não identificado", tipo "indeterminado"), que a
-- produção automática já recusa. Passa a valer a mesma regra nas duas pontas:
--   fato_incompleto            registro sem titular ou sem ato identificado: fica fora, com o motivo na tela
--   ja_ha_materia_deste_fato   candidata que repete (título, processo e data) uma matéria já pronta: não entra na reposição
-- Só muda leitura: nenhum evento, texto, nota ou status é alterado. Repetição apontada por pessoa continua em
-- evento_ressalva_estoque_registrar(..., 'fato_repetido'), que não apaga nem funde e pode ser retirada.
begin;
do $$
declare d text; f text := 'public.carteira_estoque_elegivel(uuid)';
  de text := E'''fora_da_janela'' end,\n';
  para text := E'''fora_da_janela'' end,\n             case when btrim(coalesce(n.titulo_fato, '''')) = '''' or (n.linha).tipo_evento ilike ''indeterminad%'' or n.titulo_fato ilike ''%não identificado%'' then ''fato_incompleto'' end,\n             case when n.tipo = ''candidata'' and exists (select 1 from base p where p.tipo = ''pronta'' and p.fato = n.fato) then ''ja_ha_materia_deste_fato'' end,\n';
begin
  d := pg_get_functiondef(f::regprocedure);
  if position('fato_incompleto' in d) > 0 then return; end if;   -- já aplicada
  if (length(d) - length(replace(d, de, ''))) / length(de) <> 1 then raise exception 'a função % mudou: revise esta migração', f; end if;
  execute replace(d, de, para);
end $$;
commit;
