-- PENDENTE: não aplicada. Exige 20270102_producao_automatica.sql. Desfaz com 20270103_indicadores_operacao_rollback.sql.
--
-- Acompanhar a operação sem IA (RAD-057, RAD-058) e dizer se uma carteira pode ser ligada (RAD-031).
--   operacao_indicadores         produção, aproveitamento, custo, especialistas, duplicatas evitadas, estoque e falhas, por carteira
--   operacao_incidentes          um problema aberto por assunto: a repetição soma, não vira outro aviso; fecha sozinho com a prova da volta
--   operacao_incidentes_conferir  a rotina confere e devolve só o que mudou
--   producao_prontidao           lista do que falta para simular ou para o piloto
-- Só mede e registra problema: não altera evento, nota, regra, tarefa ou execução.
begin;
create table if not exists public.operacao_incidentes (
  id uuid primary key default gen_random_uuid(),
  empresa_id uuid not null references public.empresas(id),
  carteira_id uuid references public.carteiras(id),
  tipo text not null check (tipo in ('coleta_com_falha','fonte_sem_leitura','orcamento_ia','producao_interrompida','estoque_baixo')),
  alvo text not null,
  gravidade text not null check (gravidade in ('aviso','alta')),
  resumo text not null,
  detalhe jsonb not null default '{}'::jsonb,
  ocorrencias int not null default 1,
  aberto_em timestamptz not null default now(),
  visto_em timestamptz not null default now(),
  encerrado_em timestamptz,
  prova_da_volta jsonb,
  check ((encerrado_em is null) = (prova_da_volta is null))
);
create unique index if not exists uq_operacao_incidente_aberto on public.operacao_incidentes (empresa_id, tipo, alvo) where encerrado_em is null;
alter table public.operacao_incidentes enable row level security;
revoke all on public.operacao_incidentes from public, anon, authenticated;
drop policy if exists leitura_da_empresa on public.operacao_incidentes;
create policy leitura_da_empresa on public.operacao_incidentes for select to authenticated using (app_private.usuario_tem_acesso_empresa(empresa_id) and (tipo <> 'orcamento_ia' or app_private.is_master()));
grant select on public.operacao_incidentes to authenticated, service_role;

-- O que está errado agora, com o que já está gravado
create or replace function app_private.operacao_sinais(p_empresa uuid, p_horas int) returns table (carteira_id uuid, tipo text, alvo text, gravidade text, resumo text, detalhe jsonb)
language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare c record; e jsonb; v_parada text; a public.carteira_autonomia;
begin
  -- última leitura de cada fonte em cada carteira: com erro, ou velha demais para uma fonte que vinha sendo lida
  return query
    with ult as (
      select distinct on (x.carteira_id, l.source_id) x.carteira_id, l.source_id, s.nome, x.inicio, x.status_final, x.id as execucao, coalesce(l.erros, 0) as erros
        from public.log_coleta l join public.execucoes x on x.id = l.execucao_id join public.sources s on s.id = l.source_id
       where x.empresa_id = p_empresa and x.inicio > now() - interval '10 days' order by x.carteira_id, l.source_id, x.inicio desc)
    select u.carteira_id, k.t, u.carteira_id || ':' || u.source_id, case when k.t = 'fonte_sem_leitura' or u.status_final not in ('concluída','parcial') then 'alta' else 'aviso' end,
           case k.t when 'coleta_com_falha' then format('%s: a última leitura terminou com falha', u.nome) else format('%s: sem leitura há %s horas', u.nome, round(extract(epoch from now() - u.inicio) / 3600)) end,
           jsonb_build_object('execucao_id', u.execucao, 'inicio', u.inicio, 'status', u.status_final, 'erros', u.erros)
      from ult u cross join lateral (values ('coleta_com_falha', u.erros > 0 or coalesce(u.status_final, 'em andamento') not in ('concluída','em andamento')), ('fonte_sem_leitura', u.inicio < now() - make_interval(hours => p_horas))) k(t, vale) where k.vale;
  for c in select k.id, k.nome from public.carteiras k where k.empresa_id = p_empresa and k.ativa and exists (select 1 from public.carteira_metas m where m.carteira_id = k.id and m.vigente) loop
    e := public.carteira_estoque_elegivel(c.id);
    if (e ->> 'faltam')::int > 0 then   -- a falta é registrada com a causa; ausência de fato relevante é aviso, não falha
      return query select c.id, 'estoque_baixo', c.id::text, case when e ->> 'situacao' = 'abaixo_com_falha_de_coleta' then 'alta' else 'aviso' end,
        format('%s: %s de %s matérias prontas que servem', c.nome, e ->> 'elegivel', e ->> 'estoque_minimo'), jsonb_build_object('situacao', e -> 'situacao', 'faltam', e -> 'faltam', 'falta_por_causa', e -> 'falta_por_causa');
    end if;
    select * into a from public.carteira_autonomia x where x.carteira_id = c.id and x.vigente and x.modo = 'piloto';
    if found then
      v_parada := app_private.producao_parada(a);
      if v_parada is not null then return query select c.id, 'producao_interrompida', c.id::text, 'alta', format('%s: a produção automática parou (%s)', c.nome, replace(v_parada, '_', ' ')), jsonb_build_object('motivo', v_parada); end if;
    end if;
  end loop;
  return query select o.carteira_id, 'orcamento_ia', o.alvo, case when u.pct >= 100 then 'alta' else 'aviso' end, format('Orçamento de IA (%s): %s%% usado', o.escopo, u.pct), jsonb_build_object('uso_pct', u.pct, 'escopo', o.escopo)
    from public.ia_orcamentos o cross join lateral app_private.ia_orcamento_consumo(o) z
    cross join lateral (select round(max(100.0 * uso / lim)) as pct from (values (z.dia_usd, o.limite_dia_usd), (z.mes_usd, o.limite_mes_usd), (z.dia_tokens::numeric, o.limite_dia_tokens::numeric), (z.mes_tokens::numeric, o.limite_mes_tokens::numeric),
                         (z.dia_chamadas::numeric, o.limite_dia_chamadas::numeric)) y(uso, lim) where lim > 0) u
   where o.vigente and o.empresa_id = p_empresa and u.pct >= o.alerta_pct;
end $f$;

create or replace function public.operacao_incidentes_conferir(p_empresa uuid, p_horas int default 30) returns jsonb language plpgsql security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_novos jsonb; v_fechados jsonb; v_agora timestamptz := clock_timestamp();
begin
  if coalesce(auth.role(), '') <> 'service_role' then raise exception 'só a rotina confere' using errcode = 'insufficient_privilege'; end if;
  perform pg_advisory_xact_lock(hashtextextended('incidentes|' || p_empresa, 0));
  create temp table if not exists _sinais (carteira_id uuid, tipo text, alvo text, gravidade text, resumo text, detalhe jsonb) on commit drop;
  truncate _sinais; insert into _sinais select * from app_private.operacao_sinais(p_empresa, p_horas);
  update public.operacao_incidentes i set ocorrencias = ocorrencias + 1, visto_em = v_agora, gravidade = s.gravidade, resumo = s.resumo, detalhe = s.detalhe
    from _sinais s where i.empresa_id = p_empresa and i.encerrado_em is null and i.tipo = s.tipo and i.alvo = s.alvo;
  with n as (insert into public.operacao_incidentes (empresa_id, carteira_id, tipo, alvo, gravidade, resumo, detalhe, aberto_em, visto_em)
    select p_empresa, s.carteira_id, s.tipo, s.alvo, s.gravidade, s.resumo, s.detalhe, v_agora, v_agora from _sinais s
     where not exists (select 1 from public.operacao_incidentes i where i.empresa_id = p_empresa and i.encerrado_em is null and i.tipo = s.tipo and i.alvo = s.alvo) returning tipo, gravidade, resumo)
  select coalesce(jsonb_agg(to_jsonb(n) order by gravidade, tipo, resumo), '[]'::jsonb) into v_novos from n;
  -- sumiu o sinal: fecha com a prova. Para fonte, a prova é a leitura boa que veio depois; sem ela o caso continua aberto
  with f as (
    update public.operacao_incidentes i set encerrado_em = v_agora, prova_da_volta = coalesce(p.prova, jsonb_build_object('conferido_em', v_agora, 'medida', 'o limite deixou de ser ultrapassado'))
      from public.operacao_incidentes o left join lateral (
        select jsonb_build_object('execucao_id', x.id, 'inicio', x.inicio, 'status', x.status_final) as prova from public.log_coleta l join public.execucoes x on x.id = l.execucao_id
         where o.tipo in ('coleta_com_falha','fonte_sem_leitura') and x.carteira_id = o.carteira_id and l.source_id::text = split_part(o.alvo, ':', 2) and x.inicio > (o.detalhe ->> 'inicio')::timestamptz
           and coalesce(l.erros, 0) = 0 and x.status_final = 'concluída' order by x.inicio desc limit 1) p on true
     where i.id = o.id and o.empresa_id = p_empresa and o.encerrado_em is null and not exists (select 1 from _sinais s where s.tipo = o.tipo and s.alvo = o.alvo)
       and (o.tipo not in ('coleta_com_falha','fonte_sem_leitura') or p.prova is not null)
    returning i.tipo, i.resumo, i.ocorrencias, i.aberto_em, i.prova_da_volta)
  select coalesce(jsonb_agg(to_jsonb(f) order by tipo, resumo), '[]'::jsonb) into v_fechados from f;
  return jsonb_build_object('novos', v_novos, 'encerrados', v_fechados, 'abertos', (select count(*) from public.operacao_incidentes where empresa_id = p_empresa and encerrado_em is null));
end $f$;

create or replace function public.operacao_indicadores(p_empresa uuid, p_dias int default 7) returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; v_custo boolean := app_private.is_master() or coalesce(auth.role(), '') = 'service_role'; v_de timestamptz := now() - make_interval(days => greatest(1, least(p_dias, 90)));
begin
  if not (coalesce(auth.role(), '') = 'service_role' or app_private.usuario_tem_acesso_empresa(p_empresa)) then raise exception 'empresa não encontrada ou sem acesso' using errcode = 'insufficient_privilege'; end if;
  select coalesce(jsonb_agg(x.j order by x.nome), '[]'::jsonb) into v from (
    select k.nome, jsonb_build_object('carteira_id', k.id, 'carteira', k.nome, 'modo', coalesce((select modo from public.carteira_autonomia z where z.carteira_id = k.id and z.vigente), 'desligado'),
      'fatos_novos', (select count(*) from public.events e where e.carteira_id = k.id and e.created_at >= v_de),
      'producao', jsonb_build_object('entregues_ao_editor', t.entregues, 'sem_ia', t.sem_ia, 'com_ia', t.com_ia, 'esperando_pessoa', t.pessoa, 'falharam', t.falhou, 'simuladas', t.simuladas),
      'aproveitamento', jsonb_build_object('aceitas', t.aceitas, 'descartadas', t.descartadas, 'sem_decisao', t.entregues - t.aceitas - t.descartadas, 'aceitacao_pct', round(100.0 * t.aceitas / nullif(t.aceitas + t.descartadas, 0))),
      'especialistas', jsonb_build_object('pedidos', t.espec, 'por_papel', t.papeis),
      'ia', jsonb_build_object('chamadas', i.chamadas, 'tokens', i.tokens, 'tokens_por_materia', round(i.tokens::numeric / nullif(i.materias, 0)), 'respostas_reaproveitadas', i.reuso, 'evitadas_antes_de_chamar', i.evitadas)
        || case when v_custo then jsonb_build_object('custo_usd', i.custo, 'custo_por_materia_usd', round(i.custo / nullif(i.materias, 0), 6), 'chamadas_sem_custo_final', i.sem_custo) else '{}'::jsonb end,
      'coleta', jsonb_build_object('leituras', c.leituras, 'com_falha', c.falhas, 'duplicatas_evitadas', c.dup, 'sem_mudanca', c.identicos),
      'estoque', (select jsonb_build_object('elegivel', s -> 'elegivel', 'minimo', s -> 'estoque_minimo', 'situacao', s -> 'situacao', 'temas_com_materia', s -> 'temas_com_materia_elegivel', 'temas_a_buscar', jsonb_array_length(s -> 'buscar_mais')) from (select public.carteira_estoque_elegivel(k.id) s) q)) as j
    from public.carteiras k
    cross join lateral (select count(*) filter (where z.situacao = 'aguardando_editor') entregues, count(*) filter (where z.situacao = 'aguardando_editor' and responsavel = 'texto_simples') sem_ia, count(*) filter (where z.situacao = 'aguardando_editor' and responsavel = 'ia') com_ia,
        count(*) filter (where responsavel = 'pessoa' and z.situacao = 'na_fila') pessoa, count(*) filter (where z.situacao = 'falhou') falhou, count(*) filter (where z.situacao = 'simulada') simuladas,
        count(*) filter (where z.situacao = 'aguardando_editor' and e.status_editorial::text in ('pronto_para_publicar','liberado_para_pre_release','publicado')) aceitas, count(*) filter (where z.situacao = 'aguardando_editor' and e.status_editorial::text in ('descartado','arquivado')) descartadas,
        count(*) filter (where responsavel = 'especialista' and z.modo = 'piloto') espec, (select coalesce(jsonb_object_agg(papel, n), '{}'::jsonb) from (select papel, count(*) n from public.producao_tarefas y where y.carteira_id = k.id and y.created_at >= v_de and papel is not null and y.modo = 'piloto' group by 1) q) papeis
      from public.producao_tarefas z join public.events e on e.id = z.event_id where z.carteira_id = k.id and z.created_at >= v_de) t
    cross join lateral (select count(*) filter (where status in ('pendente','sucesso','erro')) chamadas, coalesce(sum(total_tokens) filter (where status in ('sucesso','erro')), 0) tokens, coalesce(sum(custo_estimado_usd) filter (where status in ('sucesso','erro')), 0) custo,
        count(*) filter (where status in ('pendente','erro') and custo_estimado_usd is null) sem_custo, count(distinct event_id) filter (where status = 'sucesso') materias, count(*) filter (where status = 'reutilizado') reuso, count(*) filter (where status like 'bloqueado%') evitadas
      from public.api_execucoes a where a.carteira_id = k.id and a.created_at >= v_de) i
    cross join lateral (select count(*) leituras, count(*) filter (where coalesce(erros, 0) > 0) falhas, coalesce(sum(duplicatas_bloqueadas), 0) dup, coalesce(sum(identicos), 0) identicos from public.log_coleta l join public.execucoes x on x.id = l.execucao_id
      where x.carteira_id = k.id and x.inicio >= v_de) c
    where k.empresa_id = p_empresa and k.ativa) x;
  return jsonb_build_object('empresa_id', p_empresa, 'dias', greatest(1, least(p_dias, 90)), 'carteiras', v,
    'incidentes_abertos', (select coalesce(jsonb_agg(jsonb_build_object('tipo', tipo, 'gravidade', gravidade, 'resumo', resumo, 'desde', aberto_em, 'vezes', ocorrencias) order by gravidade, aberto_em), '[]'::jsonb) from public.operacao_incidentes where empresa_id = p_empresa and encerrado_em is null and (tipo <> 'orcamento_ia' or v_custo)),
    'nota', 'Contas feitas no banco, sem IA.');
end $f$;

create or replace function public.producao_prontidao(p_carteira uuid) returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v_emp uuid := app_private.exige_acesso_carteira(p_carteira); a public.carteira_autonomia; v jsonb; v_sim int; v_dias int; v_mods text[]; v_tetos int;
begin
  select * into a from public.carteira_autonomia where carteira_id = p_carteira and vigente;
  select count(*), count(distinct (created_at at time zone 'America/Sao_Paulo')::date) into v_sim, v_dias from public.producao_tarefas where carteira_id = p_carteira and modo = 'simulacao';
  select array_agg(distinct lower(split_part(modulo::text, '_', 1))) into v_mods from public.events where carteira_id = p_carteira and modulo is not null and created_at > now() - interval '30 days';
  select count(*) into v_tetos from public.ia_orcamentos where vigente and limite_dia_usd is not null and limite_mes_usd is not null and (escopo = 'global' or (escopo = 'empresa' and empresa_id = v_emp) or (escopo = 'carteira' and carteira_id = p_carteira));
  with itens(ordem, para, item, ok, detalhe) as (values
    (1, 'simulacao', 'carteira ativa', (select ativa from public.carteiras where id = p_carteira), null::text),
    (2, 'simulacao', 'metas e temas cadastrados', exists (select 1 from public.carteira_metas where carteira_id = p_carteira and vigente) and exists (select 1 from public.carteira_temas where carteira_id = p_carteira and situacao <> 'suspenso'), null),
    (3, 'simulacao', 'fonte lida nas últimas 30 horas', exists (select 1 from public.execucoes where carteira_id = p_carteira and inicio > now() - interval '30 hours' and status_final in ('concluída','parcial')), (select 'última: ' || to_char(max(inicio) at time zone 'America/Sao_Paulo', 'DD/MM HH24:MI') from public.execucoes where carteira_id = p_carteira)),
    (4, 'piloto', 'simulação em pelo menos 3 dias diferentes', v_dias >= 3, format('%s tarefas em %s dias', v_sim, v_dias)),
    (5, 'piloto', 'teto de IA global, da empresa e da carteira', coalesce(a.politica_ia, 'quando_necessario') = 'nunca' or v_tetos >= 3, format('%s de 3', v_tetos)),
    (6, 'piloto', 'texto de IA da carteira para os tipos de fato que chegam', coalesce(a.politica_ia, 'quando_necessario') = 'nunca' or not exists (select 1 from unnest(coalesce(v_mods, '{}')) m where m in ('m6','m8','m9a') and not exists (select 1 from public.carteira_ia i where i.carteira_id = p_carteira and i.modulo = m and i.vigente)), array_to_string(v_mods, ', ')),
    (7, 'piloto', 'nenhum problema grave aberto', not exists (select 1 from public.operacao_incidentes where carteira_id = p_carteira and encerrado_em is null and gravidade = 'alta'), null))
  select jsonb_build_object('carteira_id', p_carteira, 'modo_atual', coalesce(a.modo, 'desligado'), 'autonomia_versao', a.versao, 'pode_simular', bool_and(coalesce(ok, false)) filter (where para = 'simulacao'), 'pode_ir_ao_piloto', bool_and(coalesce(ok, false)),
    'itens', jsonb_agg(jsonb_build_object('para', para, 'item', item, 'ok', coalesce(ok, false), 'detalhe', detalhe) order by ordem),
    'parar', jsonb_build_object('falhas_seguidas', coalesce(a.max_falhas_seguidas, 3), 'rejeicao_pct', coalesce(a.max_rejeicao_pct, 50), 'com_pelo_menos', coalesce(a.min_avaliadas, 10)),
    'voltar', 'salvar a carteira com modo desligado: a fila esvazia e nada do que já existe muda', 'nota', 'A lista informa. Quem liga é o master.') into v from itens;
  return v;
end $f$;

revoke all on function public.operacao_incidentes_conferir(uuid, int) from public, anon, authenticated;
grant execute on function public.operacao_incidentes_conferir(uuid, int) to service_role;
revoke all on function public.operacao_indicadores(uuid, int), public.producao_prontidao(uuid) from public, anon;
grant execute on function public.operacao_indicadores(uuid, int), public.producao_prontidao(uuid) to authenticated, service_role;
revoke all on function app_private.operacao_sinais(uuid, int) from public;
commit;
