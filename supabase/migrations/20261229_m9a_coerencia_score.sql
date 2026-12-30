-- M9A-COERENCIA-V1 — já aplicada em produção em 29/12/2026.
-- Migração apenas da proteção prospectiva. NÃO reexecuta nem recalcula o lote histórico.
BEGIN;
create or replace function app_private.m9a_coerencia_nota_preliminar() returns trigger language plpgsql security invoker set search_path = pg_catalog as $fn$
begin
  -- Consome a decisão editorial já registrada; não introduz pesos nem classifica atos.
  if new.estagio = 'preliminar' and new.versao_score like 'SCORE-M9A-%' and new.score_relevancia is null
     and new.componentes #>> '{elegibilidade_fila_editorial,selecionavel}' = 'false'
     and new.componentes #>> '{elegibilidade_fila_editorial,motivo}' = 'ato_de_titularidade_sem_impacto_publico_explicito'
     and (coalesce(new.score_normalizado,0)>0 or coalesce(new.score_bruto,0)>0 or new.prioridade::text in ('A','B','C')) then
    new.componentes := coalesce(new.componentes,'{}'::jsonb) || jsonb_build_object(
      'nota_preliminar_original', jsonb_build_object('score_bruto',new.score_bruto,'score_normalizado',new.score_normalizado,'prioridade',new.prioridade,'componentes',new.componentes,'gatilhos_aplicados',new.gatilhos_aplicados,'redutores_aplicados',new.redutores_aplicados,'piso_aplicado',new.piso_aplicado,'teto_aplicado',new.teto_aplicado,'justificativa_score',new.justificativa_score),
      'score_m9a',0,'score_normalizado_carteira',0,'prioridade_m9a','D','prioridade_carteira','D','faixa','D',
      'justificativa',jsonb_build_array('Ato de titularidade sem impacto publico explicito; nota preliminar zerada, sem concluir ausencia de impacto.'),
      'correcao_coerencia','M9A-COERENCIA-V1');
    new.score_bruto := 0; new.score_normalizado := 0; new.prioridade := 'D';
    new.gatilhos_aplicados := null; new.redutores_aplicados := null; new.piso_aplicado := null; new.teto_aplicado := 0;
    new.justificativa_score := 'Coerencia M9A: nota preliminar zero pela inelegibilidade registrada; apuracao permanece possivel.';
  end if;
  return new;
end; $fn$;
revoke all on function app_private.m9a_coerencia_nota_preliminar() from public;
drop trigger if exists trg_m9a_coerencia_nota_preliminar on public.event_scores;
create trigger trg_m9a_coerencia_nota_preliminar before insert on public.event_scores for each row execute function app_private.m9a_coerencia_nota_preliminar();
COMMIT;

-- Evidência da correção pontual (somente leitura):
-- 86 notas novas, 86 originais preservadas, 81 eventos em apuração, nenhum pré-release/status/CRIT final alterado.
-- A fila confirmou SCORE_PROVISORIO 0.00, não decisório, em todos.
-- Original associado por componentes #>> '{correcao_historica,score_anterior_id}'.
-- Lote M9A-86-20261229; restauração requer autorização específica; não apagar linhas históricas.
-- Para retirar SOMENTE a trava, em transação autorizada:
-- DROP TRIGGER trg_m9a_coerencia_nota_preliminar ON public.event_scores;
-- DROP FUNCTION app_private.m9a_coerencia_nota_preliminar();

