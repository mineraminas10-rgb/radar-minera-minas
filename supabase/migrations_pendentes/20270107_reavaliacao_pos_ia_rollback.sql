-- Desfaz 20270107_reavaliacao_pos_ia.sql. As notas gravadas ficam: são histórico de event_scores.
-- Recusa enquanto houver reavaliação registrada. Para só parar o consumo, basta desligar RADAR_REAVALIACAO_POS_IA; para só
-- parar de criar tarefas, remover trg_reavaliacao_pos_ia. Exige desfazer antes 20270108_fila_e_estoque_pos_ia.sql.
begin;
do $$ begin
  if to_regclass('public.reavaliacoes_pos_ia') is not null then
    if exists (select 1 from public.reavaliacoes_pos_ia) then raise exception 'rollback_recusado: há reavaliações registradas'; end if;
  end if;
end $$;
drop trigger if exists trg_reavaliacao_pos_ia on public.api_execucoes;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia on public.evidencias;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia_m8 on public.revisoes_humanas_criticidade;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia_regra on public.regras_evento;
drop function if exists public.reavaliacao_pos_ia_concluir(uuid,uuid,text,text,uuid[],jsonb,uuid[]);
drop function if exists public.reavaliacao_pos_ia_reservar(uuid);
drop function if exists app_private.enfileirar_reavaliacao_pos_ia();
drop function if exists app_private.reabrir_reavaliacao_pos_ia();
drop function if exists app_private.reabrir_reavaliacao_pos_ia_m8();
drop function if exists app_private.reabrir_reavaliacao_pos_ia_regra();
drop view if exists public.v_m9a_duplicidades_pos_ia;
drop table if exists public.reavaliacoes_pos_ia;
drop function if exists app_private.nota_base_pos_ia(uuid);
drop function if exists app_private.ordem_da_nota(numeric, text);
commit;
