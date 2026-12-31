-- PENDENTE: não aplicada. Exige 20270124, 20270137 (PR 103) e 20270136 (PR 102), instaladas nessa ordem. Desfaz com 20270138_conferencia_e_urgencia_rollback.sql.
--
-- Prova do impacto (RAD-013): separa quatro perguntas que a tela respondia juntas, sem criar outra tabela nem outra régua.
--   Conferência   a pessoa abriu o documento? conferida, pendente ou fonte_inacessivel.
--   Nexo          qual evidência liga o fato ao empreendimento e por quê. Escolher um documento oficial não basta: quem confirma escreve o que no trecho
--                 identifica o responsável. Notícia oficial e estudo da empresa nem podem ser escolhidos.
--   Data          data da ocorrência, data de publicação, fato histórico e data desconhecida são respostas diferentes. A publicação nunca vale como ocorrência.
--                 Desdobramento em trecho sem data de ocorrência só vale se a pessoa informar a data e de onde ela vem.
--   Antecedente   quando a ocorrência mais recente do trecho passa de `antecedente_dias`, falta mostrar um desdobramento atual.
--                 Antiguidade não é irrelevância: só segura o ponto de impacto novo. O fato, os sinais de apuração e o prazo continuam aparecendo.
--   Consequência  se está comprovada. É informativa: não muda a nota.
--   Urgência      prazo da audiência publicado pela Semad (events.data_evento). Nunca é calculado como 45 dias e fica fora da nota.
-- Liga pela carteira, em regras_editoriais_carteira.config.prova_impacto = {"modo": "desligada" | "previa" | "ligada", "antecedente_dias": 365}.
--   Sem a chave, ou desligada: a tela e a conta são exatamente as de hoje. É assim que esta migração deixa tudo.
--   previa: a tela mostra o que seria retido, e a nota não muda.   ligada: a marcação retida deixa de pontuar.
--   Marcação feita antes de ligar, e ainda sem conferência, continua valendo como hoje: nenhuma nota existente muda.
-- Não reprocessa nada, não grava nota e não chama IA.
begin;
do $do$
begin
  if to_regprocedure('app_private.licenciamento_prioridade_apuracao(uuid)') is null then raise exception 'instale antes a 20270136_prioridade_de_apuracao.sql'; end if;
  if not md5((select prosrc from pg_proc where oid = 'app_private.licenciamento_calcular(uuid)'::regprocedure)) = any (array['6ae7641354e8b268678d6c250e57c7a3','0577dcb3a45b5b981b7633528d811060']) then raise exception 'a função licenciamento_calcular mudou: revise esta migração'; end if;
  if not md5((select prosrc from pg_proc where oid = 'public.licenciamento_prova_abrir(uuid)'::regprocedure)) = any (array['47af2011366d1395b051d308473fa9f9','ff5dcdee6fbceabf729923fce6854152']) then raise exception 'a função licenciamento_prova_abrir mudou: revise esta migração'; end if;
end $do$;

alter table public.licenciamento_marcacoes add column if not exists conferencia text constraint licenciamento_marcacoes_conferencia_check check (conferencia in ('conferida','pendente','fonte_inacessivel')),
  add column if not exists nexo_evidencia_id uuid constraint licenciamento_marcacoes_nexo_evidencia_id_fkey references public.evidencias(id),
  add column if not exists nexo_fundamento text,
  add column if not exists consequencia text constraint licenciamento_marcacoes_consequencia_check check (consequencia in ('comprovada','nao_comprovada')),
  add column if not exists desdobramento_evidencia_id uuid constraint licenciamento_marcacoes_desdobramento_evidencia_id_fkey references public.evidencias(id),
  add column if not exists desdobramento_data date,
  add column if not exists desdobramento_data_origem text;

create or replace function app_private.prova_impacto_confere_config() returns trigger language plpgsql set search_path = pg_catalog as $f$
declare a jsonb := new.config -> 'prova_impacto';
begin
  if a is null then return new; end if;
  if jsonb_typeof(a) <> 'object' or a - array['modo','antecedente_dias'] <> '{}'::jsonb then raise exception 'prova_impacto: chave desconhecida' using errcode = 'check_violation'; end if;
  if coalesce(a ->> 'modo', '') not in ('desligada','previa','ligada') then raise exception 'prova_impacto.modo deve ser desligada, previa ou ligada' using errcode = 'check_violation'; end if;
  if a ? 'antecedente_dias' and coalesce(a ->> 'antecedente_dias', '') !~ '^[1-9][0-9]{0,3}$' then raise exception 'prova_impacto.antecedente_dias deve ser um número inteiro de dias, de 1 a 9999' using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_prova_impacto_config on public.regras_editoriais_carteira;
create trigger trg_prova_impacto_config before insert or update of config on public.regras_editoriais_carteira for each row execute function app_private.prova_impacto_confere_config();

-- Nulo quando desligada. `desde`: quando a carteira ligou pela primeira vez.
create or replace function app_private.prova_impacto_config(p_event uuid) returns jsonb language sql stable security definer set search_path = pg_catalog, public as $f$
  select jsonb_build_object('modo', r.config #>> '{prova_impacto,modo}', 'antecedente_dias', coalesce((r.config #>> '{prova_impacto,antecedente_dias}')::int, 365),
           'desde', (select min(x.criada_em) from public.regras_editoriais_carteira x where x.carteira_id = r.carteira_id and x.empresa_id = r.empresa_id and x.config #>> '{prova_impacto,modo}' = 'ligada'))
    from app_private.editorial_regra(p_event) r where r.id is not null and r.modo <> 'desligada' and r.config #>> '{prova_impacto,modo}' in ('previa','ligada') $f$;

-- Maior data citada: dd/mm/aaaa ou o fim do ano citado ("entre 2012 e 2016"). Ano de norma, de número de processo ou de quantidade não conta, nem data depois de p_hoje.
create or replace function app_private.licenciamento_maior_data(p_texto text, p_hoje date) returns date language sql immutable set search_path = pg_catalog as $f$
  with n as (select regexp_replace(p_texto, '\m(?:lei|decreto|resolucao|deliberacao|dn|portaria|instrucao|conama|copam|nbr)\M[^;]{0,60}?(?:19|20)[0-9]{2}(?![0-9])', ' ', 'g') as t)
  select max(d) from (
    select make_date(m[3]::int, m[2]::int, least(m[1]::int, 28)) + greatest(m[1]::int - 28, 0) as d from n, regexp_matches(n.t, '(?<![0-9/])([0-9]{1,2})/([0-9]{1,2})/((?:19|20)[0-9]{2})(?![0-9])', 'g') m where m[1]::int between 1 and 31 and m[2]::int between 1 and 12
    union all
    select case when m[1]::int = extract(year from p_hoje) then p_hoje else make_date(m[1]::int, 12, 31) end from n, regexp_matches(n.t, '\m(?:em|de|entre|desde|ate|anos?|e|a) ((?:19|20)[0-9]{2})(?![0-9/]|[.,:][0-9]| ?%| ?(?:ha|m|m2|m3|t|km|hectares|metros|toneladas|pessoas|familias|moradores|arvores|individuos|mudas|casas|empregos|reais)\M)', 'g') m) z
   where d <= p_hoje $f$;

-- O que o trecho diz da data. `publicacao` e `validade` são lidas à parte e nunca viram ocorrência.
create or replace function app_private.licenciamento_datas_do_trecho(p_trecho text, p_hoje date) returns jsonb language sql immutable set search_path = pg_catalog as $f$
  with n as (select app_private.licenciamento_normalizar(p_trecho) as t),
    d as (select '(?:[0-9]{1,2}/[0-9]{1,2}/(?:19|20)[0-9]{2}|(?:[0-9]{1,2} de )?[a-z]+ de (?:19|20)[0-9]{2})(?![0-9])'::text as x),
    p as (select '\m(?:publica(?:do|da|dos|das|cao)|divulgad[oa]|assinad[oa]|emitid[oa]|expedid[oa])\M[^.;0-9]{0,40}?' || x as pub, '\m(?:validade|valid[oa]|vencimento|vence|vencera)\M[^.;0-9]{0,40}?' || x as val from d)
  select jsonb_build_object(
      'ocorrencia', app_private.licenciamento_maior_data(regexp_replace(regexp_replace(n.t, p.pub, ' ', 'g'), p.val, ' ', 'g'), p_hoje),
      'publicacao', (select app_private.licenciamento_maior_data(string_agg('em ' || m[1], ' ; '), p_hoje) from regexp_matches(n.t, '(' || p.pub || ')', 'g') m))
    from n, p $f$;

-- historico, atual, so_publicacao ou desconhecida
create or replace function app_private.licenciamento_situacao_da_data(p_trecho text, k jsonb) returns text language sql stable set search_path = pg_catalog as $f$
  select case when (x ->> 'ocorrencia')::date < h.d - (k ->> 'antecedente_dias')::int then 'historico' when x ->> 'ocorrencia' is not null then 'atual' when x ->> 'publicacao' is not null then 'so_publicacao' else 'desconhecida' end
    from (select (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date as d) h, lateral app_private.licenciamento_datas_do_trecho(p_trecho, h.d) x $f$;

-- Documento em que o vínculo pode ser procurado. O tipo só abre a porta; quem comprova é o trecho, com o fundamento escrito. Nem notícia, nem estudo da própria empresa.
create or replace function app_private.licenciamento_prova_nexo(p_tipo text, p_url text) returns boolean language sql immutable set search_path = pg_catalog as $f$
  select app_private.licenciamento_documento_serve(p_tipo, p_url) and p_tipo not in ('noticia_oficial','relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental') $f$;

create or replace function app_private.licenciamento_evidencias_do_caso(p_event uuid, k jsonb) returns jsonb language sql stable security definer set search_path = pg_catalog, public as $f$
  select coalesce(jsonb_agg(jsonb_build_object('id', v.id, 'documento_id', d.id, 'pagina', btrim(v.pagina_secao), 'trecho', app_private.licenciamento_trecho(v.trecho_literal), 'prova_nexo', app_private.licenciamento_prova_nexo(d.tipo, d.url),
           'data', app_private.licenciamento_datas_do_trecho(v.trecho_literal, (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date) || jsonb_build_object('situacao', app_private.licenciamento_situacao_da_data(v.trecho_literal, k), 'documento', d.data_documento)) order by d.created_at, d.id, v.created_at, v.id), '[]')
    from public.events e join public.evidencias v on v.event_id = e.id and v.empresa_id = e.empresa_id and not coalesce(v.superseded, false)
    join public.documentos d on d.id = v.documento_id and d.event_id = e.id and d.empresa_id = e.empresa_id and not coalesce(d.superseded, false)
   where e.id = p_event and app_private.licenciamento_documento_serve(d.tipo, d.url) and btrim(coalesce(v.pagina_secao, '')) <> '' and length(app_private.licenciamento_trecho(v.trecho_literal)) >= 20 $f$;

-- Por que a marcação não pontua. Vazio: nada a retém.
create or replace function app_private.licenciamento_retencao(p_marcacao uuid, k jsonb) returns text[] language sql stable security definer set search_path = pg_catalog, public as $f$
  select case when m.conferencia is null and m.marcada_em < (k ->> 'desde')::timestamptz then '{}'::text[] else array_remove(array[
      case coalesce(m.conferencia, 'pendente') when 'pendente' then 'conferencia_pendente' when 'fonte_inacessivel' then 'fonte_inacessivel' end,
      case when not exists (select 1 from public.evidencias x join public.documentos d on d.id = x.documento_id where x.id = m.nexo_evidencia_id and length(btrim(coalesce(m.nexo_fundamento, ''))) >= 20 and not coalesce(x.superseded, false) and not coalesce(d.superseded, false)) then 'sem_nexo' end,
      case when app_private.licenciamento_situacao_da_data(v.trecho_literal, k) = 'historico' and not exists (select 1 from public.evidencias x join public.documentos d on d.id = x.documento_id where x.id = m.desdobramento_evidencia_id and m.desdobramento_data is not null and not coalesce(x.superseded, false) and not coalesce(d.superseded, false)) then 'antecedente' end], null) end
    from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.id = p_marcacao $f$;

-- Prazo para pedir audiência, como a Semad publicou. Sem prazo guardado, nulo: não se calcula. Nos casos antigos a data do evento repete a da publicação, e isso não é prazo.
create or replace function app_private.licenciamento_urgencia(p_event uuid) returns jsonb language sql stable security definer set search_path = pg_catalog, public as $f$
  select jsonb_build_object('tipo', 'pedido_de_audiencia', 'data', e.data_evento, 'dias', e.data_evento - h.d, 'proximo', e.data_evento - h.d between 0 and coalesce((r.config #>> '{situacao,prazo_relevante_dias}')::int, 30))
    from public.events e, lateral (select (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date as d) h, app_private.editorial_regra(p_event) r
   where e.id = p_event and e.tipo_evento = 'audiencia_publica_licenciamento' and e.data_evento > e.data_publicacao $f$;

create or replace function app_private.licenciamento_calcular(p_event uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare e record; r record; b record; cfg jsonb; campos jsonb; v_gat jsonb; v_red jsonb; v_ajuste numeric; v_pontos numeric := 0; v_base numeric; v_prior text; v_provas jsonb; v_grau text; v_total int; k jsonb := app_private.prova_impacto_config(p_event); v_ret jsonb;
begin
  select id, empresa_id, carteira_id, classe, atividade, regra_evento_id, regra_evento_versao into e from public.events where id = p_event;
  select id, versao, config_json, status_homologacao into r from public.regras_evento where id = e.regra_evento_id and versao = e.regra_evento_versao and carteira_id = e.carteira_id;
  if not found or r.config_json #> '{pontuacao,impacto,graus}' is null then return jsonb_build_object('situacao', 'sem_regra', 'pontos', 0); end if;
  cfg := r.config_json -> 'pontuacao';
  if coalesce(jsonb_array_length(cfg -> 'tetos'), 0) + coalesce(jsonb_array_length(cfg -> 'pisos'), 0) > 0 then
    raise exception 'regra com teto ou piso ainda não é calculada no licenciamento' using errcode = 'feature_not_supported'; end if;
  select banda_a_min as a, banda_b_min as b, banda_c_min as c into b from public.carteiras where id = e.carteira_id and empresa_id = e.empresa_id;
  campos := jsonb_build_object('classe', e.classe, 'atividade', e.atividade);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_gat from jsonb_array_elements(coalesce(cfg -> 'gatilhos', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce(jsonb_object_agg(g ->> 'nome', (g ->> 'pontos')::numeric), '{}') into v_red from jsonb_array_elements(coalesce(cfg -> 'redutores', '[]')) g where app_private.licenciamento_condicao(g -> 'quando', campos);
  select coalesce((cfg ->> 'base')::numeric, 0) + coalesce(sum(value::numeric), 0) into v_ajuste from (select value from jsonb_each_text(v_gat) union all select value from jsonb_each_text(v_red)) z;
  v_ajuste := least((cfg #>> '{impacto,ajuste_maximo}')::numeric, v_ajuste);
  select count(*), coalesce(jsonb_agg(jsonb_build_object('marcacao', m.id, 'tipo', m.tipo, 'grau', m.grau, 'pagina', v.pagina_secao, 'trecho', left(v.trecho_literal, 300)) order by m.marcada_em, m.id), '[]'),
         max((cfg #>> array['impacto','graus',m.grau])::numeric), (array_agg(m.grau order by (cfg #>> array['impacto','graus',m.grau])::numeric desc, m.marcada_em))[1]
    into v_total, v_provas, v_base, v_grau
    from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id and not coalesce(v.superseded, false)
    join public.documentos d on d.id = m.documento_id and not coalesce(d.superseded, false)
   where m.event_id = e.id and m.retirada_em is null and m.ocorrencia = 'constatado' and m.do_empreendimento = 'sim' and m.novidade
     and (k ->> 'modo' is distinct from 'ligada' or app_private.licenciamento_retencao(m.id, k) = '{}');
  if k is not null then
    select coalesce(jsonb_agg(jsonb_build_object('marcacao', m.id, 'motivos', to_jsonb(x.mot)) order by m.marcada_em, m.id), '[]') into v_ret
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id and not coalesce(v.superseded, false) join public.documentos d on d.id = m.documento_id and not coalesce(d.superseded, false),
        lateral (select app_private.licenciamento_retencao(m.id, k) as mot) x
     where m.event_id = e.id and m.retirada_em is null and m.ocorrencia = 'constatado' and m.do_empreendimento = 'sim' and m.novidade and x.mot <> '{}';
  end if;
  if v_total > 0 then v_pontos := greatest(0, least(100, v_base + v_ajuste)); end if;
  v_prior := case when v_pontos >= b.a then 'A' when v_pontos >= b.b then 'B' when v_pontos >= b.c then 'C' else 'D' end;
  return jsonb_build_object('situacao', case when v_total > 0 then 'comprovado' else 'a_apurar' end, 'pontos', v_pontos, 'prioridade', v_prior, 'grau', v_grau, 'pontos_do_grau', coalesce(v_base, 0),
    'ajuste', case when v_total > 0 then v_ajuste else 0 end, 'gatilhos', v_gat, 'redutores', v_red, 'provas', v_provas, 'regra_homologada', r.status_homologacao = 'homologada',
    'regra_id', r.id, 'regra_versao', r.versao, 'versao_score', 'PROVA-' || (r.config_json ->> 'chave') || '-v' || r.versao,
    'na_fila', coalesce((r.config_json #> '{encaminhamento,prioridades_fila}') ? v_prior, false), 'ia', r.config_json #>> '{encaminhamento,ia}') || case when k is null then '{}'::jsonb else jsonb_build_object('conferencia', k ->> 'modo', 'retidas', v_ret) end;
end $f$;

create or replace function public.licenciamento_prova_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare k jsonb;
begin
  perform app_private.licenciamento_evento(p_event_id);
  k := app_private.prova_impacto_config(p_event_id);
  return jsonb_build_object(
    'documentos', (select coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'url', d.url, 'tipo', d.tipo, 'data_documento', d.data_documento) order by array_position(array['parecer_tecnico','relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'], d.tipo) nulls last, d.created_at, d.id), '[]')
      from public.documentos d join public.events e on e.id = d.event_id and e.empresa_id = d.empresa_id where d.event_id = p_event_id and not coalesce(d.superseded, false) and app_private.licenciamento_documento_serve(d.tipo, d.url)),
    'marcacoes', (select coalesce(jsonb_agg(jsonb_build_object('id', m.id, 'documento_id', m.documento_id, 'pagina', v.pagina_secao, 'trecho', v.trecho_literal, 'ocorrencia', m.ocorrencia, 'do_empreendimento', m.do_empreendimento,
        'novidade', m.novidade, 'tipo', m.tipo, 'grau', m.grau, 'marcada_em', m.marcada_em)
        || case when k is null then '{}'::jsonb else jsonb_build_object('conferencia', m.conferencia, 'nexo_evidencia_id', m.nexo_evidencia_id, 'nexo_fundamento', m.nexo_fundamento, 'consequencia', m.consequencia, 'desdobramento_evidencia_id', m.desdobramento_evidencia_id, 'desdobramento_data', m.desdobramento_data, 'desdobramento_data_origem', m.desdobramento_data_origem, 'evidencia_id', m.evidencia_id) end order by m.marcada_em, m.id), '[]')
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.event_id = p_event_id and m.retirada_em is null),
    'situacoes', '["constatado","risco","previsao","autorizado","alegacao"]'::jsonb,
    'sugestoes', app_private.licenciamento_sugestoes(p_event_id),
    'prioridade_apuracao', app_private.licenciamento_prioridade_apuracao(p_event_id),
    'nota', app_private.licenciamento_calcular(p_event_id))
    || case when k is null then '{}'::jsonb else jsonb_build_object('conferencia', k || jsonb_build_object('evidencias', app_private.licenciamento_evidencias_do_caso(p_event_id, k)), 'urgencia', app_private.licenciamento_urgencia(p_event_id)) end;
end $f$;

-- A conferência entra depois da marcação. O registro da marcação, que a página atual já usa, não muda.
create or replace function public.licenciamento_prova_conferir(p_marcacao_id uuid, p_conferencia text, p_nexo_evidencia_id uuid, p_nexo_fundamento text, p_consequencia text, p_desdobramento_evidencia_id uuid,
  p_desdobramento_data date, p_desdobramento_data_origem text) returns jsonb
language plpgsql security definer set search_path = pg_catalog, public as $f$
declare m record; k jsonb; x jsonb; v_st text; v_i jsonb; v_hoje date := (app_private.editorial_agora() at time zone 'America/Sao_Paulo')::date; v_fato date; v_data date; v_origem text; v_fund text := nullif(btrim(p_nexo_fundamento), '');
begin
  select * into m from public.licenciamento_marcacoes where id = p_marcacao_id and retirada_em is null;
  if app_private.is_master() and m.id is null then raise exception 'marcação não encontrada ou já retirada' using errcode = 'no_data_found'; end if;
  perform app_private.licenciamento_evento(m.event_id);
  select status_editorial::text into v_st from public.events where id = m.event_id for update;
  if v_st in ('publicado','pronto_para_publicar','arquivado','descartado') then raise exception 'este caso já tem decisão editorial (%)', v_st using errcode = 'check_violation'; end if;
  k := app_private.prova_impacto_config(m.event_id);
  if k is null then raise exception 'a conferência está desligada nesta carteira' using errcode = 'check_violation'; end if;
  if p_conferencia is null then raise exception 'diga se o documento foi conferido' using errcode = 'check_violation'; end if;
  x := app_private.licenciamento_evidencias_do_caso(m.event_id, k);
  if p_nexo_evidencia_id is not null and not exists (select 1 from jsonb_array_elements(x) i where i ->> 'id' = p_nexo_evidencia_id::text and (i ->> 'prova_nexo')::boolean) then
    raise exception 'o vínculo com o responsável precisa de um documento oficial deste caso: notícia e estudo da empresa não servem' using errcode = 'check_violation'; end if;
  if p_nexo_evidencia_id is not null and length(coalesce(v_fund, '')) < 20 then
    raise exception 'escreva o que neste trecho liga o fato ao empreendimento, em pelo menos 20 caracteres: o tipo do documento não comprova responsabilidade' using errcode = 'check_violation'; end if;
  if p_nexo_evidencia_id is null and v_fund is not null then raise exception 'escolha o trecho que comprova o vínculo' using errcode = 'check_violation'; end if;
  if p_desdobramento_evidencia_id is not null then
    select value into v_i from jsonb_array_elements(x) where value ->> 'id' = p_desdobramento_evidencia_id::text and p_desdobramento_evidencia_id <> m.evidencia_id;
    if v_i is null then raise exception 'o desdobramento precisa ser outro trecho deste caso' using errcode = 'check_violation'; end if;
    if v_i #>> '{data,situacao}' = 'historico' then raise exception 'este trecho fala de um fato histórico: não comprova desdobramento atual' using errcode = 'check_violation'; end if;
    if v_i #>> '{data,situacao}' = 'atual' then v_data := (v_i #>> '{data,ocorrencia}')::date;
    else
      v_data := p_desdobramento_data; v_origem := nullif(btrim(p_desdobramento_data_origem), '');
      if v_data is null or length(coalesce(v_origem, '')) < 10 then raise exception 'este trecho não traz a data em que o fato ocorreu: informe a data e de onde ela vem. A data de publicação não serve' using errcode = 'check_violation'; end if;
    end if;
    select (app_private.licenciamento_datas_do_trecho(v.trecho_literal, v_hoje) ->> 'ocorrencia')::date into v_fato from public.evidencias v where v.id = m.evidencia_id;
    if v_data > v_hoje or v_data < v_hoje - (k ->> 'antecedente_dias')::int or v_data <= v_fato then raise exception 'a data do desdobramento precisa ser atual e posterior ao fato marcado' using errcode = 'check_violation'; end if;
  end if;
  update public.licenciamento_marcacoes set conferencia = p_conferencia, nexo_evidencia_id = p_nexo_evidencia_id, nexo_fundamento = v_fund, consequencia = p_consequencia, desdobramento_evidencia_id = p_desdobramento_evidencia_id,
    desdobramento_data = v_data, desdobramento_data_origem = v_origem where id = m.id;
  insert into public.admin_auditoria (usuario_id, empresa_id, acao, entidade, entidade_id, valor_anterior, valor_novo)
  values (auth.uid(), m.empresa_id, 'licenciamento_prova_conferir', 'licenciamento_marcacoes', m.id::text,
    jsonb_build_object('conferencia', m.conferencia, 'nexo_evidencia_id', m.nexo_evidencia_id, 'nexo_fundamento', m.nexo_fundamento, 'consequencia', m.consequencia, 'desdobramento_evidencia_id', m.desdobramento_evidencia_id, 'desdobramento_data', m.desdobramento_data, 'desdobramento_data_origem', m.desdobramento_data_origem),
    jsonb_build_object('conferencia', p_conferencia, 'nexo_evidencia_id', p_nexo_evidencia_id, 'nexo_fundamento', v_fund, 'consequencia', p_consequencia, 'desdobramento_evidencia_id', p_desdobramento_evidencia_id, 'desdobramento_data', v_data, 'desdobramento_data_origem', v_origem));
  -- na prévia nada é gravado: só devolve a conta
  return jsonb_build_object('id', m.id, 'nota', case when k ->> 'modo' = 'ligada' then app_private.licenciamento_gravar_nota(m.event_id) else app_private.licenciamento_calcular(m.event_id) || '{"gravada": false, "motivo": "a conferência está em prévia"}' end);
end $f$;

revoke all on function app_private.prova_impacto_confere_config(), app_private.prova_impacto_config(uuid), app_private.licenciamento_maior_data(text, date), app_private.licenciamento_datas_do_trecho(text, date), app_private.licenciamento_situacao_da_data(text, jsonb), app_private.licenciamento_prova_nexo(text, text),
  app_private.licenciamento_evidencias_do_caso(uuid, jsonb), app_private.licenciamento_retencao(uuid, jsonb), app_private.licenciamento_urgencia(uuid) from public, anon, authenticated;
revoke all on function public.licenciamento_prova_conferir(uuid, text, uuid, text, text, uuid, date, text) from public, anon;
grant execute on function public.licenciamento_prova_conferir(uuid, text, uuid, text, text, uuid, date, text) to authenticated;
commit;
