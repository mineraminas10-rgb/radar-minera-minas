-- O score ordena e prioriza a fila; não exclui eventos de análise ou geração de rascunho.
-- Preserva as travas de status editorial decidido, autorização, revisão humana e publicação.

begin;

update public.fila_parametros
set parametros = jsonb_set(
      jsonb_set(coalesce(parametros, '{}'::jsonb), '{prioridades_sem_pre_release}', '[]'::jsonb, true),
      '{bloqueia_ia_sem_score}', 'false'::jsonb, true
    ),
    observacao = concat_ws(' · ', nullif(observacao, ''), 'Score/prioridade ordena; não exclui IA nem pré-release')
where vigente;

create or replace function public.fila_decisao_score(p_event_id uuid) returns jsonb
language plpgsql stable security invoker set search_path = public, pg_catalog as $$
declare
  prm jsonb := public.fila_parametros_vigentes();
  corte numeric := coalesce((prm ->> 'score_corte')::numeric, 40);
  fortes text[] := array(select jsonb_array_elements_text(coalesce(prm -> 'niveis_gatilho_forte',
                     '["CRITICO","ALTA","POTENCIAL_CRITICO_PENDENTE_EVIDENCIA","POTENCIAL_ALTA_PENDENTE_EVIDENCIA"]'::jsonb)));
  trava text[] := array(select jsonb_array_elements_text(coalesce(prm -> 'status_com_trava_editorial',
                     '["pronto_para_publicar","publicado","arquivado","descartado"]'::jsonb)));
  ev record; sc record; calc numeric; v numeric; decisorio boolean := false; estagio text; motivo text := 'PENDENTE_DE_SCORE';
  crit text; sit text; regra text; mot text;
begin
  select id, status_editorial::text as st into ev from public.events where id = p_event_id;
  if not found then return null; end if;
  select s.score_relevancia, s.score_normalizado, s.score_bruto, s.estagio, s.versao_score, s.componentes into sc
    from public.event_scores s where s.event_id = p_event_id order by s.vigente desc nulls last, s.created_at desc nulls last limit 1;
  if found then
    estagio := sc.estagio; crit := sc.componentes ->> 'criticidade';
    calc := coalesce(sc.score_normalizado, sc.score_bruto);
    if sc.score_relevancia is not null then
      v := sc.score_relevancia; decisorio := true; estagio := coalesce(estagio, 'editorial'); motivo := 'SCORE_RELEVANCIA_EDITORIAL';
    elsif calc is not null and sc.estagio = 'final' then
      v := calc; decisorio := true; estagio := 'final'; motivo := 'SCORE_FINAL_HOMOLOGADO';
    elsif calc is not null then
      v := calc; decisorio := false; estagio := coalesce(estagio, 'preliminar'); motivo := 'SCORE_PRELIMINAR_NAO_DECISORIO';
    end if;
  end if;

  if not decisorio then
    sit := case when v is null then 'PENDENTE_DE_SCORE' else 'SCORE_PROVISORIO' end;
  elsif crit = any(fortes) and v < corte then
    sit := 'SCORE_BAIXO_COM_GATILHO_FORTE'; regra := 'SCORE_MENOR_40'; mot := 'SCORE_BAIXO_COM_GATILHO_FORTE';
  elsif ev.st = any(trava) and v < corte then
    sit := 'FORA_DA_SELECAO_MANTIDO_POR_TRAVA'; regra := 'SCORE_MENOR_40'; mot := 'TRAVA_EDITORIAL_JA_APLICADA';
  else
    sit := 'NA_SELECAO';
    if v < corte then regra := 'SCORE_MENOR_40'; mot := 'PRIORIDADE_BAIXA'; end if;
  end if;

  return jsonb_build_object('event_id', p_event_id, 'score_valor', v, 'score_decisorio', decisorio, 'score_estagio', estagio,
    'score_versao', sc.versao_score, 'score_motivo', motivo, 'criticidade', crit, 'situacao', sit, 'regra', regra, 'motivo', mot);
end $$;

create or replace function public.fila_bloqueios_core(p_pre_release text, p_status_atual text, p_revisao text, p_acao text,
                                                      p_decisao jsonb, p_comp jsonb) returns jsonb
language plpgsql stable security invoker set search_path = public, pg_catalog as $$
declare r jsonb := '[]'::jsonb;
begin
  if coalesce(btrim(p_pre_release), '') = '' then r := r || to_jsonb('sem pré-release'::text); end if;
  if jsonb_typeof(p_comp -> 'pendencias_bloqueantes') = 'array' and jsonb_array_length(p_comp -> 'pendencias_bloqueantes') > 0 then
    r := r || to_jsonb('pendência editorial bloqueante'::text);
  end if;
  if p_acao = 'publicado' then
    if p_status_atual is distinct from 'pronto_para_publicar' then r := r || to_jsonb('aprove antes (Pronto p/ publicar)'::text); end if;
    if p_revisao = 'Pendente' then r := r || to_jsonb('revisão humana pendente'::text); end if;
  end if;
  return r;
end $$;

create or replace function public.fila_ia_core(p_sit text, p_cod text, p_mot text, p_prm jsonb) returns jsonb
language plpgsql stable security invoker set search_path = public, pg_catalog as $$
begin
  -- Score, prioridade D e score pendente não impedem IA. Elegibilidade não depende de ranking.
  return jsonb_build_object('pode', true, 'motivos', '[]'::jsonb, 'prioridade', p_cod, 'motivo_prioridade', p_mot);
end $$;

-- Mantém a função de consulta alinhada: score baixo ou ausente nunca é motivo de inelegibilidade.
create or replace function public.fila_elegivel_para_ia(p_event_id uuid) returns boolean
language sql stable security invoker set search_path = public, pg_catalog as $$
  select coalesce(public.fila_decisao_score(p_event_id) ->> 'situacao' not in
    ('FORA_DA_SELECAO', 'FORA_DA_SELECAO_MANTIDO_POR_TRAVA'), false)
$$;

create or replace function public.fila_rascunho_pre_release(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = public, pg_catalog as $$
declare
  prm jsonb := public.fila_parametros_vigentes();
  trava text[] := array(select jsonb_array_elements_text(coalesce(prm -> 'status_com_trava_editorial',
                    '["pronto_para_publicar","publicado","arquivado","descartado"]'::jsonb)));
  a record; ev record; j jsonb; rasc text; bloqueio text;
begin
  if auth.uid() is null then raise exception 'fila_rascunho_pre_release: sessão obrigatória' using errcode = 'insufficient_privilege'; end if;
  if not public.fila_pode_editar_evento(p_event_id) then
    raise exception 'fila_rascunho_pre_release: sem permissão para este evento' using errcode = 'insufficient_privilege';
  end if;
  select e.pre_release, e.status_editorial::text as st into ev from public.events e where e.id = p_event_id;
  select x.id, x.data_inicio, x.resposta_texto into a from public.api_execucoes x
   where x.event_id = p_event_id and x.operacao = 'analise_editorial' and x.status = 'sucesso'
   order by x.data_inicio desc nulls last limit 1;
  if a.id is null then return jsonb_build_object('execucao_id', null, 'rascunho', null, 'motivo', 'SEM_ANALISE_CONCLUIDA'); end if;
  begin j := a.resposta_texto::jsonb; exception when others then j := null; end;
  rasc := nullif(btrim(j -> 'proposta_abordagem' ->> 'rascunho_pre_release'), '');
  if ev.st = any(trava) then bloqueio := 'STATUS_JA_DECIDIDO';
  elsif rasc is null then bloqueio := 'ANALISE_SEM_RASCUNHO'; end if;
  return jsonb_build_object('execucao_id', a.id, 'data', a.data_inicio, 'rascunho', rasc,
                            'pre_release_atual', ev.pre_release, 'ja_tem_pre_release', coalesce(btrim(ev.pre_release), '') <> '',
                            'bloqueio', bloqueio, 'pode_aplicar', bloqueio is null);
end $$;

commit;
