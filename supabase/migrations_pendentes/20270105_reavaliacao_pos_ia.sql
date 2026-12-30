-- RAD: coerência editorial pós-IA. MIGRAÇÃO PENDENTE DE HOMOLOGAÇÃO.
-- Sem backfill, sem execução de IA, sem alterações em eventos/notas existentes.
-- A resposta da IA não é uma fonte de pontos. Ela abre uma avaliação rastreável.
begin;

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
    ('pendente','aguardando_evidencia','aguardando_regra','sem_alteracao','recalculado')),
  motivo text,
  evidencias_validadas uuid[],
  score_resultante_id uuid references public.event_scores(id),
  concluida_em timestamptz
);
alter table public.reavaliacoes_pos_ia enable row level security;
revoke all on public.reavaliacoes_pos_ia from public, anon, authenticated;
grant select on public.reavaliacoes_pos_ia to service_role;
create index if not exists idx_reavaliacoes_pos_ia_pendentes
  on public.reavaliacoes_pos_ia (empresa_id, carteira_id, criada_em)
  where situacao in ('pendente','aguardando_evidencia','aguardando_regra');

create or replace function app_private.enfileirar_reavaliacao_pos_ia()
returns trigger language plpgsql security definer
set search_path = pg_catalog, public as $$
declare e public.events%rowtype; s public.event_scores%rowtype;
begin
  if new.operacao <> 'analise_editorial' or new.status <> 'sucesso'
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
  select * into s from public.event_scores
    where event_id=e.id and vigente order by created_at desc,id desc limit 1;
  insert into public.reavaliacoes_pos_ia
    (api_execucao_id,event_id,empresa_id,carteira_id,regra_evento_id,regra_evento_versao,
     score_anterior_id,evidencias_na_analise,situacao,motivo)
  values (new.id,e.id,e.empresa_id,e.carteira_id,
    coalesce(s.regra_evento_id,e.regra_evento_id),coalesce(s.regra_evento_versao,e.regra_evento_versao),
    s.id,array(select v.id from public.evidencias v where v.event_id=e.id
       and v.empresa_id=e.empresa_id and not coalesce(v.superseded,false) order by v.id),
    'pendente','IA validada; relevância deve ser reavaliada pela régua e evidências, não pelo texto gerado')
  on conflict (api_execucao_id) do nothing;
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
revoke all on public.v_m9a_duplicidades_pos_ia from public, anon, authenticated;
grant select on public.v_m9a_duplicidades_pos_ia to service_role;

-- A conclusão é uma transação, não duas chamadas update/insert.
-- Somente o futuro executor determinístico autorizado chama esta função.
-- Nunca recebe texto da IA como score. Sem regra versionada, evidência validada
-- ou baseline inequívoca, retorna pendência e não grava nota.
create or replace function public.reavaliacao_pos_ia_concluir(
  p_execucao uuid, p_situacao text, p_motivo text,
  p_evidencias uuid[] default '{}', p_resultado jsonb default null
) returns uuid language plpgsql security definer set search_path=pg_catalog,public as $$
declare
  q public.reavaliacoes_pos_ia%rowtype;
  e public.events%rowtype;
  s public.event_scores%rowtype;
  r public.regras_evento%rowtype;
  v_id uuid; v_total int; v_val numeric; v_bruto numeric;
  v_estagio text; v_prioridade public.event_scores.prioridade%type;
begin
  if coalesce(p_situacao,'') not in ('aguardando_evidencia','aguardando_regra','sem_alteracao','recalculado')
     or nullif(btrim(p_motivo),'') is null then raise exception 'resultado ou justificativa inválidos'; end if;
  select * into q from public.reavaliacoes_pos_ia where api_execucao_id=p_execucao for update;
  if not found then raise exception 'reavaliação inexistente'; end if;
  if q.concluida_em is not null then return q.score_resultante_id; end if;
  select * into e from public.events where id=q.event_id and empresa_id=q.empresa_id for update;
  if not found or e.carteira_id is distinct from q.carteira_id then raise exception 'escopo mudou'; end if;
  if p_situacao <> 'recalculado' then
    if p_resultado is not null then raise exception 'resultado numérico não permitido'; end if;
    update public.reavaliacoes_pos_ia set situacao=p_situacao,motivo=p_motivo,
      concluida_em=case when p_situacao='sem_alteracao' then now() else null end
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
  if not found or e.regra_evento_id is distinct from r.id or e.regra_evento_versao is distinct from r.versao then
    raise exception 'regra histórica sem vínculo inequívoco ou alterada';
  end if;
  if p_resultado is null or jsonb_typeof(p_resultado)<>'object'
     or p_resultado->>'regra_evento_id' is distinct from r.id::text
     or p_resultado->>'regra_evento_versao' is distinct from r.versao::text
     or nullif(p_resultado->>'versao_score','') is null
     or jsonb_typeof(p_resultado->'componentes') is distinct from 'object'
     or cardinality(coalesce(p_evidencias,'{}'))=0 then raise exception 'prova e cálculo versionado obrigatórios'; end if;
  -- Não aceita identificadores de evidência de outra empresa/evento, texto da IA
  -- sem documento, documento substituído, evidência substituída ou repetida.
  select count(distinct v.id) into v_total from public.evidencias v join public.documentos d
    on d.id=v.documento_id and d.event_id=v.event_id and d.empresa_id=v.empresa_id
    where v.id=any(p_evidencias) and v.event_id=e.id and v.empresa_id=e.empresa_id
      and not coalesce(v.superseded,false) and not coalesce(d.superseded,false)
      and nullif(btrim(v.trecho_literal),'') is not null
      and nullif(btrim(d.url),'') is not null;
  if v_total<>cardinality(p_evidencias) then raise exception 'evidência documental inválida'; end if;
  -- O executor deve comprovar materialidade e procedência oficial antes de invocar;
  -- a existência de um documento por si só NÃO prova impacto.
  if p_resultado #>> '{componentes,evidencia_suficiente}' is distinct from 'true'
     or p_resultado #>> '{componentes,provisoria}' is distinct from 'false' then
    raise exception 'avaliação não consolidada';
  end if;
  select count(*) into v_total from public.event_scores where event_id=e.id and vigente;
  if v_total>1 then raise exception 'múltiplas notas vigentes: revisar baseline'; end if;
  select * into s from public.event_scores where event_id=e.id and vigente for update;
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
     and s.componentes=p_resultado->'componentes'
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
    evidencias_validadas=p_evidencias,score_resultante_id=v_id,concluida_em=now() where api_execucao_id=q.api_execucao_id;
  return v_id;
end $$;
revoke all on function public.reavaliacao_pos_ia_concluir(uuid,text,text,uuid[],jsonb) from public, anon, authenticated;
grant execute on function public.reavaliacao_pos_ia_concluir(uuid,text,text,uuid[],jsonb) to service_role;
commit;
