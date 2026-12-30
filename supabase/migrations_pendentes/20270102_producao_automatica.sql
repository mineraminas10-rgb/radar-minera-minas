-- PENDENTE: não aplicada. Exige 20270101_orcamento_ia.sql e 20261230_relevancia_antes_da_diversidade.sql.
-- Desfaz com 20270102_producao_automatica_rollback.sql.
--
-- Do fato novo ao pré-release, sem reler o acervo (RAD-101) e com especialista só no caso complexo (RAD-103).
--   carteira_autonomia     chave por carteira, versionada: desligado, simulacao ou piloto. NASCE VAZIA (= desligado)
--   producao_tarefas       fila única: um fato, uma tarefa, um responsável. O pedido não muda depois de criado
--   producao_simular       mostra o que seria feito, sem gravar nada
--   producao_planejar      cria as tarefas dos fatos novos. Fato anterior à ativação não entra
--   producao_reservar / producao_texto_simples / producao_encerrar   executam, um por vez, com prazo
--   trava em api_execucoes chamada automática só sai com tarefa reservada de carteira em piloto
-- O texto vai para a fila do editor. Nada aqui publica, muda status, nota ou texto que já exista.
-- Especialista: a tarefa é criada e fica esperando. Nenhum agente é chamado por estas funções.
begin;

-- 1) chave da carteira ---------------------------------------------------------------------------------------
create or replace function app_private.especialistas_erro(p jsonb) returns text language plpgsql immutable set search_path to 'pg_catalog' as $f$
declare e jsonb; k text;
begin
  if jsonb_typeof(p) is distinct from 'array' then return 'especialistas deve ser uma lista'; end if;
  for e in select * from jsonb_array_elements(p) loop
    if jsonb_typeof(e) <> 'object' or coalesce(e ->> 'papel', '') !~ '^[a-z][a-z0-9_-]{1,39}$' then return 'especialista sem papel'; end if;
    k := (select x from jsonb_object_keys(e) x where x not in ('papel','motivo','quando','prazo_horas','limite_usd','limite_chamadas','aceite') limit 1);
    if k is not null then return 'especialista ' || (e ->> 'papel') || ': campo desconhecido ' || k; end if;
    if length(btrim(coalesce(e ->> 'motivo', ''))) < 10 or length(btrim(coalesce(e ->> 'aceite', ''))) < 10 then return 'especialista ' || (e ->> 'papel') || ': diga o motivo e o critério de aceite'; end if;
    if coalesce(e ->> 'prazo_horas', '') !~ '^[0-9]{1,3}$' or coalesce(e ->> 'limite_chamadas', '') !~ '^[0-9]{1,3}$' or coalesce(e ->> 'limite_usd', '') !~ '^[0-9]+(\.[0-9]+)?$' then
      return 'especialista ' || (e ->> 'papel') || ': prazo_horas, limite_chamadas e limite_usd são números obrigatórios'; end if;
    if jsonb_typeof(e -> 'quando') is distinct from 'object' or e -> 'quando' = '{}'::jsonb then return 'especialista ' || (e ->> 'papel') || ': diga quando ele é necessário'; end if;
    k := (select x from jsonb_object_keys(e -> 'quando') x where x not in ('prioridades','modulos','tipos_evento','evidencias_ate','atos_do_mesmo_processo') limit 1);
    if k is not null then return 'especialista ' || (e ->> 'papel') || ': condição desconhecida ' || k; end if;
    foreach k in array array['prioridades','modulos','tipos_evento'] loop
      if e -> 'quando' ? k and (jsonb_typeof(e #> array['quando', k]) <> 'array' or e #> array['quando', k] = '[]'::jsonb) then return 'condição ' || k || ' deve ser uma lista com itens'; end if;
    end loop;
    foreach k in array array['evidencias_ate','atos_do_mesmo_processo'] loop
      if e -> 'quando' ? k and coalesce(e #>> array['quando', k], '') !~ '^[0-9]{1,3}$' then return 'condição ' || k || ' deve ser um número inteiro'; end if;
    end loop;
  end loop;
  return null;
end $f$;

create table if not exists public.carteira_autonomia (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  versao int not null check (versao >= 1),
  vigente boolean not null default true,
  modo text not null check (modo in ('desligado','simulacao','piloto')),
  valido_desde timestamptz not null default now(),        -- só entra fato que o Radar gravou daqui para a frente
  politica_ia text not null default 'quando_necessario' check (politica_ia in ('nunca','quando_necessario')),
  aceita_sem_nota boolean not null default false,         -- outorga não recebe nota do coletor: aceitar é escolha da carteira
  prioridades text[] check (prioridades <@ array['A','B','C']),   -- vazio: A, B e C. A faixa D continua dependendo de uma pessoa
  max_tarefas_dia int not null default 10 check (max_tarefas_dia between 0 and 200),
  max_ia_dia int not null default 5 check (max_ia_dia between 0 and 100),
  texto_simples_min int not null default 120 check (texto_simples_min between 40 and 2000),
  max_falhas_seguidas int not null default 3 check (max_falhas_seguidas between 1 and 50),
  max_rejeicao_pct int not null default 50 check (max_rejeicao_pct between 1 and 100),
  min_avaliadas int not null default 10 check (min_avaliadas between 1 and 200),
  especialistas jsonb not null default '[]'::jsonb,
  observacao text,
  criada_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (carteira_id, versao),
  constraint carteira_autonomia_especialistas_validos check (app_private.especialistas_erro(especialistas) is null)
);
create unique index if not exists uq_carteira_autonomia_vigente on public.carteira_autonomia (carteira_id) where vigente;

create or replace function app_private.carteira_autonomia_imutavel() returns trigger language plpgsql set search_path to 'pg_catalog' as $f$
begin
  if tg_op = 'DELETE' or (to_jsonb(new) - 'vigente') is distinct from (to_jsonb(old) - 'vigente') then
    raise exception 'configuração gravada não é editada nem apagada: grave uma nova versão' using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_confere on public.carteira_autonomia;
create trigger trg_confere before insert on public.carteira_autonomia for each row execute function app_private.confere_empresa_da_carteira();
drop trigger if exists trg_imutavel on public.carteira_autonomia;
create trigger trg_imutavel before update or delete on public.carteira_autonomia for each row execute function app_private.carteira_autonomia_imutavel();
drop trigger if exists trg_audita on public.carteira_autonomia;
create trigger trg_audita after insert or update on public.carteira_autonomia for each row execute function app_private.audita_config_carteira();

-- 2) fila ----------------------------------------------------------------------------------------------------
create table if not exists public.producao_tarefas (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  event_id uuid not null references public.events(id),
  tema text,
  fato jsonb not null,                                    -- título, datas, processo, endereço oficial e classe de atualidade
  evidencias uuid[] not null check (cardinality(evidencias) > 0),
  hash_fato text not null,                                -- o fato novo que gerou a tarefa: o mesmo fato não gera outra
  motivo text not null,
  responsavel text not null check (responsavel in ('texto_simples','ia','especialista','pessoa')),
  papel text,                                             -- só para especialista: o papel, não o nome do agente
  prioridade text,
  prazo timestamptz not null,
  limite_usd numeric(12,6) not null default 0 check (limite_usd >= 0),
  limite_chamadas int not null default 0 check (limite_chamadas >= 0),
  versao_regras jsonb not null,
  criterio_aceite text not null,
  modo text not null check (modo in ('simulacao','piloto')),
  situacao text not null check (situacao in ('simulada','na_fila','em_execucao','aguardando_editor','recusada','falhou','cancelada')),
  tentativas int not null default 0,
  reservada_ate timestamptz,
  api_execucao_id uuid references public.api_execucoes(id),
  resultado jsonb,
  created_at timestamptz not null default now(),
  encerrada_em timestamptz,
  unique (event_id, hash_fato, modo),
  check ((responsavel = 'especialista') = (papel is not null)),
  check ((modo = 'simulacao') = (situacao = 'simulada'))
);
create index if not exists idx_producao_tarefas_fila on public.producao_tarefas (carteira_id, situacao, created_at);
create or replace function app_private.producao_tarefa_imutavel() returns trigger language plpgsql set search_path to 'pg_catalog' as $f$
declare v_livres text[] := array['situacao','tentativas','reservada_ate','api_execucao_id','resultado','encerrada_em'];
begin
  if tg_op = 'DELETE' or (to_jsonb(new) - v_livres) is distinct from (to_jsonb(old) - v_livres) then
    raise exception 'o pedido da tarefa não muda depois de criado' using errcode = 'check_violation'; end if;
  if old.situacao in ('simulada','aguardando_editor','recusada','falhou','cancelada') then raise exception 'tarefa encerrada não reabre' using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_confere on public.producao_tarefas;
create trigger trg_confere before insert on public.producao_tarefas for each row execute function app_private.confere_empresa_da_carteira();
drop trigger if exists trg_imutavel on public.producao_tarefas;
create trigger trg_imutavel before update or delete on public.producao_tarefas for each row execute function app_private.producao_tarefa_imutavel();

do $$ declare t text; begin
  foreach t in array array['carteira_autonomia','producao_tarefas'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from public, anon, authenticated', t);
    execute format('drop policy if exists leitura_da_empresa on public.%I', t);
    execute format('create policy leitura_da_empresa on public.%I for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id))', t);
    execute format('grant select on public.%I to authenticated, service_role', t);
  end loop; end $$;

-- 3) avaliação de um fato --------------------------------------------------------------------------------------
-- As etapas da ordem, nesta sequência, e a primeira que não passa responde. Só lê.
create or replace function app_private.producao_avaliar(p_event uuid, a public.carteira_autonomia, p_desde timestamptz) returns jsonb
language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  e public.events; m public.carteira_metas; s record; v_evid uuid[]; v_nov uuid[]; v_janela int; v_prioridades text[]; v_hash text; v_elig jsonb; v_mesmo int; r jsonb;
  v_hoje date := (now() at time zone 'America/Sao_Paulo')::date; v_base jsonb; x jsonb;
begin
  select * into e from public.events where id = p_event;
  select * into m from public.carteira_metas where carteira_id = a.carteira_id and vigente;
  v_janela := coalesce((m.criterios_estoque ->> 'janela_dias')::int, m.janela_dias, 21);
  -- (1) fato novo de verdade: evento gravado depois da ativação, ou ato novo provado em evento antigo
  select array_agg(id order by id) filter (where campo_sustentado = 'novidade_material' and created_at >= p_desde), array_agg(id order by created_at, id)
    into v_nov, v_evid from public.evidencias where event_id = p_event and not coalesce(superseded, false);
  if e.created_at < p_desde and v_nov is null then return jsonb_build_object('motivo', 'anterior_a_ativacao'); end if;
  v_hash := md5(coalesce(array_to_string(v_nov, ','), 'novo'));
  if e.status_editorial::text not in ('novo','em_apuracao','rascunho','pendente') then return jsonb_build_object('motivo', 'ja_decidido'); end if;
  if e.revisao_humana ilike 'dispensad%' then return jsonb_build_object('motivo', 'dispensado_pela_revisao'); end if;
  if exists (select 1 from public.producao_tarefas t where t.event_id = p_event and t.hash_fato = v_hash and t.modo = a.modo) then return jsonb_build_object('motivo', 'ja_tem_tarefa'); end if;
  -- (2) fonte, atualidade e escopo da empresa
  if e.carteira_id is distinct from a.carteira_id or e.empresa_id <> a.empresa_id then return jsonb_build_object('motivo', 'fora_da_carteira'); end if;
  if v_evid is null then return jsonb_build_object('motivo', 'sem_prova'); end if;
  if btrim(coalesce(e.url_oficial, '')) = '' and not exists (select 1 from public.documentos d where d.event_id = p_event and not coalesce(d.superseded, false)) then return jsonb_build_object('motivo', 'sem_fonte'); end if;
  if exists (select 1 from public.evento_ressalvas_estoque z where z.event_id = p_event and z.retirada_em is null) then return jsonb_build_object('motivo', 'com_ressalva'); end if;
  if v_nov is null then   -- ato novo já traz a própria data na evidência; os demais respondem pela data do fato
    if e.data_evento is null then return jsonb_build_object('motivo', 'sem_data'); end if;
    if e.data_evento < v_hoje - v_janela then return jsonb_build_object('motivo', 'ato_antigo'); end if;
  end if;
  v_elig := public.ia_elegibilidade_evento_para_ia(p_event);   -- nos módulos com IA, a carteira já diz o que é fato histórico
  if v_elig #>> '{atualidade,classe}' in ('historico','sem_data') then return jsonb_build_object('motivo', 'ato_antigo'); end if;
  -- (3) duplicidade: o mesmo fato já entrou por outro evento da empresa
  if v_nov is null and exists (select 1 from public.events o where o.empresa_id = e.empresa_id and o.id <> e.id and (o.created_at, o.id) < (e.created_at, e.id) and o.data_evento is not distinct from e.data_evento
       and coalesce(o.processo, '') = coalesce(e.processo, '') and app_private.texto_simples(o.titulo_fato) = app_private.texto_simples(e.titulo_fato) and btrim(coalesce(e.titulo_fato, '')) <> '') then
    return jsonb_build_object('motivo', 'duplicado'); end if;
  -- registro que não diz quem ou o quê não é fato que se possa noticiar
  if btrim(coalesce(e.titulo_fato, '')) = '' or e.tipo_evento ilike 'indeterminad%' or e.titulo_fato ilike '%não identificado%' then return jsonb_build_object('motivo', 'fato_incompleto'); end if;
  -- (4) régua vigente: nota e prioridade já calculadas pela carteira; aqui nada é recalculado
  select prioridade::text as prioridade, score_normalizado, versao_score into s from public.event_scores where event_id = p_event and vigente order by created_at desc limit 1;
  v_prioridades := coalesce(a.prioridades, case when jsonb_typeof(m.criterios_estoque -> 'prioridades') = 'array' then array(select jsonb_array_elements_text(m.criterios_estoque -> 'prioridades')) end, array['A','B','C']);
  if s.prioridade is null and (not a.aceita_sem_nota or coalesce((m.criterios_estoque ->> 'exigir_nota')::boolean, jsonb_typeof(m.criterios_estoque -> 'prioridades') = 'array', false)) then return jsonb_build_object('motivo', 'sem_nota'); end if;
  if s.prioridade = 'D' then return jsonb_build_object('motivo', 'faixa_d_so_com_pessoa'); end if;
  if s.prioridade is not null and not s.prioridade = any (v_prioridades) then return jsonb_build_object('motivo', 'abaixo_da_prioridade'); end if;
  -- (5) o que falta fazer, do mais barato para o mais caro
  if btrim(coalesce(e.pre_release, '')) <> '' and v_nov is null then return jsonb_build_object('motivo', 'ja_tem_texto'); end if;
  select count(*)::int into v_mesmo from public.events o where o.empresa_id = e.empresa_id and o.id <> e.id and btrim(coalesce(e.processo, '')) <> '' and o.processo = e.processo;
  v_base := jsonb_build_object('motivo', null, 'hash_fato', v_hash, 'evidencias', to_jsonb(v_evid), 'prioridade', s.prioridade, 'score', s.score_normalizado,
    'fato', jsonb_build_object('id_evento', e.id_evento, 'titulo', e.titulo_fato, 'data_evento', e.data_evento, 'processo', e.processo, 'url', e.url_oficial, 'modulo', e.modulo, 'novo_ato', v_nov is not null),
    'versao_regras', jsonb_build_object('regra_evento_id', e.regra_evento_id, 'regra_evento_versao', e.regra_evento_versao, 'score', s.versao_score, 'metas', m.versao, 'autonomia', a.versao));
  for r in select * from jsonb_array_elements(a.especialistas) loop   -- um só: o primeiro da lista cujas condições batem todas
    x := r -> 'quando';
    if (not x ? 'prioridades' or x -> 'prioridades' ? s.prioridade)
       and (not x ? 'modulos' or x -> 'modulos' ? split_part(coalesce(e.modulo::text, ''), '_', 1))
       and (not x ? 'tipos_evento' or x -> 'tipos_evento' ? coalesce(e.tipo_evento, ''))
       and (not x ? 'evidencias_ate' or cardinality(v_evid) <= (x ->> 'evidencias_ate')::int)
       and (not x ? 'atos_do_mesmo_processo' or v_mesmo >= (x ->> 'atos_do_mesmo_processo')::int) then
      return v_base || jsonb_build_object('responsavel', 'especialista', 'papel', r ->> 'papel', 'por_que', r ->> 'motivo', 'aceite', r ->> 'aceite',
        'prazo_horas', (r ->> 'prazo_horas')::int, 'limite_usd', (r ->> 'limite_usd')::numeric, 'limite_chamadas', (r ->> 'limite_chamadas')::int);
    end if;
  end loop;
  if v_nov is null and length(btrim(coalesce(e.resumo_factual, ''))) >= a.texto_simples_min and btrim(coalesce(e.titulo_fato, '')) <> '' and btrim(coalesce(e.url_oficial, '')) <> '' then
    return v_base || jsonb_build_object('responsavel', 'texto_simples', 'por_que', 'os dados oficiais já trazem título, resumo, data e endereço: não precisa de IA',
      'aceite', 'texto só com o que está nos dados oficiais, com fonte e data', 'prazo_horas', 24, 'limite_usd', 0, 'limite_chamadas', 0);
  end if;
  if exists (select 1 from public.api_execucoes z where z.event_id = p_event and z.operacao = 'analise_editorial' and z.status = 'pendente') then return jsonb_build_object('motivo', 'ia_em_andamento'); end if;
  if coalesce((v_elig ->> 'ia_sucesso_previo')::boolean, false) then
    if v_nov is null then return jsonb_build_object('motivo', 'ja_analisado_pela_ia'); end if;
  elsif a.politica_ia = 'quando_necessario' and coalesce((v_elig ->> 'elegivel')::boolean, false) then
    return v_base || jsonb_build_object('responsavel', 'ia', 'por_que', 'há prova, mas falta o texto que explica o fato', 'aceite', 'resposta validada, com citação das evidências e rascunho para o editor',
      'prazo_horas', 24, 'limite_usd', 0, 'limite_chamadas', 1);
  end if;
  return v_base || jsonb_build_object('responsavel', 'pessoa', 'prazo_horas', 72, 'limite_usd', 0, 'limite_chamadas', 0, 'aceite', 'decisão do editor registrada no evento',
    'por_que', case when v_nov is not null then 'ato novo em caso que já tinha texto: uma pessoa decide se atualiza' when a.politica_ia = 'nunca' then 'a carteira não usa IA e os dados não bastam para montar o texto'
                    else 'a IA não cobre este tipo de fato e os dados não bastam para montar o texto' end);
end $f$;

-- Fatos novos da carteira, do mais relevante para o menos. O tema com pouca cobertura só desempata.
create or replace function app_private.producao_candidatos(a public.carteira_autonomia, p_desde timestamptz)
returns table (event_id uuid, tema text, avaliacao jsonb, ordem bigint) language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_regras jsonb; v_faltando jsonb;
begin
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras from public.regras_evento where carteira_id = a.carteira_id;
  select coalesce(jsonb_agg(x -> 'chave'), '[]'::jsonb) into v_faltando from jsonb_array_elements(public.carteira_estoque_elegivel(a.carteira_id) -> 'buscar_mais') x;
  return query
    with novos as materialized (
      select e as linha, e.id, e.data_evento, e.created_at from public.events e where e.empresa_id = a.empresa_id and e.carteira_id = a.carteira_id
         and (e.created_at >= p_desde or exists (select 1 from public.evidencias v where v.event_id = e.id and v.campo_sustentado = 'novidade_material' and v.created_at >= p_desde and not coalesce(v.superseded, false)))
    ), av as materialized (select n.*, app_private.producao_avaliar(n.id, a, p_desde) as j from novos n)
    select av.id, k.nome, av.j, row_number() over (order by av.j ->> 'motivo' is not null, av.j ->> 'prioridade' nulls last, (av.j ->> 'score')::numeric desc nulls last, k.falta desc nulls last, av.data_evento desc nulls last, av.created_at, av.id)
      from av left join lateral (select p.nome, v_faltando ? p.chave as falta from public.carteira_temas t join public.carteira_temas p on p.id = coalesce(t.tema_pai_id, t.id)
                                  where t.carteira_id = a.carteira_id and t.situacao <> 'suspenso' and app_private.evento_no_tema(av.linha, t, v_regras) order by p.prioridade, p.nome limit 1) k on true;
end $f$;

-- Freio: falhas em sequência, ou editor recusando demais. Conta só desde a última configuração salva; salvar de novo é retomar.
create or replace function app_private.producao_parada(a public.carteira_autonomia) returns text language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_falhas int; v_av int; v_rec int;
begin
  select count(*) filter (where situacao = 'falhou') into v_falhas from (select situacao from public.producao_tarefas where carteira_id = a.carteira_id and modo = 'piloto' and encerrada_em >= a.created_at
     and situacao in ('falhou','aguardando_editor','recusada') order by encerrada_em desc, id limit a.max_falhas_seguidas) q;
  if v_falhas >= a.max_falhas_seguidas then return 'falhas_seguidas'; end if;
  select count(*), count(*) filter (where e.status_editorial::text in ('descartado','arquivado')) into v_av, v_rec from public.producao_tarefas t join public.events e on e.id = t.event_id
   where t.carteira_id = a.carteira_id and t.situacao = 'aguardando_editor' and t.encerrada_em >= a.created_at and e.status_editorial::text in ('descartado','arquivado','pronto_para_publicar','liberado_para_pre_release','publicado');
  if v_av >= a.min_avaliadas and 100.0 * v_rec / v_av >= a.max_rejeicao_pct then return 'editor_recusou_demais'; end if;
  return null;
end $f$;

-- 4) configurar, simular e planejar ---------------------------------------------------------------------------
create or replace function public.carteira_autonomia_salvar(p_carteira uuid, p jsonb) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare a public.carteira_autonomia; v public.carteira_autonomia; k text; v_modo text;
begin
  if not app_private.is_master() then raise exception 'só o master altera a operação automática' using errcode = 'insufficient_privilege'; end if;
  select x into k from jsonb_object_keys(p) x where x not in ('modo','politica_ia','aceita_sem_nota','prioridades','max_tarefas_dia','max_ia_dia','texto_simples_min','max_falhas_seguidas','max_rejeicao_pct','min_avaliadas','especialistas','observacao') limit 1;
  if k is not null then raise exception 'parâmetro desconhecido: %', k using errcode = 'check_violation'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select * into a from public.carteira_autonomia where carteira_id = p_carteira and vigente;
  v_modo := coalesce(p ->> 'modo', a.modo, 'desligado');
  k := case when p ? 'especialistas' then app_private.especialistas_erro(p -> 'especialistas') end;
  if k is not null then raise exception '%', k using errcode = 'check_violation'; end if;
  update public.carteira_autonomia set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_autonomia (empresa_id, carteira_id, versao, modo, valido_desde, politica_ia, aceita_sem_nota, prioridades, max_tarefas_dia, max_ia_dia, texto_simples_min, max_falhas_seguidas, max_rejeicao_pct, min_avaliadas, especialistas, observacao)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira, coalesce((select max(versao) from public.carteira_autonomia where carteira_id = p_carteira), 0) + 1, v_modo,
          -- mudar de modo zera o ponto de partida: o que passou antes não vira tarefa. Ajustar um limite não zera
          case when a.modo = v_modo then a.valido_desde else now() end,
          coalesce(p ->> 'politica_ia', a.politica_ia, 'quando_necessario'), coalesce((p ->> 'aceita_sem_nota')::boolean, a.aceita_sem_nota, false),
          case when p ? 'prioridades' then case when jsonb_typeof(p -> 'prioridades') = 'array' then array(select jsonb_array_elements_text(p -> 'prioridades')) end else a.prioridades end,
          coalesce((p ->> 'max_tarefas_dia')::int, a.max_tarefas_dia, 10), coalesce((p ->> 'max_ia_dia')::int, a.max_ia_dia, 5), coalesce((p ->> 'texto_simples_min')::int, a.texto_simples_min, 120),
          coalesce((p ->> 'max_falhas_seguidas')::int, a.max_falhas_seguidas, 3), coalesce((p ->> 'max_rejeicao_pct')::int, a.max_rejeicao_pct, 50), coalesce((p ->> 'min_avaliadas')::int, a.min_avaliadas, 10),
          coalesce(p -> 'especialistas', a.especialistas, '[]'::jsonb), p ->> 'observacao')
  returning * into v;
  if v_modo <> 'piloto' then   -- desligar ou voltar para simulação também esvazia a fila: nada fica para rodar depois sem querer
    update public.producao_tarefas set situacao = 'cancelada', encerrada_em = now(), resultado = jsonb_build_object('motivo', 'operação desligada ou em simulação') where carteira_id = p_carteira and situacao = 'na_fila';
  end if;
  return to_jsonb(v);
end $f$;

-- O que aconteceria com esta configuração nos fatos gravados desde p_desde. Não grava, não chama IA nem agente.
create or replace function public.producao_simular(p_carteira uuid, p jsonb default '{}'::jsonb, p_desde timestamptz default now() - interval '7 days') returns jsonb
language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare a public.carteira_autonomia; v_emp uuid := app_private.exige_acesso_carteira(p_carteira); v jsonb;
begin
  select * into a from public.carteira_autonomia where carteira_id = p_carteira and vigente;
  a := jsonb_populate_record(a, jsonb_build_object('politica_ia', 'quando_necessario', 'aceita_sem_nota', false, 'texto_simples_min', 120, 'especialistas', '[]'::jsonb, 'max_tarefas_dia', 10, 'max_ia_dia', 5)
         || jsonb_strip_nulls(coalesce(to_jsonb(a), '{}'::jsonb)) || p || jsonb_build_object('empresa_id', v_emp, 'carteira_id', p_carteira, 'modo', 'simulacao'));
  if app_private.especialistas_erro(a.especialistas) is not null then raise exception '%', app_private.especialistas_erro(a.especialistas) using errcode = 'check_violation'; end if;
  select jsonb_build_object('desde', p_desde, 'fatos', count(*), 'virariam_tarefa', count(*) filter (where avaliacao ->> 'motivo' is null),
           'por_responsavel', (select coalesce(jsonb_object_agg(r, n), '{}'::jsonb) from (select avaliacao ->> 'responsavel' as r, count(*) as n from app_private.producao_candidatos(a, p_desde) where avaliacao ->> 'motivo' is null group by 1) q),
           'ficaram_fora', (select coalesce(jsonb_object_agg(r, n), '{}'::jsonb) from (select avaliacao ->> 'motivo' as r, count(*) as n from app_private.producao_candidatos(a, p_desde) where avaliacao ->> 'motivo' is not null group by 1) q),
           'itens', coalesce(jsonb_agg(jsonb_build_object('event_id', event_id, 'tema', tema) || (avaliacao - 'evidencias') order by ordem) filter (where avaliacao ->> 'motivo' is null and ordem <= 50), '[]'::jsonb),
           'nota', 'Simulação: nada foi gravado, nenhuma IA e nenhum agente foi chamado.') into v from app_private.producao_candidatos(a, p_desde);
  return v;
end $f$;

create or replace function public.producao_planejar(p_carteira uuid) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare a public.carteira_autonomia; c record; v_parada text; v_dia timestamptz := date_trunc('day', now() at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo';
  v_tarefas int; v_ia int; v_fora jsonb := '{}'::jsonb; v_criadas jsonb := '{}'::jsonb; v_m text; j jsonb;
begin
  if coalesce(auth.role(), '') <> 'service_role' then raise exception 'só a rotina planeja' using errcode = 'insufficient_privilege'; end if;
  perform pg_advisory_xact_lock(hashtextextended('producao|' || p_carteira, 0));
  select * into a from public.carteira_autonomia where carteira_id = p_carteira and vigente;
  if not found or a.modo = 'desligado' then return jsonb_build_object('situacao', 'desligada'); end if;
  v_parada := app_private.producao_parada(a);
  if v_parada is not null then return jsonb_build_object('situacao', 'interrompida', 'motivo', v_parada, 'modo', a.modo); end if;
  select count(*), count(*) filter (where responsavel = 'ia') into v_tarefas, v_ia from public.producao_tarefas where carteira_id = p_carteira and modo = a.modo and created_at >= v_dia;
  for c in select * from app_private.producao_candidatos(a, a.valido_desde) order by ordem loop
    j := c.avaliacao; v_m := j ->> 'motivo';
    if v_m is null and (v_tarefas >= a.max_tarefas_dia or (j ->> 'responsavel' = 'ia' and v_ia >= a.max_ia_dia)) then v_m := 'limite_do_dia'; end if;   -- fica para a próxima rodada
    if v_m is not null then v_fora := jsonb_set(v_fora, array[v_m], to_jsonb(coalesce((v_fora ->> v_m)::int, 0) + 1)); continue; end if;
    insert into public.producao_tarefas (empresa_id, carteira_id, event_id, tema, fato, evidencias, hash_fato, motivo, responsavel, papel, prioridade, prazo, limite_usd, limite_chamadas, versao_regras, criterio_aceite, modo, situacao)
    values (a.empresa_id, p_carteira, c.event_id, c.tema, j -> 'fato', array(select jsonb_array_elements_text(j -> 'evidencias'))::uuid[], j ->> 'hash_fato', j ->> 'por_que', j ->> 'responsavel', j ->> 'papel', j ->> 'prioridade',
            now() + make_interval(hours => (j ->> 'prazo_horas')::int), (j ->> 'limite_usd')::numeric, (j ->> 'limite_chamadas')::int, j -> 'versao_regras', j ->> 'aceite', a.modo, case a.modo when 'simulacao' then 'simulada' else 'na_fila' end)
    on conflict (event_id, hash_fato, modo) do nothing;
    if found then
      v_tarefas := v_tarefas + 1; if j ->> 'responsavel' = 'ia' then v_ia := v_ia + 1; end if;
      v_criadas := jsonb_set(v_criadas, array[j ->> 'responsavel'], to_jsonb(coalesce((v_criadas ->> (j ->> 'responsavel'))::int, 0) + 1));
    end if;
  end loop;
  return jsonb_build_object('situacao', 'planejada', 'modo', a.modo, 'desde', a.valido_desde, 'criadas', v_criadas, 'ficaram_fora', v_fora);
end $f$;

-- 5) executar ------------------------------------------------------------------------------------------------
create or replace function public.producao_reservar(p_carteira uuid, p_responsavel text, p_minutos int default 10) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare a public.carteira_autonomia; t public.producao_tarefas;
begin
  if coalesce(auth.role(), '') <> 'service_role' then raise exception 'só a rotina reserva tarefa' using errcode = 'insufficient_privilege'; end if;
  if p_responsavel not in ('texto_simples','ia') then raise exception 'esta rotina não executa tarefa de %', p_responsavel using errcode = 'insufficient_privilege'; end if;
  select * into a from public.carteira_autonomia where carteira_id = p_carteira and vigente;
  if not found or a.modo <> 'piloto' or app_private.producao_parada(a) is not null then return null; end if;
  -- a resposta chegou e só faltou fechar a tarefa: fecha, sem chamar de novo
  update public.producao_tarefas x set situacao = 'aguardando_editor', encerrada_em = now(), api_execucao_id = z.id, resultado = jsonb_build_object('retomada', true)
    from public.api_execucoes z where x.carteira_id = p_carteira and x.situacao = 'em_execucao' and x.reservada_ate < now() and z.metadata ->> 'tarefa_id' = x.id::text and z.status = 'sucesso';
  -- reserva vencida: volta para a fila uma vez. Tarefa de IA que já saiu para o provedor não é repetida sozinha
  update public.producao_tarefas x set situacao = 'falhou', encerrada_em = now(), resultado = jsonb_build_object('motivo', 'a execução não terminou no prazo')
   where x.carteira_id = p_carteira and x.situacao = 'em_execucao' and x.reservada_ate < now()
     and (x.tentativas >= 2 or exists (select 1 from public.api_execucoes z where z.metadata ->> 'tarefa_id' = x.id::text and z.status in ('pendente','erro')));
  update public.producao_tarefas x set situacao = 'cancelada', encerrada_em = now(), resultado = jsonb_build_object('motivo', 'passou do prazo') where x.carteira_id = p_carteira and x.situacao = 'na_fila' and x.prazo < now();
  select * into t from public.producao_tarefas x where x.carteira_id = p_carteira and x.modo = 'piloto' and x.responsavel = p_responsavel
     and (x.situacao = 'na_fila' or (x.situacao = 'em_execucao' and x.reservada_ate < now())) order by x.prioridade nulls last, x.created_at, x.id limit 1 for update skip locked;
  if not found then return null; end if;
  update public.producao_tarefas set situacao = 'em_execucao', tentativas = tentativas + 1, reservada_ate = now() + make_interval(mins => greatest(1, least(p_minutos, 60))) where id = t.id returning * into t;
  return to_jsonb(t) || jsonb_build_object('execucao_criacao_id', (select execucao_criacao_id from public.events where id = t.event_id));
end $f$;

create or replace function public.producao_encerrar(p_tarefa uuid, p_situacao text, p_resultado jsonb default '{}'::jsonb, p_execucao uuid default null) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare t public.producao_tarefas; z record;
begin
  if coalesce(auth.role(), '') <> 'service_role' then raise exception 'só a rotina encerra tarefa' using errcode = 'insufficient_privilege'; end if;
  if p_situacao not in ('aguardando_editor','recusada','falhou','na_fila') then raise exception 'situação inválida: %', p_situacao using errcode = 'check_violation'; end if;
  select * into t from public.producao_tarefas where id = p_tarefa for update;
  if not found or t.situacao <> 'em_execucao' then raise exception 'a tarefa não está em execução' using errcode = 'check_violation'; end if;
  if p_situacao = 'na_fila' then   -- devolver: só quando a chamada nem saiu (orçamento do dia acabou, API pausada)
    if exists (select 1 from public.api_execucoes q where q.metadata ->> 'tarefa_id' = p_tarefa::text and q.status in ('pendente','sucesso','erro')) then raise exception 'a chamada já saiu: a tarefa não volta para a fila' using errcode = 'check_violation'; end if;
    update public.producao_tarefas set situacao = 'na_fila', tentativas = tentativas - 1, reservada_ate = null, resultado = p_resultado where id = p_tarefa returning * into t;
    return to_jsonb(t);
  end if;
  if p_situacao = 'aguardando_editor' and t.responsavel = 'ia' then   -- entregue é o que está gravado, não o que a rotina diz
    select id, status, resposta_texto into z from public.api_execucoes where id = p_execucao and event_id = t.event_id;
    if not found or z.status not in ('sucesso','reutilizado') then raise exception 'sem resposta validada da IA para esta tarefa' using errcode = 'check_violation'; end if;
  end if;
  update public.producao_tarefas set situacao = p_situacao, encerrada_em = now(), resultado = p_resultado, api_execucao_id = p_execucao, reservada_ate = null where id = p_tarefa returning * into t;
  return to_jsonb(t);
end $f$;

-- Texto montado só com os campos oficiais do evento. Não sobrescreve texto, não muda status nem revisão.
create or replace function public.producao_texto_simples(p_tarefa uuid) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare t public.producao_tarefas; e public.events; v_texto text; v_fonte text;
begin
  if coalesce(auth.role(), '') <> 'service_role' then raise exception 'só a rotina monta o texto' using errcode = 'insufficient_privilege'; end if;
  select * into t from public.producao_tarefas where id = p_tarefa for update;
  if not found or t.situacao <> 'em_execucao' or t.responsavel <> 'texto_simples' then raise exception 'a tarefa não está em execução' using errcode = 'check_violation'; end if;
  select * into e from public.events where id = t.event_id for update;
  if btrim(coalesce(e.pre_release, '')) <> '' or e.status_editorial::text not in ('novo','em_apuracao','rascunho','pendente') then
    return public.producao_encerrar(p_tarefa, 'recusada', jsonb_build_object('motivo', 'o editor mexeu no evento antes: nada foi alterado')); end if;
  select nome into v_fonte from public.sources where id = e.fonte_id;
  v_texto := concat_ws(E'\n\n', concat('Título: ', btrim(e.titulo_fato), nullif(E'\nSubtítulo: ' || nullif(concat_ws(', ', nullif(btrim(e.empresa), ''), nullif(btrim(e.municipio), '')), ''), '')), btrim(e.resumo_factual),
    concat('Fonte: ', coalesce(v_fonte || ', ', ''), e.url_oficial, '. Data do ato: ', to_char(e.data_evento, 'DD/MM/YYYY'), case when btrim(coalesce(e.processo, '')) <> '' then '. Processo: ' || e.processo end, '.'),
    '[Montado pelo Radar com os dados oficiais, sem IA. Revisar antes de publicar.]');
  update public.events set pre_release = v_texto where id = e.id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (null, e.empresa_id, 'producao_texto_simples', 'events', e.id::text, jsonb_build_object('pre_release', e.pre_release), jsonb_build_object('tarefa_id', t.id, 'pre_release', v_texto));
  return public.producao_encerrar(p_tarefa, 'aguardando_editor', jsonb_build_object('caracteres', length(v_texto)));
end $f$;

-- 6) trava: chamada automática de IA só sai com tarefa reservada, de carteira em piloto, e uma vez só -----------------
create or replace function app_private.producao_autoriza_chamada() returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare t public.producao_tarefas; a public.carteira_autonomia;
begin
  if new.status <> 'pendente' or coalesce(new.metadata ->> 'origem', '') <> 'automatica' then return new; end if;
  select * into t from public.producao_tarefas where id = nullif(new.metadata ->> 'tarefa_id', '')::uuid for update;
  if not found or t.modo <> 'piloto' or t.situacao <> 'em_execucao' or t.reservada_ate < now() or t.responsavel <> 'ia' or t.event_id is distinct from new.event_id or t.carteira_id is distinct from new.carteira_id then
    raise exception 'automatica_nao_autorizada:tarefa' using errcode = '42501'; end if;
  select * into a from public.carteira_autonomia where carteira_id = t.carteira_id and vigente;
  if not found or a.modo <> 'piloto' then raise exception 'automatica_nao_autorizada:carteira_fora_do_piloto' using errcode = '42501'; end if;
  if app_private.producao_parada(a) is not null then raise exception 'automatica_nao_autorizada:interrompida' using errcode = '42501'; end if;
  if (select count(*) from public.api_execucoes z where z.metadata ->> 'tarefa_id' = t.id::text and z.status in ('pendente','sucesso','erro')) >= t.limite_chamadas then
    raise exception 'automatica_nao_autorizada:limite_da_tarefa' using errcode = '42501'; end if;
  return new;
end $f$;
drop trigger if exists trg_zy_producao on public.api_execucoes;
create trigger trg_zy_producao before insert on public.api_execucoes for each row execute function app_private.producao_autoriza_chamada();
create index if not exists idx_api_execucoes_tarefa on public.api_execucoes ((metadata ->> 'tarefa_id')) where metadata ? 'tarefa_id';

do $$ declare f text; begin
  foreach f in array array['public.producao_planejar(uuid)','public.producao_reservar(uuid, text, int)','public.producao_encerrar(uuid, text, jsonb, uuid)','public.producao_texto_simples(uuid)'] loop
    execute 'revoke all on function ' || f || ' from public, anon, authenticated'; execute 'grant execute on function ' || f || ' to service_role'; end loop;
  foreach f in array array['public.carteira_autonomia_salvar(uuid, jsonb)','public.producao_simular(uuid, jsonb, timestamptz)'] loop
    execute 'revoke all on function ' || f || ' from public, anon'; execute 'grant execute on function ' || f || ' to authenticated, service_role'; end loop;
end $$;
revoke all on function app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz), app_private.producao_candidatos(public.carteira_autonomia, timestamptz), app_private.producao_parada(public.carteira_autonomia),
  app_private.producao_autoriza_chamada(), app_private.producao_tarefa_imutavel(), app_private.carteira_autonomia_imutavel(), app_private.especialistas_erro(jsonb) from public;
grant execute on function app_private.especialistas_erro(jsonb) to authenticated, service_role;   -- usada pelo check da tabela
commit;
