-- PENDENTE: não aplicar em produção sem aprovação. Desfaz com 20261231_ia_por_carteira_rollback.sql.
-- Exige 20261227_metas_temas_dossies.sql e 20261129090000_ia_elegibilidade_assistida.sql (já aplicadas).
--
-- O que muda:
--   carteira_ia                    configuração de IA por carteira e módulo, versionada (uma vigente):
--                                    atualidade = janelas que separam fato novo, desdobramento e histórico
--                                    prompt     = texto editorial que antes ficava no código da função
--   app_private.evento_atualidade  classifica o evento só com datas já gravadas. Não usa IA e não grava nada
--   ia_elegibilidade_evento_para_ia  passa a incluir a atualidade. A função atual não é reescrita: é renomeada para
--                                    ia_elegibilidade_evento_base e chamada pela nova, então o rollback devolve a mesma
--   carteira_ia_salvar / carteira_ia_simular  o master altera a configuração e vê antes quantos fatos cada janela libera
-- Nenhum evento, nota, status, rascunho ou execução de IA é alterado.
begin;

-- 1) tabela -------------------------------------------------------------------------------------------------
-- Devolve o problema encontrado ou null. É a mesma conta na tabela e na tela.
create or replace function app_private.carteira_ia_erro(a jsonb, p jsonb) returns text
language plpgsql immutable set search_path to 'pg_catalog' as $f$
declare k text;
begin
  if jsonb_typeof(a) is distinct from 'object' or jsonb_typeof(p) is distinct from 'object' then return 'atualidade e prompt devem ser objetos'; end if;
  select x into k from jsonb_object_keys(a) x where x not in ('dias_fato_novo','dias_desdobramento','dias_mesmo_fato','marcos','classes') limit 1;
  if k is not null then return 'parâmetro de atualidade desconhecido: ' || k; end if;
  select x into k from jsonb_object_keys(p) x where x not in ('orientacao','abordagem','criterios') limit 1;
  if k is not null then return 'parte de prompt desconhecida: ' || k; end if;
  foreach k in array array['dias_fato_novo','dias_desdobramento','dias_mesmo_fato'] loop
    if jsonb_typeof(a -> k) is distinct from 'number' or (a ->> k) !~ '^[0-9]{1,4}$' then return k || ' deve ser um número inteiro de dias'; end if;
  end loop;
  if (a ->> 'dias_fato_novo')::int not between 1 and 365 then return 'dias_fato_novo: de 1 a 365'; end if;
  if (a ->> 'dias_desdobramento')::int not between 1 and 730 then return 'dias_desdobramento: de 1 a 730'; end if;
  if (a ->> 'dias_mesmo_fato')::int > 90 then return 'dias_mesmo_fato: de 0 a 90'; end if;
  foreach k in array array['marcos','classes'] loop
    if jsonb_typeof(a -> k) is distinct from 'array' or exists (select 1 from jsonb_array_elements(a -> k) x where jsonb_typeof(x) <> 'string') then return k || ' deve ser uma lista de textos'; end if;
  end loop;
  if jsonb_array_length(a -> 'classes') = 0 or not (a -> 'classes') <@ '["fato_novo","desdobramento","historico"]'::jsonb then
    return 'classes: escolha entre fato_novo, desdobramento e historico'; end if;
  foreach k in array array['orientacao','abordagem','criterios'] loop
    if jsonb_typeof(p -> k) is distinct from 'string' or length(btrim(p ->> k)) < 20 then return 'prompt: falta o texto de ' || k; end if;
    if length(p ->> k) > 6000 then return 'prompt: ' || k || ' passa de 6.000 caracteres'; end if;
    if (p ->> k) ~ '\{\{|\}\}' then return 'prompt: ' || k || ' não pode ter chaves duplas'; end if;
  end loop;
  -- a tela e a fila leem estes rótulos da resposta
  if position('Título:' in p ->> 'abordagem') = 0 or position('Subtítulo:' in p ->> 'abordagem') = 0 or position('Abordagem:' in p ->> 'abordagem') = 0
     or position('rascunho_pre_release' in p ->> 'abordagem') = 0 then
    return 'prompt: a abordagem precisa manter os rótulos Título:, Subtítulo:, Abordagem: e o campo rascunho_pre_release'; end if;
  return null;
end $f$;

create table if not exists public.carteira_ia (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  modulo text not null check (modulo ~ '^m[0-9]+[a-z]?$'),
  versao int not null check (versao >= 1),
  vigente boolean not null default true,
  atualidade jsonb not null,
  prompt jsonb not null,
  observacao text,
  criada_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (carteira_id, modulo, versao),
  constraint carteira_ia_valida check (app_private.carteira_ia_erro(atualidade, prompt) is null)
);
create unique index if not exists uq_carteira_ia_vigente on public.carteira_ia (carteira_id, modulo) where vigente;
create index if not exists idx_carteira_ia_empresa on public.carteira_ia (empresa_id);

-- Versão gravada não é editada: só deixa de ser a vigente. Assim o texto usado em cada chamada continua conferível.
create or replace function app_private.carteira_ia_imutavel() returns trigger language plpgsql set search_path to 'pg_catalog' as $f$
begin
  if (to_jsonb(new) - 'vigente') is distinct from (to_jsonb(old) - 'vigente') then
    raise exception 'versão de prompt não é editada: grave uma nova versão' using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_confere on public.carteira_ia;
create trigger trg_confere before insert on public.carteira_ia for each row execute function app_private.confere_empresa_da_carteira();
drop trigger if exists trg_imutavel on public.carteira_ia;
create trigger trg_imutavel before update on public.carteira_ia for each row execute function app_private.carteira_ia_imutavel();
drop trigger if exists trg_audita on public.carteira_ia;
create trigger trg_audita after insert or update or delete on public.carteira_ia for each row execute function app_private.audita_config_carteira();

alter table public.carteira_ia enable row level security;
revoke all on public.carteira_ia from public, anon, authenticated;
drop policy if exists leitura_da_empresa on public.carteira_ia;
create policy leitura_da_empresa on public.carteira_ia for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id));
grant select on public.carteira_ia to authenticated;
grant select, insert, update on public.carteira_ia to service_role;

-- 2) atualidade ---------------------------------------------------------------------------------------------
-- data do fato: o ato comprovado mais recente até hoje. Valem a data do evento, os marcos dos tipos que a carteira
-- escolheu e qualquer marco de novidade material. Sem nenhum deles, vale a data de publicação. Data futura não conta.
-- já havia história: ato anterior no próprio evento, ou outro evento da mesma empresa e do mesmo processo, com
-- diferença maior que dias_mesmo_fato (decisão e publicação da mesma decisão são um fato só).
create or replace function app_private.evento_atualidade(p_event_id uuid, p_atualidade jsonb, p_dia date)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare e record; v_data date; v_origem text; v_ant date; v_dias int; v_classe text; v_folga int := (p_atualidade ->> 'dias_mesmo_fato')::int;
begin
  select id, empresa_id, processo, data_evento, data_publicacao into e from public.events where id = p_event_id;
  if not found then return null; end if;
  with atos as (
    select e.data_evento as d, 'data_evento' as o
    union all
    select t.data_marco, 'marco:' || t.tipo_marco from public.timeline_processual t
     where t.event_id = e.id and (p_atualidade -> 'marcos' ? t.tipo_marco
        or exists (select 1 from public.evidencias v where v.id = t.evidencia_id and v.campo_sustentado = 'novidade_material'))
  )
  select d, o into v_data, v_origem from atos where d <= p_dia order by d desc, o limit 1;
  if v_data is null and e.data_publicacao <= p_dia then v_data := e.data_publicacao; v_origem := 'data_publicacao'; end if;
  if v_data is null then return jsonb_build_object('classe', 'sem_data', 'data_fato', null, 'dias', null); end if;

  select max(d) into v_ant from (
    select e.data_evento as d
    union all select t.data_marco from public.timeline_processual t where t.event_id = e.id
    union all select o.data_evento from public.events o
     where o.empresa_id = e.empresa_id and o.id <> e.id and btrim(coalesce(e.processo, '')) <> '' and o.processo = e.processo
  ) x where d < v_data - v_folga;

  v_dias := p_dia - v_data;
  v_classe := case when v_ant is null and v_dias <= (p_atualidade ->> 'dias_fato_novo')::int then 'fato_novo'
                   when v_ant is not null and v_dias <= (p_atualidade ->> 'dias_desdobramento')::int then 'desdobramento'
                   else 'historico' end;
  return jsonb_build_object('classe', v_classe, 'data_fato', v_data, 'origem', v_origem, 'dias', v_dias, 'data_anterior', v_ant);
end $f$;

-- 3) elegibilidade ------------------------------------------------------------------------------------------
do $$ begin
  if to_regprocedure('public.ia_elegibilidade_evento_base(uuid)') is null then
    alter function public.ia_elegibilidade_evento_para_ia(uuid) rename to ia_elegibilidade_evento_base;
  end if;
end $$;

create or replace function public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; f jsonb; c record; a jsonb; v_flag text;
begin
  v := public.ia_elegibilidade_evento_base(p_event_id);
  if v is null or coalesce(v ->> 'encontrado', 'false') <> 'true' then return v; end if;
  f := coalesce(v -> 'flags', '{}'::jsonb);
  if v ->> 'modulo' not in ('M6_outorgas', 'M8_acidentes_ambientais', 'M9A_anm_movimentacoes') then return v; end if;   -- já sai como fora_de_escopo
  select versao, atualidade into c from public.carteira_ia
   where carteira_id = (v ->> 'carteira_id')::uuid and modulo = lower(split_part(v ->> 'modulo', '_', 1)) and vigente;
  if not found then
    a := jsonb_build_object('classe', 'sem_configuracao'); v_flag := 'atualidade_sem_configuracao';
  else
    a := app_private.evento_atualidade(p_event_id, c.atualidade, (now() at time zone 'America/Sao_Paulo')::date) || jsonb_build_object('config_versao', c.versao);
    v_flag := case when a ->> 'classe' = 'sem_data' then 'sem_data_do_fato'
                   when c.atualidade -> 'classes' ? (a ->> 'classe') then null
                   when a ->> 'classe' = 'historico' then 'fato_historico'
                   else 'classe_fora_da_carteira' end;
  end if;
  if v_flag is not null then f := f || jsonb_build_object(v_flag, true); end if;
  return v || jsonb_build_object('flags', f, 'elegivel', f = '{}'::jsonb, 'atualidade', a);
end $f$;
revoke all on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) from public, anon, authenticated;
grant execute on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) to service_role;

-- 4) gravar e simular ---------------------------------------------------------------------------------------
create or replace function public.carteira_ia_salvar(p_carteira uuid, p_modulo text, p_atualidade jsonb, p_prompt jsonb, p_observacao text default null)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_ia; v_erro text;
begin
  if not app_private.is_master() then raise exception 'só o master altera a IA da carteira' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  v_erro := app_private.carteira_ia_erro(p_atualidade, p_prompt);
  if v_erro is not null then raise exception '%', v_erro using errcode = 'check_violation'; end if;
  select * into v from public.carteira_ia where carteira_id = p_carteira and modulo = p_modulo and vigente;
  if found and v.atualidade = p_atualidade and v.prompt = p_prompt then return to_jsonb(v); end if;   -- nada mudou: não cria versão
  update public.carteira_ia set vigente = false where carteira_id = p_carteira and modulo = p_modulo and vigente;
  insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt, observacao)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira, p_modulo,
          coalesce((select max(versao) from public.carteira_ia where carteira_id = p_carteira and modulo = p_modulo), 0) + 1, p_atualidade, p_prompt, p_observacao)
  returning * into v;
  return to_jsonb(v);
end $f$;

-- Quantos fatos em apuração caem em cada classe com estas janelas. Só lê: serve para escolher o número antes de salvar.
create or replace function public.carteira_ia_simular(p_carteira uuid, p_modulo text, p_atualidade jsonb, p_dia date default null)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid := app_private.exige_acesso_carteira(p_carteira); v_dia date := coalesce(p_dia, (now() at time zone 'America/Sao_Paulo')::date); v jsonb; v_erro text;
begin
  v_erro := app_private.carteira_ia_erro(p_atualidade, jsonb_build_object('orientacao', repeat('x', 20), 'criterios', repeat('x', 20), 'abordagem', 'Título: Subtítulo: Abordagem: rascunho_pre_release'));
  if v_erro is not null then raise exception '%', v_erro using errcode = 'check_violation'; end if;
  select jsonb_build_object('total', count(*), 'sem_ia', count(*) filter (where not ia), 'classes', jsonb_build_object(
           'fato_novo', count(*) filter (where c = 'fato_novo'), 'desdobramento', count(*) filter (where c = 'desdobramento'),
           'historico', count(*) filter (where c = 'historico'), 'sem_data', count(*) filter (where c = 'sem_data')),
         'sem_ia_nas_classes', count(*) filter (where not ia and p_atualidade -> 'classes' ? c)) into v
    from (select app_private.evento_atualidade(e.id, p_atualidade, v_dia) ->> 'classe' as c,
                 exists (select 1 from public.api_execucoes x where x.event_id = e.id and x.operacao = 'analise_editorial' and x.status = 'sucesso') as ia
            from public.events e
           where e.empresa_id = v_emp and e.carteira_id = p_carteira and e.status_editorial::text = 'em_apuracao'
             and lower(split_part(e.modulo::text, '_', 1)) = p_modulo) q;
  return v;
end $f$;

do $$ declare f text; begin
  foreach f in array array['public.carteira_ia_salvar(uuid, text, jsonb, jsonb, text)','public.carteira_ia_simular(uuid, text, jsonb, date)'] loop
    execute 'revoke all on function ' || f || ' from public, anon';
    execute 'grant execute on function ' || f || ' to authenticated, service_role';
  end loop;
end $$;
revoke all on function app_private.carteira_ia_erro(jsonb, jsonb), app_private.carteira_ia_imutavel(), app_private.evento_atualidade(uuid, jsonb, date) from public;
grant execute on function app_private.carteira_ia_erro(jsonb, jsonb) to authenticated, service_role;   -- usada pelo check da tabela

-- 5) versão 1 -----------------------------------------------------------------------------------------------
-- Só para carteira que já tem evento do módulo e ainda não tem configuração. O texto é o da V5, letra por letra
-- (supabase/functions/tests/prompt_carteira_test.ts compara com o hash congelado).
insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt, observacao)
select c.empresa_id, c.id, s.modulo, 1,
       jsonb_build_object('dias_fato_novo', s.novo, 'dias_desdobramento', s.desdobramento, 'dias_mesmo_fato', 7, 'marcos', to_jsonb(s.marcos), 'classes', '["fato_novo","desdobramento"]'::jsonb),
       jsonb_build_object('orientacao', s.orientacao, 'abordagem', $t$produza um pacote editorial final. Em "texto", use exatamente os rótulos "Título:", "Subtítulo:" e "Abordagem:", com título informativo, subtítulo que acrescente contexto e ângulo de apuração. Em "rascunho_pre_release", redija 80 a 120 palavras em português jornalístico, claro e pronto para revisão humana: abra pelo fato novo; explique quem fez o quê, onde e quando apenas se constar no dossiê; contextualize o instrumento/decisão e o efeito documentado; encerre com prazo, próximos passos ou lacunas somente quando sustentados. Identifique consulta/proposta como não aprovada quando o dossiê disser que está em consulta. Atribua a informação à fonte oficial quando identificável. Não invente nem transforme hipótese em fato; se faltarem dados para um texto responsável, use null e explique em "lacunas".$t$, 'criterios', $t$Classifique o gatilho pontuável pelo incidente e pelos impactos documentados; porte ou notoriedade da empresa não entram nessa classificação e não criam gatilho. Use CRITICO, ALTA, MEDIA ou BAIXA apenas com evidência concreta de impacto, dano ou risco; ROTINA para movimentação administrativa sem impacto relevante documentado; NAO_AVALIAVEL quando faltarem evidências. Em categorias, escolha apenas as sustentadas: contaminacao, dano_ambiental, impacto_social, impacto_cultural, area_protegida, risco_estrutural, interrupcao_servico_essencial, perda_direito_minerario, outorga_agua, ato_administrativo_rotineiro, nenhum ou indeterminado. Cite em citacoes as evidências que sustentam a classificação. ROTINA usa ato_administrativo_rotineiro ou nenhum; NAO_AVALIAVEL usa indeterminado. Não deduza contaminação, dano, risco, causa ou responsabilidade. Perda, decadência ou extinção de direito minerário, por si só, não é gatilho grave: classifique pelo motivo e impactos concretos, como contaminação ou incidência em área protegida. Não atribua score, nota ou prioridade, nem altere o estágio provisório/final; esta avaliação assistida continua sujeita a revisão humana. A nota de score e a prioridade editorial servem apenas para ordenar a fila; nunca deixe de analisar ou de preparar pré-release por score baixo, prioridade D ou falta de score. Se fato_confirmado contiver ao menos um fato concreto, preencha rascunho_pre_release com um parágrafo factual de 80 a 120 palavras para revisão humana, mesmo quando o fato for uma movimentação rotineira ou de baixa prioridade. Nesse caso, trate-o como alerta factual, sem inflar relevância nem recomendar publicação. Use null somente se nenhum fato puder ser afirmado com segurança, explicando a lacuna em lacunas.$t$),
       'Versão 1: texto igual ao que estava no código (V5) e janelas propostas em 29/12/2026'
  from (values
    ('m6', 'M6_outorgas', 30, 60, '{}'::text[], $t$Reavalie os impactos documentados e separe-os do vínculo minerário, que pode não estar provado.$t$),
    ('m8', 'M8_acidentes_ambientais', 30, 60, '{}'::text[], $t$Reavalie o fato e os impactos documentados para detectar gatilho pontuável, sem presumir vínculo causal com mineração.$t$),
    ('m9a', 'M9A_anm_movimentacoes', 45, 90, '{decisao,publicacao}'::text[], $t$Reavalie a mudança e o motivo documentado para detectar gatilho pontuável. Perda de direito minerário sem impacto grave comprovado pode ser rotina ou baixa relevância.$t$)
  ) as s(modulo, enum, novo, desdobramento, marcos, orientacao)
  join public.carteiras c on exists (select 1 from public.events e where e.carteira_id = c.id and e.modulo::text = s.enum)
 where not exists (select 1 from public.carteira_ia x where x.carteira_id = c.id and x.modulo = s.modulo);

commit;
