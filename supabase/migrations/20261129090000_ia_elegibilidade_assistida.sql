-- Elegibilidade assistida: libera M8/M9A ativos para a IA classificar fatos abaixo do piso.
-- Mantém fora de escopo estados editoriais finais e preserva os demais bloqueios pré-IA.
CREATE OR REPLACE FUNCTION public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path TO 'public', 'pg_catalog' AS $function$
DECLARE v jsonb; f jsonb; v_mod text; v_status text;
BEGIN
  v := public.ia_elegibilidade_evento(p_event_id);
  IF v IS NULL OR coalesce(v->>'encontrado','false') <> 'true' THEN RETURN v; END IF;
  f := coalesce(v->'flags','{}'::jsonb);
  v_mod := v->>'modulo'; v_status := v->>'status_editorial';
  IF v_status IN ('descartado','arquivado','publicado','pronto_para_publicar') THEN
    f := f || '{"fora_de_escopo":true}'::jsonb;
  ELSIF v_mod IN ('M8_acidentes_ambientais','M9A_anm_movimentacoes') THEN
    f := f - 'abaixo_do_piso_criticidade' - 'classificacao_provisoria' - 'descartado_por_regra_deterministica';
  END IF;
  v := jsonb_set(v,'{flags}',f,true);
  v := jsonb_set(v,'{elegivel}',to_jsonb(f = '{}'::jsonb),true);
  v := jsonb_set(v,'{regra_pre_ia}',to_jsonb('PRE_IA_CLASSIFICACAO_ASSISTIDA_V1'::text),true);
  RETURN v;
END;
$function$;
CREATE OR REPLACE FUNCTION public.ia_elegibilidade_eventos_para_ia(p_event_ids uuid[])
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path TO 'public', 'pg_catalog' AS $function$
DECLARE v_result jsonb;
BEGIN
  IF coalesce(array_length(p_event_ids,1),0) = 0 OR array_length(p_event_ids,1) > 500 THEN
    RAISE EXCEPTION 'event_ids deve conter de 1 a 500 eventos' USING errcode = '22023';
  END IF;
  SELECT coalesce(jsonb_agg(public.ia_elegibilidade_evento_para_ia(x.event_id) ORDER BY x.ord),'[]'::jsonb)
  INTO v_result
  FROM (
    SELECT DISTINCT ON (u.event_id) u.event_id,u.ord
    FROM unnest(p_event_ids) WITH ORDINALITY AS u(event_id,ord)
    ORDER BY u.event_id,u.ord
  ) x;
  RETURN v_result;
END;
$function$;
REVOKE ALL ON FUNCTION public.ia_elegibilidade_evento_para_ia(uuid) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.ia_elegibilidade_eventos_para_ia(uuid[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.ia_elegibilidade_evento_para_ia(uuid) TO service_role;
GRANT EXECUTE ON FUNCTION public.ia_elegibilidade_eventos_para_ia(uuid[]) TO service_role;
