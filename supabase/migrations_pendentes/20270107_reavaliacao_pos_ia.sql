-- RAD: coerência editorial pós-IA. MIGRAÇÃO PENDENTE DE HOMOLOGAÇÃO.
-- Sem backfill, sem execução de IA, sem alterações em eventos/notas existentes.
-- A resposta da IA não é uma fonte de pontos. Ela abre uma avaliação rastreável.
-- Desfaz com 20270107_reavaliacao_pos_ia_rollback.sql. (Número 20270105 já era de outra migração.)
begin;

-- Um evento do M8 e do M9A tem duas notas vigentes, uma por família: a de sinais do módulo (SCORE-*) e a da régua da
-- carteira (CRIT-*). Ordem única para escolher a que vale: decisão de uma pessoa, régua da carteira, demais.
create or replace function app_private.ordem_da_nota(p_relevancia numeric, p_versao text) returns int
language sql immutable parallel safe set search_path = pg_catalog as $$
  select case when p_relevancia is not null then 0 when p_versao like 'CRIT-%' then 1 else 2 end $$;

-- A nota de partida da reavaliação. Duas vigentes na mesma posição são ambíguas: devolve total > 1 e ninguém escolhe.
create or replace function app_private.nota_base_pos_ia(p_event uuid, out id uuid, out total int)
language sql stable security definer set search_path = pg_catalog, public as $$
  select (array_agg(x.id order by x.created_at desc, x.id desc))[1], count(*)::int from (
    select s.id, s.created_at, rank() over (order by app_private.ordem_da_nota(s.score_relevancia, s.versao_score)) as r
      from public.event_scores s where s.event_id = p_event and s.vigente) x where x.r = 1 $$;
revoke all on function app_private.nota_base_pos_ia(uuid) from public, anon, authenticated;
revoke all on function app_private.ordem_da_nota(numeric, text) from public;
grant execute on function app_private.ordem_da_nota(numeric, text) to authenticated, service_role;

create table if not exists public.reavaliacoes_pos_ia (
  api_execucao_id uuid primary key references public.api_execucoes(id),
  event_id uuid not null references public.events(id),
  empresa_id uuid not null,
  carteira_id uuid,
  regra_evento_id uuid,
  regra_evento_versao integer,
  score_anterior_id uuid references public.event_scores(id),
  evidencias_na_analise uuid[] not null default '{}',
  criada_em timestamptz not null default now(),
  situacao text not null default 'pendente' check (situacao in
    ('pendente','aguardando_evidencia','aguardando_regra','sem_alteracao','recalculado','falha_tecnica')),
  motivo text,
  evidencias_validadas uuid[],
  score_resultante_id uuid references public.event_scores(id),
  concluida_em timestamptz,
  reserva uuid,
  reservada_ate timestamptz,
  tentativas integer not null default 0,
  revisao_evidencias timestamptz,
  configuracao_regra jsonb,
  bandas jsonb
);
alter table public.reavaliacoes_pos_ia enable row level security;
revoke all on public.reavaliacoes_pos_ia from public, anon, authenticated, service_role;
grant select on public.reavaliacoes_pos_ia to service_role;
-- A tela só lê estado, não documentos, score interno, notas nem IDs das provas.
grant select (event_id,empresa_id,carteira_id,situacao,criada_em,concluida_em) on public.reavaliacoes_pos_ia to authenticated;
drop policy if exists leitura_evento_pos_ia on public.reavaliacoes_pos_ia;
create policy leitura_evento_pos_ia on public.reavaliacoes_pos_ia for select to authenticated
using (exists (select 1 from public.events e where e.id=reavaliacoes_pos_ia.event_id
 and e.empresa_id=reavaliacoes_pos_ia.empresa_id and e.carteira_id is not distinct from reavaliacoes_pos_ia.carteira_id));

create index if not exists idx_reavaliacoes_pos_ia_pendentes
  on public.reavaliacoes_pos_ia (empresa_id, carteira_id, criada_em)
  where situacao='pendente';

create or replace function app_private.enfileirar_reavaliacao_pos_ia()
returns trigger language plpgsql security definer
set search_path = pg_catalog, public as $$
declare e public.events%rowtype; s public.event_scores%rowtype;
begin
  if new.operacao is distinct from 'analise_editorial' or new.status is distinct from 'sucesso'
     or new.event_id is null or new.empresa_id is null
     or new.metadata #>> '{validacao,ok}' is distinct from 'true' then
    return new;
  end if;
  if tg_op = 'UPDATE' then
    if old.status = 'sucesso' and old.metadata #>> '{validacao,ok}' = 'true' then return new; end if;
  end if;
  select * into e from public.events where id=new.event_id and empresa_id=new.empresa_id;
  if not found or (new.carteira_id is not null and new.carteira_id is distinct from e.carteira_id) then
    return new;
  end if;
  select x.* into s from public.event_scores x where x.id=(select b.id from app_private.nota_base_pos_ia(e.id) b);
  insert into public.reavaliacoes_pos_ia
    (api_execucao_id,event_id,empresa_id,carteira_id,regra_evento_id,regra_evento_versao,
     score_anterior_id,evidencias_na_analise,situacao,motivo,configuracao_regra,bandas)
  values (new.id,e.id,e.empresa_id,e.carteira_id,
    coalesce(s.regra_evento_id,e.regra_evento_id),coalesce(s.regra_evento_versao,e.regra_evento_versao),
    s.id,array(select v.id from public.evidencias v where v.event_id=e.id
       and v.empresa_id=e.empresa_id and not coalesce(v.superseded,false) order by v.id),
    'pendente','IA validada; relevância deve ser reavaliada pela régua e evidências, não pelo texto gerado',
    (select r.config_json from public.regras_evento r where r.id=coalesce(s.regra_evento_id,e.regra_evento_id)
       and r.versao=coalesce(s.regra_evento_versao,e.regra_evento_versao) and r.carteira_id=e.carteira_id),
    (select jsonb_build_object('A',c.banda_a_min,'B',c.banda_b_min,'C',c.banda_c_min)
       from public.carteiras c where c.id=e.carteira_id and c.empresa_id=e.empresa_id))
  on conflict (api_execucao_id) do nothing;
  return new;
exception when others then
  -- Nunca derruba a gravação da análise, que já foi paga. A falha fica visível na fila.
  begin
    insert into public.reavaliacoes_pos_ia (api_execucao_id,event_id,empresa_id,carteira_id,situacao,motivo)
      values (new.id,new.event_id,new.empresa_id,new.carteira_id,'falha_tecnica','tarefa não montada: '||left(sqlerrm,300))
      on conflict (api_execucao_id) do nothing;
  exception when others then raise warning 'reavaliação pós-IA não registrada: %', sqlstate; end;
  return new;
end $$;
revoke all on function app_private.enfileirar_reavaliacao_pos_ia() from public, anon, authenticated;
drop trigger if exists trg_reavaliacao_pos_ia on public.api_execucoes;
create trigger trg_reavaliacao_pos_ia after insert or update of status,metadata on public.api_execucoes
for each row execute function app_private.enfileirar_reavaliacao_pos_ia();

-- Inventário conservador (somente leitura). Mesmo processo NÃO basta para juntar.
-- Datas/atos/fonte/carteira iguais são candidatos, nunca fusão automática.
create or replace view public.v_m9a_duplicidades_pos_ia with (security_invoker=true) as
with base as (
  select e.id,e.empresa_id,e.carteira_id,e.fonte_id,e.data_evento,
    regexp_replace(e.processo,'[^0-9]','','g') as processo,
    upper(btrim(e.titulo_fato)) as ato
  from public.events e
  where e.modulo::text='M9A_anm_movimentacoes' and e.empresa_id is not null
    and e.carteira_id is not null and e.fonte_id is not null and e.data_evento is not null
    and nullif(regexp_replace(e.processo,'[^0-9]','','g'),'') is not null
    and nullif(btrim(e.titulo_fato),'') is not null
), grupos as (
  select empresa_id,carteira_id,fonte_id,data_evento,processo,ato,
    array_agg(id order by id) ids, count(*) total
  from base group by 1,2,3,4,5,6 having count(*)>1
)
select g.*, array(select distinct btrim(v.trecho_literal) from public.evidencias v
  where v.event_id=any(g.ids) and v.empresa_id=g.empresa_id
    and v.campo_sustentado='substancia' and not coalesce(v.superseded,false)
    and nullif(btrim(v.trecho_literal),'') is not null order by 1) as substancias_registradas
from grupos g;
revoke all on public.v_m9a_duplicidades_pos_ia from public, anon, authenticated, service_role;
grant select on public.v_m9a_duplicidades_pos_ia to service_role;

-- Reserva exclusiva por empresa e execução; pendências não são repetidas sem prova nova.
create or replace function public.reavaliacao_pos_ia_reservar(p_empresa uuid)
returns jsonb language plpgsql security definer set search_path=pg_catalog,public as $$
declare q public.reavaliacoes_pos_ia%rowtype; a public.event_scores%rowtype; v_base uuid;
begin
  update public.reavaliacoes_pos_ia set situacao='falha_tecnica',motivo='limite de tentativas sem conclusão',reserva=null,reservada_ate=null
    where empresa_id=p_empresa and situacao='pendente' and tentativas>=3 and reservada_ate<now();
  select * into q from public.reavaliacoes_pos_ia where empresa_id=p_empresa
    and situacao='pendente' and tentativas<3 and (reservada_ate is null or reservada_ate<now())
    order by criada_em,api_execucao_id limit 1 for update skip locked;
  if not found then return null; end if;
  update public.reavaliacoes_pos_ia set reserva=gen_random_uuid(),reservada_ate=now()+interval '10 minutes',
    tentativas=tentativas+1 where api_execucao_id=q.api_execucao_id returning * into q;
  -- A nota de partida pode ter sido refeita pela mesma régua (coleta seguinte ou outra reavaliação deste evento): segue da
  -- atual. Troca de régua, de versão ou nota de uma pessoa não entra aqui e é barrada na conclusão.
  select b.id into v_base from app_private.nota_base_pos_ia(q.event_id) b where b.total=1;
  if v_base is distinct from q.score_anterior_id and v_base is not null then
    select * into a from public.event_scores where id=v_base;
    if a.score_relevancia is null and a.regra_evento_id=q.regra_evento_id and a.regra_evento_versao=q.regra_evento_versao
       and (q.score_anterior_id is null or a.versao_score=(select z.versao_score from public.event_scores z where z.id=q.score_anterior_id)) then
      update public.reavaliacoes_pos_ia set score_anterior_id=v_base where api_execucao_id=q.api_execucao_id returning * into q;
    end if;
  end if;
  return to_jsonb(q);
end $$;
revoke all on function public.reavaliacao_pos_ia_reservar(uuid) from public,anon,authenticated;
grant execute on function public.reavaliacao_pos_ia_reservar(uuid) to service_role;

create or replace function app_private.reabrir_reavaliacao_pos_ia()
returns trigger language plpgsql security definer set search_path=pg_catalog,public as $$
begin
  if (new.documento_id is not null or new.metodo_extracao='planilha_scm') and not coalesce(new.superseded,false)
     and nullif(btrim(new.trecho_literal),'') is not null then
    update public.reavaliacoes_pos_ia
      set situacao='pendente',tentativas=0,reserva=null,reservada_ate=null,
          motivo='nova evidência documental recebida após a análise'
      where event_id=new.event_id and empresa_id=new.empresa_id
        and situacao in ('aguardando_evidencia','falha_tecnica') and concluida_em is null;
  end if;
  return new;
end $$;
revoke all on function app_private.reabrir_reavaliacao_pos_ia() from public,anon,authenticated;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia on public.evidencias;
create trigger trg_reabrir_reavaliacao_pos_ia after insert on public.evidencias
  for each row execute function app_private.reabrir_reavaliacao_pos_ia();

create or replace function app_private.reabrir_reavaliacao_pos_ia_m8()
returns trigger language plpgsql security definer set search_path=pg_catalog,public as $$
begin
  if new.decisao='confirmado' and nullif(btrim(new.justificativa),'') is not null then
    update public.reavaliacoes_pos_ia set situacao='pendente',tentativas=0,reserva=null,reservada_ate=null,
        motivo='revisão humana estruturada registrada após análise'
      where event_id=new.event_id and empresa_id=new.empresa_id and situacao='aguardando_evidencia' and concluida_em is null;
  end if;
  return new;
end $$;
revoke all on function app_private.reabrir_reavaliacao_pos_ia_m8() from public,anon,authenticated;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia_m8 on public.revisoes_humanas_criticidade;
create trigger trg_reabrir_reavaliacao_pos_ia_m8 after insert on public.revisoes_humanas_criticidade
  for each row execute function app_private.reabrir_reavaliacao_pos_ia_m8();

-- Regra homologada e ligada depois da análise: retoma só as tarefas que já apontavam para esta versão, com a mesma
-- configuração. Não atribui regra a evento sem vínculo e não paga outra análise de IA.
create or replace function app_private.reabrir_reavaliacao_pos_ia_regra()
returns trigger language plpgsql security definer set search_path=pg_catalog,public as $$
begin
  if new.ativo and new.status_homologacao='homologada' and (not coalesce(old.ativo,false) or old.status_homologacao is distinct from 'homologada') then
    update public.reavaliacoes_pos_ia set situacao='pendente',tentativas=0,reserva=null,reservada_ate=null,
        motivo='regra vinculada foi homologada e ligada'
      where regra_evento_id=new.id and regra_evento_versao=new.versao and configuracao_regra=new.config_json
        and situacao='aguardando_regra' and concluida_em is null;
  end if;
  return new;
end $$;
revoke all on function app_private.reabrir_reavaliacao_pos_ia_regra() from public,anon,authenticated;
drop trigger if exists trg_reabrir_reavaliacao_pos_ia_regra on public.regras_evento;
create trigger trg_reabrir_reavaliacao_pos_ia_regra after update of ativo,status_homologacao on public.regras_evento
  for each row execute function app_private.reabrir_reavaliacao_pos_ia_regra();

-- A conclusão é uma transação, não duas chamadas update/insert.
-- Somente o futuro executor determinístico autorizado chama esta função.
-- Nunca recebe texto da IA como score. Sem regra versionada, evidência validada
-- ou baseline inequívoca, retorna pendência e não grava nota.
create or replace function public.reavaliacao_pos_ia_concluir(
  p_execucao uuid, p_reserva uuid, p_situacao text, p_motivo text,
  p_evidencias uuid[] default '{}', p_resultado jsonb default null, p_snapshot uuid[] default null
) returns uuid language plpgsql security definer set search_path=pg_catalog,public as $$
declare
  q public.reavaliacoes_pos_ia%rowtype;
  e public.events%rowtype;
  s public.event_scores%rowtype;
  r public.regras_evento%rowtype;
  v_id uuid; v_total int; v_val numeric; v_bruto numeric;
  v_snapshot uuid[]; v_bandas jsonb;
  v_estagio text; v_prioridade public.event_scores.prioridade%type;
begin
  if coalesce(p_situacao,'') not in ('aguardando_evidencia','aguardando_regra','sem_alteracao','recalculado')
     or nullif(btrim(p_motivo),'') is null then raise exception 'resultado ou justificativa inválidos'; end if;
  select * into q from public.reavaliacoes_pos_ia where api_execucao_id=p_execucao for update;
  if not found then raise exception 'reavaliação inexistente'; end if;
  if q.concluida_em is not null then return q.score_resultante_id; end if;
  if q.reserva is null or q.reserva is distinct from p_reserva or q.reservada_ate<now() then raise exception 'reserva inválida'; end if;
  select * into e from public.events where id=q.event_id and empresa_id=q.empresa_id for update;
  if not found or e.carteira_id is distinct from q.carteira_id then raise exception 'escopo mudou'; end if;
  select array(select v.id from public.evidencias v where v.event_id=e.id and v.empresa_id=e.empresa_id
      and not coalesce(v.superseded,false) order by v.id) into v_snapshot;
  if p_snapshot is null or v_snapshot is distinct from array(select x from unnest(p_snapshot) x order by x)
      then raise exception 'evidências mudaram após avaliação'; end if;
  if p_situacao <> 'recalculado' then
    if p_resultado is not null then raise exception 'resultado numérico não permitido'; end if;
    update public.reavaliacoes_pos_ia set situacao=p_situacao,motivo=p_motivo,
      concluida_em=case when p_situacao='sem_alteracao' then now() else null end,
      reserva=null,reservada_ate=null,revisao_evidencias=now()
      where api_execucao_id=q.api_execucao_id;
    return null;
  end if;
  if e.status_editorial::text in ('publicado','pronto_para_publicar','arquivado','descartado') then
    raise exception 'decisão editorial preservada';
  end if;
  if q.regra_evento_id is null or q.regra_evento_versao is null or q.carteira_id is null then
    raise exception 'sem versão de regra vinculada';
  end if;
  select * into r from public.regras_evento where id=q.regra_evento_id and
    versao=q.regra_evento_versao and carteira_id=q.carteira_id;
  if not found or r.status_homologacao is distinct from 'homologada' or r.ativo is distinct from true
     or r.fonte_id is distinct from e.fonte_id or r.config_json is distinct from q.configuracao_regra
     or e.regra_evento_id is distinct from r.id or e.regra_evento_versao is distinct from r.versao then
    raise exception 'regra histórica sem vínculo inequívoco ou alterada';
  end if;
  select jsonb_build_object('A',c.banda_a_min,'B',c.banda_b_min,'C',c.banda_c_min) into v_bandas
    from public.carteiras c where c.id=q.carteira_id and c.empresa_id=q.empresa_id and c.ativa;
  if v_bandas is null or v_bandas is distinct from q.bandas then raise exception 'bandas alteradas ou carteira inativa'; end if;
  if p_resultado is null or jsonb_typeof(p_resultado)<>'object'
     or p_resultado->>'regra_evento_id' is distinct from r.id::text
     or p_resultado->>'regra_evento_versao' is distinct from r.versao::text
     or nullif(p_resultado->>'versao_score','') is null
     or jsonb_typeof(p_resultado->'componentes') is distinct from 'object'
     or coalesce(p_resultado->>'calculador','') not in ('motor_regras','criticidade')
     or cardinality(coalesce(p_evidencias,'{}'))=0 then raise exception 'prova e cálculo versionado obrigatórios'; end if;
  -- Não aceita identificadores de evidência de outra empresa/evento, texto da IA
  -- sem documento, documento substituído, evidência substituída ou repetida.
  -- Exceção única: a planilha oficial da ANM, lida pelo M9A, não tem documento por evento; a própria fonte é a prova.
  select count(distinct v.id) into v_total from public.evidencias v left join public.documentos d
    on d.id=v.documento_id and d.empresa_id=v.empresa_id
    where v.id=any(p_evidencias) and v.event_id=e.id and v.empresa_id=e.empresa_id
      and not coalesce(v.superseded,false) and nullif(btrim(v.trecho_literal),'') is not null
      and ((d.id is not null and not coalesce(d.superseded,false)
            and nullif(btrim(d.url),'') is not null and nullif(btrim(d.hash_documento),'') is not null)
        or (v.documento_id is null and v.metodo_extracao='planilha_scm' and v.tipo_afirmacao::text='fato'
            and e.modulo::text='M9A_anm_movimentacoes' and exists (select 1 from public.sources f
              where f.id=e.fonte_id and f.empresa_id=e.empresa_id and f.ativa and f.pode_comprovar)));
  if v_total<>cardinality(p_evidencias) then raise exception 'evidência documental inválida'; end if;
  select array(select v.id from public.evidencias v where v.event_id=e.id and v.empresa_id=e.empresa_id
      and not coalesce(v.superseded,false) order by v.id) into v_snapshot;
  if jsonb_typeof(p_resultado->'evidencias_snapshot') is distinct from 'array'
     or v_snapshot is distinct from array(select x::uuid from jsonb_array_elements_text(p_resultado->'evidencias_snapshot') x order by x::uuid)
     then raise exception 'evidências mudaram após avaliação'; end if;
  if e.modulo::text='M8_acidentes_ambientais' and p_resultado->>'calculador'='criticidade' then
    if jsonb_typeof(p_resultado#>'{componentes,revisoes_m8}') is distinct from 'array'
      or not exists (select 1 from public.revisoes_humanas_criticidade z
          where z.event_id=e.id and z.empresa_id=e.empresa_id and z.decisao='confirmado'
            and nullif(btrim(z.justificativa),'') is not null and z.id::text in
              (select jsonb_array_elements_text(p_resultado#>'{componentes,revisoes_m8}')))
      or array(select z.id from (select distinct on (campo) id,campo from public.revisoes_humanas_criticidade
           where event_id=e.id and empresa_id=e.empresa_id and campo in ('vitimas','risco_estrutura','risco_abastecimento','atingiu_curso_agua','saiu_limite_operacao')
           order by campo,created_at desc,id desc) z order by z.id)
         is distinct from array(select x::uuid from jsonb_array_elements_text(p_resultado#>'{componentes,revisoes_m8}') x order by x::uuid)
      then raise exception 'revisão humana M8 mudou ou não foi comprovada'; end if;
  end if;
  -- O executor deve comprovar materialidade e procedência oficial antes de invocar;
  -- a existência de um documento por si só NÃO prova impacto.
  if p_resultado #>> '{componentes,evidencia_suficiente}' is distinct from 'true'
     or p_resultado #>> '{componentes,provisoria}' is distinct from 'false' then
    raise exception 'avaliação não consolidada';
  end if;
  perform 1 from public.event_scores where event_id=e.id and vigente for update;
  select b.id,b.total into v_id,v_total from app_private.nota_base_pos_ia(e.id) b;
  if v_total>1 then raise exception 'múltiplas notas vigentes da mesma família: revisar baseline'; end if;
  select * into s from public.event_scores where id=v_id;
  if s.id is distinct from q.score_anterior_id then raise exception 'nota mudou após a IA: reavaliar baseline'; end if;
  if s.score_relevancia is not null then raise exception 'nota editorial manual preservada'; end if;
  if s.id is not null and (s.regra_evento_id is distinct from r.id or s.regra_evento_versao is distinct from r.versao
     or s.versao_score is distinct from p_resultado->>'versao_score') then raise exception 'não trocar a régua de origem'; end if;
  v_estagio:=p_resultado->>'estagio';
  if v_estagio is distinct from 'final' then raise exception 'resultado não homologável'; end if;
  v_val:=(p_resultado->>'score_normalizado')::numeric;
  v_bruto:=(p_resultado->>'score_bruto')::numeric;
  if v_val is null or v_bruto is null or v_val not between 0 and 100 or v_bruto::text in ('NaN','Infinity','-Infinity') then raise exception 'nota inválida'; end if;
  v_prioridade:=p_resultado->>'prioridade';
  if v_prioridade is null then raise exception 'prioridade ausente'; end if;
  -- Reutiliza a mesma nota, sem inflar o histórico.
  if s.id is not null and s.score_normalizado=v_val and s.score_bruto=v_bruto
     and s.prioridade=v_prioridade and s.estagio=v_estagio
     and s.componentes->'impacto' is not distinct from p_resultado->'componentes'->'impacto'
     and s.componentes->'contexto' is not distinct from p_resultado->'componentes'->'contexto'
     and s.componentes->'criticidade' is not distinct from p_resultado->'componentes'->'criticidade'
     and s.componentes->'evidencia_suficiente' is not distinct from p_resultado->'componentes'->'evidencia_suficiente'
     and s.gatilhos_aplicados is not distinct from p_resultado->'gatilhos_aplicados'
     and s.redutores_aplicados is not distinct from p_resultado->'redutores_aplicados'
     and s.piso_aplicado is not distinct from (p_resultado->>'piso_aplicado')::numeric
     and s.teto_aplicado is not distinct from (p_resultado->>'teto_aplicado')::numeric then
    v_id:=s.id;
    p_situacao:='sem_alteracao';
  else
    if s.id is not null then update public.event_scores set vigente=false where id=s.id; end if;
    insert into public.event_scores(event_id,empresa_id,score_bruto,score_normalizado,versao_score,
      prioridade,componentes,justificativa_score,vigente,regra_evento_id,regra_evento_versao,estagio,
      gatilhos_aplicados,redutores_aplicados,piso_aplicado,teto_aplicado)
    values(e.id,e.empresa_id,v_bruto,v_val,p_resultado->>'versao_score',v_prioridade,
      p_resultado->'componentes',p_motivo,true,r.id,r.versao,v_estagio,
      p_resultado->'gatilhos_aplicados',p_resultado->'redutores_aplicados',
      (p_resultado->>'piso_aplicado')::numeric,(p_resultado->>'teto_aplicado')::numeric) returning id into v_id;
  end if;
  update public.reavaliacoes_pos_ia set situacao=p_situacao,motivo=p_motivo,
    evidencias_validadas=p_evidencias,score_resultante_id=v_id,concluida_em=now(),reserva=null,reservada_ate=null,revisao_evidencias=now() where api_execucao_id=q.api_execucao_id;
  return v_id;
end $$;
revoke all on function public.reavaliacao_pos_ia_concluir(uuid,uuid,text,text,uuid[],jsonb,uuid[]) from public, anon, authenticated;
grant execute on function public.reavaliacao_pos_ia_concluir(uuid,uuid,text,text,uuid[],jsonb,uuid[]) to service_role;
commit;
