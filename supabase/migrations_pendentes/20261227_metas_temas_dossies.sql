-- PENDENTE: não aplicar em produção sem aprovação. Desfaz com 20261227_metas_temas_dossies_rollback.sql.
-- Exige 20261226_regras_por_carteira.sql (já aplicada em 26/12/2026).
--
-- O que muda: três tabelas novas e funções de leitura. Nenhuma tabela existente é alterada e nenhum registro é mexido.
--   carteira_temas          temas e subtemas de cada carteira, com prioridade, critérios de reconhecimento e metas de cobertura
--   carteira_metas          metas de estoque e produção por carteira, versionadas (uma vigente)
--   dossies_enriquecimento  protocolo G01 a G10 por evento, só acrescenta versões
--   carteira_indicadores    estoque, produção (4 contagens), cobertura por tema, concentração e alertas. Só lê
--   carteira_reabastecimento  o que já existe no acervo e pode virar matéria. Só lê: não coleta, não chama IA
-- Tema não reclassifica nada: o vínculo entre evento e tema é calculado na hora da leitura.
begin;

-- 1) temas --------------------------------------------------------------------------------------------------
create table if not exists public.carteira_temas (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  tema_pai_id uuid,
  chave text not null check (chave ~ '^[a-z0-9][a-z0-9-]{2,79}$'),
  nome text not null check (btrim(nome) <> ''),
  descricao text,
  prioridade int not null default 3 check (prioridade between 1 and 5),
  situacao text not null default 'rascunho' check (situacao in ('rascunho','ativo','suspenso')),
  criterios jsonb not null default '{}'::jsonb,        -- {"termos": [], "modulos": [], "tipos_evento": []}
  meta_eventos_janela int check (meta_eventos_janela >= 0),          -- cobertura desejada na janela da carteira
  participacao_desejada numeric(5,2) check (participacao_desejada between 0 and 100),  -- referência, não é cota
  intervalo_maximo_horas int not null default 72 check (intervalo_maximo_horas between 1 and 8760),
  versao int not null default 1,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (carteira_id, chave), unique (id, carteira_id),
  foreign key (tema_pai_id, carteira_id) references public.carteira_temas (id, carteira_id),
  check (tema_pai_id is distinct from id),
  check (jsonb_typeof(criterios) = 'object' and criterios - array['termos','modulos','tipos_evento'] = '{}'::jsonb)
);
create index if not exists idx_carteira_temas_empresa on public.carteira_temas (empresa_id);

-- 2) metas --------------------------------------------------------------------------------------------------
create table if not exists public.carteira_metas (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid not null references public.carteiras(id),
  versao int not null,
  vigente boolean not null default true,
  estoque_minimo int not null default 10 check (estoque_minimo between 0 and 1000),
  producao_diaria int not null default 10 check (producao_diaria between 0 and 1000),
  janela_dias int not null default 21 check (janela_dias between 1 and 365),
  dias_fato_novo int not null default 7 check (dias_fato_novo between 1 and 90),
  max_participacao_tema numeric(5,2) not null default 60 check (max_participacao_tema between 1 and 100),
  max_participacao_fonte numeric(5,2) not null default 70 check (max_participacao_fonte between 1 and 100),
  status_estoque text[] not null default array['pronto_para_publicar','liberado_para_pre_release']
    check (cardinality(status_estoque) > 0 and status_estoque <@ array['pronto_para_publicar','liberado_para_pre_release','em_apuracao','rascunho','pendente']),
  observacao text,
  criada_por uuid default auth.uid(),
  created_at timestamptz not null default now(),
  unique (carteira_id, versao)
);
create unique index if not exists uq_carteira_metas_vigente on public.carteira_metas (carteira_id) where vigente;

-- 3) dossiê de enriquecimento -------------------------------------------------------------------------------
create table if not exists public.dossies_enriquecimento (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  event_id uuid not null references public.events(id),
  versao int not null check (versao >= 1),
  etapa text not null check (etapa in ('reanalise','fontes_complementares')),
  hash_conteudo text not null,
  conteudo jsonb not null check (conteudo ->> 'schema' is not distinct from 'radar-dossie/1'),
  created_at timestamptz not null default now(),
  unique (event_id, versao), unique (event_id, hash_conteudo)
);

-- 4) integridade e auditoria --------------------------------------------------------------------------------
create or replace function app_private.confere_empresa_da_carteira()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid;
begin
  if tg_table_name = 'dossies_enriquecimento' then
    if tg_op = 'UPDATE' then raise exception 'dossiê não é editado: grave uma nova versão' using errcode = 'check_violation'; end if;
    select empresa_id into v_emp from public.events where id = new.event_id;
  else
    select empresa_id into v_emp from public.carteiras where id = new.carteira_id;
  end if;
  if v_emp is null or (new.empresa_id is not null and new.empresa_id <> v_emp) then
    raise exception 'registro de outra empresa' using errcode = 'check_violation';
  end if;
  new.empresa_id := v_emp;
  if tg_table_name = 'carteira_temas' and tg_op = 'UPDATE' then
    new.carteira_id := old.carteira_id; new.chave := old.chave;   -- identidade do tema não muda
    new.versao := old.versao + 1; new.updated_at := now();
  end if;
  return new;
end $f$;
drop trigger if exists trg_confere on public.carteira_temas;
create trigger trg_confere before insert or update on public.carteira_temas for each row execute function app_private.confere_empresa_da_carteira();
drop trigger if exists trg_confere on public.carteira_metas;
create trigger trg_confere before insert or update on public.carteira_metas for each row execute function app_private.confere_empresa_da_carteira();
drop trigger if exists trg_confere on public.dossies_enriquecimento;
create trigger trg_confere before insert or update on public.dossies_enriquecimento for each row execute function app_private.confere_empresa_da_carteira();

create or replace function app_private.audita_config_carteira()
returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb := case when tg_op = 'DELETE' then to_jsonb(old) else to_jsonb(new) end;
begin
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), (v ->> 'empresa_id')::uuid, tg_table_name || '_' || lower(tg_op), tg_table_name, v ->> 'id',
          case when tg_op <> 'INSERT' then to_jsonb(old) end, case when tg_op <> 'DELETE' then to_jsonb(new) end);
  return null;
end $f$;
drop trigger if exists trg_audita on public.carteira_temas;
create trigger trg_audita after insert or update or delete on public.carteira_temas for each row execute function app_private.audita_config_carteira();
drop trigger if exists trg_audita on public.carteira_metas;
create trigger trg_audita after insert or update or delete on public.carteira_metas for each row execute function app_private.audita_config_carteira();
revoke all on function app_private.confere_empresa_da_carteira(), app_private.audita_config_carteira() from public;

-- 5) acesso -------------------------------------------------------------------------------------------------
do $$ declare t text; begin
  foreach t in array array['carteira_temas','carteira_metas','dossies_enriquecimento'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from public, anon, authenticated', t);
    execute format('drop policy if exists leitura_da_empresa on public.%I', t);
    execute format('create policy leitura_da_empresa on public.%I for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id))', t);
    execute format('grant select on public.%I to authenticated', t);
    execute format('grant select, insert, update on public.%I to service_role', t);
  end loop;
end $$;
grant insert, update on public.carteira_temas to authenticated;
drop policy if exists escrita_do_master on public.carteira_temas;
create policy escrita_do_master on public.carteira_temas for insert to authenticated with check ((select app_private.is_master()));
drop policy if exists edicao_do_master on public.carteira_temas;
create policy edicao_do_master on public.carteira_temas for update to authenticated
  using ((select app_private.is_master())) with check ((select app_private.is_master()));

-- Metas entram só por aqui: cria versão nova e aposenta a anterior na mesma transação.
create or replace function public.carteira_metas_salvar(p_carteira uuid, p_metas jsonb)
returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v public.carteira_metas; a public.carteira_metas; v_extra text;
begin
  if not app_private.is_master() then raise exception 'só o master altera metas' using errcode = 'insufficient_privilege'; end if;
  perform 1 from public.carteiras where id = p_carteira for update;
  if not found then raise exception 'carteira não encontrada' using errcode = 'no_data_found'; end if;
  select string_agg(k, ', ') into v_extra from jsonb_object_keys(p_metas) k
   where k not in ('estoque_minimo','producao_diaria','janela_dias','dias_fato_novo','max_participacao_tema','max_participacao_fonte','status_estoque','observacao');
  if v_extra is not null then raise exception 'metas desconhecidas: %', v_extra using errcode = 'check_violation'; end if;
  select * into a from public.carteira_metas where carteira_id = p_carteira and vigente;
  update public.carteira_metas set vigente = false where carteira_id = p_carteira and vigente;
  insert into public.carteira_metas (empresa_id, carteira_id, versao, estoque_minimo, producao_diaria, janela_dias, dias_fato_novo,
                                     max_participacao_tema, max_participacao_fonte, status_estoque, observacao)
  values ((select empresa_id from public.carteiras where id = p_carteira), p_carteira,
          coalesce((select max(versao) from public.carteira_metas where carteira_id = p_carteira), 0) + 1,
          coalesce((p_metas ->> 'estoque_minimo')::int, a.estoque_minimo, 10), coalesce((p_metas ->> 'producao_diaria')::int, a.producao_diaria, 10),
          coalesce((p_metas ->> 'janela_dias')::int, a.janela_dias, 21), coalesce((p_metas ->> 'dias_fato_novo')::int, a.dias_fato_novo, 7),
          coalesce((p_metas ->> 'max_participacao_tema')::numeric, a.max_participacao_tema, 60),
          coalesce((p_metas ->> 'max_participacao_fonte')::numeric, a.max_participacao_fonte, 70),
          coalesce(case when jsonb_typeof(p_metas -> 'status_estoque') = 'array' then array(select jsonb_array_elements_text(p_metas -> 'status_estoque')) end,
                   a.status_estoque, array['pronto_para_publicar','liberado_para_pre_release']),
          p_metas ->> 'observacao')
  returning * into v;
  return to_jsonb(v);
end $f$;

-- 6) leitura ------------------------------------------------------------------------------------------------
create or replace function app_private.texto_simples(t text) returns text language sql immutable parallel safe set search_path to 'pg_catalog' as $f$
  select translate(lower(coalesce(t, '')), 'áàâãäéèêëíìîïóòôõöúùûüç', 'aaaaaeeeeiiiiooooouuuuc') $f$;

-- Regra com um tema só define o tema do evento que criou; nos demais casos valem os critérios do tema.
create or replace function app_private.evento_no_tema(e public.events, t public.carteira_temas, p_regras jsonb)
returns boolean language sql stable set search_path to 'public', 'pg_catalog' as $f$
  select case
    when jsonb_array_length(coalesce(p_regras -> (e.regra_evento_id::text), '[]'::jsonb)) = 1 then p_regras -> (e.regra_evento_id::text) ->> 0 = t.chave
    when t.criterios = '{}'::jsonb then coalesce(p_regras -> (e.regra_evento_id::text) ? t.chave, false)
    else (not t.criterios ? 'modulos' or t.criterios -> 'modulos' ?| array[coalesce(e.modulo::text, ''), split_part(coalesce(e.modulo::text, ''), '_', 1)])  -- 'M7' ou 'M7_copam_cmi'
     and (not t.criterios ? 'tipos_evento' or t.criterios -> 'tipos_evento' ? coalesce(e.tipo_evento, ''))
     and (not t.criterios ? 'termos' or exists (
           select 1 from jsonb_array_elements_text(t.criterios -> 'termos') x
            where position(app_private.texto_simples(x) in app_private.texto_simples(concat_ws(' ', e.titulo_fato, e.resumo_factual, e.atividade, e.decisao, e.palavras_chave))) > 0))
  end $f$;

create or replace function app_private.exige_acesso_carteira(p_carteira uuid) returns uuid
language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid;
begin
  select empresa_id into v_emp from public.carteiras where id = p_carteira;
  if v_emp is null or not (coalesce(auth.role(), '') = 'service_role' or app_private.usuario_tem_acesso_empresa(v_emp)) then
    raise exception 'carteira não encontrada ou sem acesso' using errcode = 'insufficient_privilege';
  end if;
  return v_emp;
end $f$;

create or replace function public.carteira_indicadores(p_carteira uuid, p_dia date default null)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare
  v_emp uuid := app_private.exige_acesso_carteira(p_carteira);
  v_dia date := coalesce(p_dia, (now() at time zone 'America/Sao_Paulo')::date);
  m public.carteira_metas; v_regras jsonb; v_estoque int; v_prod jsonb; v_temas jsonb; v_fontes jsonb; v_novidades int; v_total int;
  v_alertas jsonb := '[]'::jsonb; v_entregues int; v_exec jsonb; r jsonb; v_custo numeric; v_sem_tema int;
begin
  select * into m from public.carteira_metas where carteira_id = p_carteira and vigente;
  if not found then
    m.estoque_minimo := 10; m.producao_diaria := 10; m.janela_dias := 21; m.dias_fato_novo := 7; m.versao := 0;
    m.max_participacao_tema := 60; m.max_participacao_fonte := 70; m.status_estoque := array['pronto_para_publicar','liberado_para_pre_release'];
  end if;
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras
    from public.regras_evento where carteira_id = p_carteira;

  -- estoque: matéria pronta, ainda não publicada. O mesmo fato em dois eventos conta uma vez.
  select count(distinct coalesce(nullif(app_private.texto_simples(e.titulo_fato), ''), e.id::text) || coalesce(e.processo, '') || coalesce(e.data_evento::text, '')) into v_estoque
    from public.events e
   where e.empresa_id = v_emp and e.status_editorial::text = any (m.status_estoque) and btrim(coalesce(e.pre_release, '')) <> ''
     and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null));

  -- produção do dia: a primeira entrega de texto de um evento é matéria nova; as seguintes não
  with entregas as (
    select f.event_id, f.aplicado_em as em, btrim(coalesce(f.pre_release_anterior, '')) <> '' as tinha from public.fila_pre_release_aplicacoes f
    union all
    select f.event_id, f.criado_em, btrim(coalesce(f.pre_release_anterior, '')) <> '' from public.fila_pre_release_manuales f
  ), marcadas as (
    select x.event_id, x.em, x.tinha, row_number() over (partition by x.event_id order by x.em, x.tinha) as n, lag(x.em) over (partition by x.event_id order by x.em, x.tinha) as anterior
      from entregas x
  ), dia as (
    select d.event_id, d.em, case
        when d.n = 1 and not d.tinha and e.created_at >= d.em - make_interval(days => m.dias_fato_novo) then 'pautas_novas'
        when d.n = 1 and not d.tinha then 'entregas_do_acervo'
        when exists (select 1 from public.execucoes ex, jsonb_array_elements(case when jsonb_typeof(ex.totais -> 'novidades') = 'array' then ex.totais -> 'novidades' else '[]'::jsonb end) nv
                      where ex.empresa_id = v_emp and ex.inicio between coalesce(d.anterior, e.created_at) and d.em and nv ->> 'event_id' = d.event_id::text) then 'atualizacoes_materiais'
        else 'complementacoes' end as tipo
      from marcadas d join public.events e on e.id = d.event_id
     where (d.em at time zone 'America/Sao_Paulo')::date = v_dia and e.empresa_id = v_emp
       and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
  ), por_evento as (  -- editar cinco vezes o mesmo texto no dia é um trabalho só
    select event_id, min(case tipo when 'pautas_novas' then 1 when 'entregas_do_acervo' then 2 when 'atualizacoes_materiais' then 3 else 4 end) as t from dia group by event_id
  )
  select jsonb_build_object('pautas_novas', count(*) filter (where t = 1), 'entregas_do_acervo', count(*) filter (where t = 2),
                            'atualizacoes_materiais', count(*) filter (where t = 3), 'complementacoes', count(*) filter (where t = 4)) into v_prod from por_evento;
  v_entregues := (v_prod ->> 'pautas_novas')::int + (v_prod ->> 'entregas_do_acervo')::int;

  select count(*) into v_novidades
    from public.execucoes ex, jsonb_array_elements(case when jsonb_typeof(ex.totais -> 'novidades') = 'array' then ex.totais -> 'novidades' else '[]'::jsonb end) nv
    join public.events e on e.id::text = nv ->> 'event_id'
   where ex.empresa_id = v_emp and e.carteira_id = p_carteira and (ex.inicio at time zone 'America/Sao_Paulo')::date = v_dia;

  -- cobertura por tema e concentração, na janela da carteira
  with ev as materialized (
    select e as linha, e.id, e.fonte_id from public.events e
     where e.empresa_id = v_emp and e.status_editorial::text not in ('arquivado','descartado') and e.created_at >= v_dia - m.janela_dias
       and (e.created_at at time zone 'America/Sao_Paulo')::date <= v_dia
       and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
  ), tm as (select t from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), casados as materialized (select ev.id, (tm.t).id as tema from ev cross join tm where app_private.evento_no_tema(ev.linha, tm.t, v_regras)
  ), ex as (  -- leitura que serviu ao tema: pelas regras que o citam, ou pelo módulo que ainda roda pelas cartas
    select (tm.t).id as tema, x.inicio, x.status_final from tm join public.execucoes x on x.empresa_id = v_emp and x.inicio >= now() - interval '90 days'
     where exists (select 1 from public.regras_evento g where g.carteira_id = p_carteira and g.config_json -> 'temas' ? (tm.t).chave
                    and (x.totais #>> '{regra,id}' = g.id::text or x.totais -> 'regras_adicionais' @> jsonb_build_array(jsonb_build_object('id', g.id))))
        or (x.carteira_id = p_carteira and exists (select 1 from jsonb_array_elements_text(coalesce((tm.t).criterios -> 'modulos', '[]'::jsonb)) md
                                                    where x.id_execucao like split_part(md, '_', 1) || '-%'))
  ), n as (select count(*)::int as total from ev)
  select (select total from n), coalesce(jsonb_agg(jsonb_build_object(
      'id', (tm.t).id, 'chave', (tm.t).chave, 'nome', (tm.t).nome, 'tema_pai_id', (tm.t).tema_pai_id, 'prioridade', (tm.t).prioridade, 'situacao', (tm.t).situacao,
      'eventos_janela', c.q, 'meta_eventos_janela', (tm.t).meta_eventos_janela, 'participacao', case when n.total > 0 then round(100.0 * c.q / n.total, 1) else 0 end,
      'participacao_desejada', (tm.t).participacao_desejada, 'intervalo_maximo_horas', (tm.t).intervalo_maximo_horas,
      'regras', (select count(*) from public.regras_evento g where g.carteira_id = p_carteira and g.config_json -> 'temas' ? (tm.t).chave and g.status_homologacao not in ('obsoleta','suspensa')),
      'regras_ligadas', (select count(*) from public.regras_evento g where g.carteira_id = p_carteira and g.config_json -> 'temas' ? (tm.t).chave and g.ativo),
      'ultima_verificacao', (select max(inicio) from ex where ex.tema = (tm.t).id and ex.status_final in ('concluída','parcial')),
      'ultima_tentativa', (select max(inicio) from ex where ex.tema = (tm.t).id),
      'ultima_situacao', (select status_final from ex where ex.tema = (tm.t).id order by inicio desc limit 1)) order by (tm.t).prioridade, (tm.t).nome), '[]'::jsonb),
      (select count(*) from ev where not exists (select 1 from casados k where k.id = ev.id))
    into v_total, v_temas, v_sem_tema
    from n left join tm on true left join lateral (select count(*)::int as q from casados k where k.tema = (tm.t).id) c on true where (tm.t).id is not null;
  if v_total is null then
    select count(*) into v_total from public.events e where e.empresa_id = v_emp and e.carteira_id = p_carteira
       and e.status_editorial::text not in ('arquivado','descartado') and e.created_at >= v_dia - m.janela_dias;
    v_sem_tema := v_total;
  end if;

  select coalesce(jsonb_agg(jsonb_build_object('fonte_id', s.id, 'nome', s.nome, 'ativa', s.ativa, 'eventos_janela', q.n,
           'participacao', case when v_total > 0 then round(100.0 * q.n / v_total, 1) else 0 end,
           'regras_ligadas', (select count(*) from public.regras_evento g where g.fonte_id = s.id and g.carteira_id = p_carteira and g.ativo),
           'ultima_situacao', u.status_final, 'ultima_leitura', u.inicio) order by q.n desc, s.nome), '[]'::jsonb) into v_fontes
    from public.carteira_fontes cf join public.sources s on s.id = cf.source_id
    cross join lateral (select count(*)::int as n from public.events e where e.empresa_id = v_emp and e.carteira_id = p_carteira and e.fonte_id = s.id
                          and e.status_editorial::text not in ('arquivado','descartado') and e.created_at >= v_dia - m.janela_dias) q
    left join lateral (select x.status_final, x.inicio from public.log_coleta l join public.execucoes x on x.id = l.execucao_id where l.source_id = s.id order by x.inicio desc limit 1) u on true
   where cf.carteira_id = p_carteira;

  select jsonb_build_object('chamadas', count(*), 'custo_usd', coalesce(sum(custo_estimado_usd), 0)) into v_exec
    from public.api_execucoes a left join public.events e on e.id = a.event_id
   where a.empresa_id = v_emp and coalesce(a.carteira_id, e.carteira_id) = p_carteira and (a.data_inicio at time zone 'America/Sao_Paulo')::date = v_dia and a.status = 'success';

  -- alertas: cada um diz o que foi verificado. Insuficiência é explicada, nunca preenchida.
  if v_estoque < m.estoque_minimo then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'estoque_abaixo_da_meta', 'texto', format('%s de %s matérias prontas em estoque', v_estoque, m.estoque_minimo));
  end if;
  if v_entregues < m.producao_diaria then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'producao_abaixo_da_meta', 'texto', format('%s de %s matérias novas no dia', v_entregues, m.producao_diaria));
  end if;
  if jsonb_array_length(v_temas) = 0 then
    v_alertas := v_alertas || jsonb_build_object('tipo', 'sem_temas', 'texto', 'nenhum tema cadastrado: a cobertura não pode ser medida');
  end if;
  for r in select * from jsonb_array_elements(v_temas) loop
    if (r ->> 'ultima_tentativa') is null and (r ->> 'regras_ligadas')::int = 0 then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'tema_sem_monitoramento', 'tema', r ->> 'chave', 'texto', format('%s: nenhuma regra ligada nem leitura nos últimos 90 dias', r ->> 'nome'));
    elsif (r ->> 'ultima_situacao') = 'falha' then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'fonte_indisponivel', 'tema', r ->> 'chave', 'texto', format('%s: a última leitura da fonte falhou', r ->> 'nome'));
    elsif (r ->> 'ultima_verificacao') is null or (r ->> 'ultima_verificacao')::timestamptz < now() - make_interval(hours => (r ->> 'intervalo_maximo_horas')::int) then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'tema_nao_verificado', 'tema', r ->> 'chave', 'texto', format('%s: sem leitura concluída há mais de %s horas', r ->> 'nome', r ->> 'intervalo_maximo_horas'));
    elsif (r ->> 'eventos_janela')::int = 0 then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'sem_fato_novo', 'tema', r ->> 'chave', 'texto', format('%s: a fonte foi lida e não trouxe fato que passe pela regra em %s dias', r ->> 'nome', m.janela_dias));
    end if;
    if (r ->> 'eventos_janela')::int < coalesce((r ->> 'meta_eventos_janela')::int, 0) then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'cobertura_insuficiente', 'tema', r ->> 'chave', 'texto', format('%s: %s de %s fatos desejados em %s dias', r ->> 'nome', r ->> 'eventos_janela', r ->> 'meta_eventos_janela', m.janela_dias));
    end if;
    if v_total >= 5 and (r ->> 'tema_pai_id') is null and (r ->> 'participacao')::numeric > m.max_participacao_tema and jsonb_array_length(v_temas) > 1 then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'concentracao_de_tema', 'tema', r ->> 'chave', 'texto', format('%s responde por %s%% dos fatos da janela', r ->> 'nome', r ->> 'participacao'));
    end if;
  end loop;
  for r in select * from jsonb_array_elements(v_fontes) loop
    if v_total >= 5 and (r ->> 'participacao')::numeric > m.max_participacao_fonte then
      v_alertas := v_alertas || jsonb_build_object('tipo', 'concentracao_de_fonte', 'fonte', r ->> 'nome', 'texto', format('%s responde por %s%% dos fatos da janela', r ->> 'nome', r ->> 'participacao'));
    end if;
  end loop;

  return jsonb_build_object('carteira_id', p_carteira, 'dia', v_dia,
    'metas', jsonb_build_object('versao', m.versao, 'configurada', m.versao > 0, 'estoque_minimo', m.estoque_minimo, 'producao_diaria', m.producao_diaria, 'janela_dias', m.janela_dias,
                                'dias_fato_novo', m.dias_fato_novo, 'max_participacao_tema', m.max_participacao_tema, 'max_participacao_fonte', m.max_participacao_fonte, 'status_estoque', to_jsonb(m.status_estoque)),
    'estoque', v_estoque, 'producao', v_prod || jsonb_build_object('materias_novas', v_entregues), 'novidades_detectadas', v_novidades,
    'eventos_janela', v_total, 'eventos_sem_tema', v_sem_tema, 'temas', v_temas, 'fontes', v_fontes, 'ia', v_exec, 'alertas', v_alertas);
end $f$;

-- Acervo que pode virar matéria, do tema menos coberto para o mais coberto. A ação é uma sugestão para uma pessoa.
create or replace function public.carteira_reabastecimento(p_carteira uuid, p_limite int default 20)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid := app_private.exige_acesso_carteira(p_carteira); v_regras jsonb; v jsonb; v_dias int;
begin
  select coalesce(jsonb_object_agg(id::text, coalesce(config_json -> 'temas', '[]'::jsonb)), '{}'::jsonb) into v_regras from public.regras_evento where carteira_id = p_carteira;
  select coalesce((select janela_dias from public.carteira_metas where carteira_id = p_carteira and vigente), 21) into v_dias;
  with base as materialized (
    select e as linha, e.id, e.id_evento, e.titulo_fato, e.processo, e.data_evento, e.created_at, e.status_editorial::text as status, e.revisao_humana, e.carteira_id,
           btrim(coalesce(e.pre_release, '')) <> '' as tem_texto, s.score_normalizado, s.prioridade::text as prioridade,
           row_number() over (partition by app_private.texto_simples(e.titulo_fato), coalesce(e.processo, ''), e.data_evento order by e.created_at, e.id) as repeticao
      from public.events e
      left join lateral (select score_normalizado, prioridade from public.event_scores where event_id = e.id and vigente order by created_at desc limit 1) s on true
     where e.empresa_id = v_emp and (e.carteira_id = p_carteira or exists (select 1 from public.carteira_membros cm where cm.event_id = e.id and cm.carteira_id = p_carteira and cm.removido_em is null))
  ), aptos as materialized (
    select * from base b where status in ('novo','em_apuracao','rascunho','pendente') and repeticao = 1 and coalesce(revisao_humana, '') not ilike 'dispensad%'
       and exists (select 1 from public.evidencias v where v.event_id = b.id and not coalesce(v.superseded, false))
  ), tm as materialized (
    select t, (select count(*) from base b where b.created_at >= now() - make_interval(days => v_dias) and b.status not in ('arquivado','descartado') and app_private.evento_no_tema(b.linha, t, v_regras)) as q
      from public.carteira_temas t where t.carteira_id = p_carteira and t.situacao <> 'suspenso'
  ), ordenados as (
    select a.*, x.nome as tema, x.q from aptos a
      left join lateral (select (tm.t).nome as nome, tm.q from tm where app_private.evento_no_tema(a.linha, tm.t, v_regras) order by tm.q, (tm.t).prioridade limit 1) x on true
     order by x.q nulls last, a.tem_texto desc, a.prioridade nulls last, a.score_normalizado desc nulls last, a.data_evento desc nulls last, a.id
     limit greatest(1, least(p_limite, 200))
  )
  select jsonb_build_object(
    'totais', (select jsonb_build_object('no_acervo', (select count(*) from base), 'aptos', count(*), 'aguardam_revisao_do_texto', count(*) filter (where tem_texto),
                                         'sem_texto', count(*) filter (where not tem_texto)) from aptos),
    'itens', coalesce((select jsonb_agg(jsonb_build_object('event_id', id, 'id_evento', id_evento, 'titulo', titulo_fato, 'data_evento', data_evento, 'tema', tema,
                'eventos_do_tema', q, 'prioridade', prioridade, 'score', score_normalizado, 'acao', case when tem_texto then 'revisar_texto_pronto' else 'enviar_para_ia_assistida' end)
                order by q nulls last, tem_texto desc, prioridade nulls last, score_normalizado desc nulls last, data_evento desc nulls last, id) from ordenados), '[]'::jsonb),
    'nota', 'Lista para uma pessoa decidir. Nada foi coletado, enviado à IA nem alterado.') into v;
  return v;
end $f$;

do $$ declare f text; begin
  foreach f in array array['public.carteira_metas_salvar(uuid, jsonb)','public.carteira_indicadores(uuid, date)','public.carteira_reabastecimento(uuid, integer)'] loop
    execute 'revoke all on function ' || f || ' from public, anon';
    execute 'grant execute on function ' || f || ' to authenticated, service_role';
  end loop;
end $$;
revoke all on function app_private.exige_acesso_carteira(uuid), app_private.evento_no_tema(public.events, public.carteira_temas, jsonb), app_private.texto_simples(text) from public;

commit;
