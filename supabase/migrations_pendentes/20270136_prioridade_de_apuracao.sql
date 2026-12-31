-- PENDENTE: não aplicada. Exige 20270124_regras_editoriais.sql, 20270134_cinco_situacoes_do_impacto.sql e 20270137_autuacao_sem_dano.sql (PR 103), nessa ordem. Desfaz com 20270136_prioridade_de_apuracao_rollback.sql.
--
-- Prioridade de apuração na prova do impacto (RAD-013): alta, media ou baixa, com o motivo e o trecho que o sustenta.
--   Só para risco fundamentado, previsão e autorização formal. Impacto ocorrido segue na nota; alegação só fica registrada.
--   É outra decisão: não lê nem grava nota, prioridade A a D, status ou fila, e só aparece dentro da tela da prova.
--   Sem trecho classificado a resposta é evidência insuficiente, nunca prioridade baixa: a regra não força classificação.
--   Sinais: falha de procedimento, divergência técnica e porte com exposição pedem apuração mesmo sem situação definida, e não viram dano nem risco.
--     Sobreposição com área protegida só pede monitoramento: aparece à parte, não muda o nível e não inscreve o processo. A lista e os termos são da carteira.
--     Rotina e gravidade são sinais diferentes: divergência ou lacuna citada pede apuração média; só vira alta quando documento oficial mostra que ela
--     invalida o estudo ou impede a decisão. O sinal grave substitui o de rotina no mesmo trecho.
--   Supressão não tem área mínima: seis fatores, e hectares ou percentual só contam se a carteira informar uma referência.
-- Tudo vem de regras_editoriais_carteira.config.prioridade_apuracao (versionada). Nasce DESLIGADA e só na carteira de licenciamento;
-- ligar é outra decisão, por regras_editoriais_salvar (`previa` mostra com aviso, `ligada` mostra sem aviso). Não reprocessa nada e não chama IA.
begin;
do $do$
begin
  if md5((select prosrc from pg_proc where oid = 'app_private.licenciamento_ler_trecho(text, text)'::regprocedure)) <> '4fc181b1c8f8d721bf41a7b7b7bfc492' then raise exception 'instale antes a 20270137_autuacao_sem_dano.sql'; end if;
  if not md5((select prosrc from pg_proc where oid = 'public.licenciamento_prova_abrir(uuid)'::regprocedure)) = any (array['3b4d568f58bbae924a7ed7b29e8000ea','47af2011366d1395b051d308473fa9f9']) then raise exception 'a função licenciamento_prova_abrir mudou: revise esta migração'; end if;
end $do$;

create or replace function app_private.prioridade_apuracao_config_erro(a jsonb) returns text language plpgsql immutable set search_path = pg_catalog as $f$
declare s jsonb; x text; m jsonb; g jsonb; v_listas jsonb := '[]';
begin
  if a is null then return null; end if;
  if jsonb_typeof(a) <> 'object' or a - array['modo','tipos','supressao','sinais'] <> '{}'::jsonb then return 'prioridade_apuracao: chave desconhecida'; end if;
  if coalesce(a ->> 'modo', '') not in ('desligada','previa','ligada') then return 'prioridade_apuracao.modo deve ser desligada, previa ou ligada'; end if;
  if jsonb_typeof(a -> 'tipos') is distinct from 'object' or (a -> 'tipos') - array['risco','previsao','autorizado'] <> '{}'::jsonb then
    return 'prioridade_apuracao.tipos aceita só risco, previsao e autorizado: impacto ocorrido já está na nota e alegação só fica registrada'; end if;
  for x, s in select key, value from jsonb_each(a -> 'tipos') loop
    if jsonb_typeof(s) <> 'array' then return 'prioridade_apuracao.tipos.' || x || ' deve ser uma lista de motivos'; end if;
    for m in select value from jsonb_array_elements(s) loop
      if coalesce(btrim(m ->> 'nome'), '') = '' or coalesce(btrim(m ->> 'rotulo'), '') = '' then return 'prioridade_apuracao.tipos.' || x || ': motivo sem nome ou rótulo'; end if;
      if coalesce(m ->> 'nivel', '') not in ('alta','media','baixa') then return 'prioridade_apuracao: use alta, media ou baixa; a prioridade editorial (A a D) vem da nota e não serve aqui'; end if;
      v_listas := v_listas || jsonb_build_array(m -> 'termos');
    end loop;
  end loop;
  if a -> 'sinais' is not null then
    if jsonb_typeof(a -> 'sinais') <> 'array' then return 'prioridade_apuracao.sinais deve ser uma lista'; end if;
    for m in select value from jsonb_array_elements(a -> 'sinais') loop
      if jsonb_typeof(m) <> 'object' or m - array['nome','rotulo','nivel','efeito','escopo','grupos','minimo','so_documento_oficial','substitui'] <> '{}'::jsonb then return 'prioridade_apuracao.sinais: chave desconhecida'; end if;
      if coalesce(btrim(m ->> 'nome'), '') = '' or coalesce(btrim(m ->> 'rotulo'), '') = '' then return 'prioridade_apuracao.sinais: sinal sem nome ou rótulo'; end if;
      if coalesce(m ->> 'nivel', '') not in ('alta','media','baixa') then return 'prioridade_apuracao.sinais: use alta, media ou baixa'; end if;
      if coalesce(m ->> 'efeito', '') not in ('apuracao','monitoramento') then return 'prioridade_apuracao.sinais.efeito deve ser apuracao ou monitoramento: sinal não dá ponto'; end if;
      if coalesce(m ->> 'escopo', '') not in ('trecho','caso') then return 'prioridade_apuracao.sinais.escopo deve ser trecho ou caso'; end if;
      if m ? 'so_documento_oficial' and jsonb_typeof(m -> 'so_documento_oficial') <> 'boolean' then return 'prioridade_apuracao.sinais.so_documento_oficial deve ser verdadeiro ou falso'; end if;
      if m ? 'substitui' and not exists (select 1 from jsonb_array_elements(a -> 'sinais') o where o ->> 'nome' = m ->> 'substitui' and o ->> 'nome' <> m ->> 'nome' and o ->> 'escopo' = 'trecho' and m ->> 'escopo' = 'trecho') then
        return 'prioridade_apuracao.sinais.substitui deve apontar outro sinal de trecho'; end if;
      if jsonb_typeof(m -> 'grupos') is distinct from 'array' or jsonb_array_length(m -> 'grupos') = 0 then return 'prioridade_apuracao.sinais.grupos precisa de ao menos uma lista de termos'; end if;
      if coalesce(m ->> 'minimo', '') !~ '^[1-9]$' or (m ->> 'minimo')::int > jsonb_array_length(m -> 'grupos') then return 'prioridade_apuracao.sinais.minimo deve ir de 1 ao número de grupos'; end if;
      for g in select value from jsonb_array_elements(m -> 'grupos') loop v_listas := v_listas || jsonb_build_array(g); end loop;
    end loop;
  end if;
  s := a -> 'supressao';
  if s is not null then
    if jsonb_typeof(s) <> 'object' or s - array['termos','nivel','fatores_para_sinalizar','referencia_ha','referencia_percentual','sensibilidade','social','acumulado','contexto'] <> '{}'::jsonb then return 'prioridade_apuracao.supressao: chave desconhecida'; end if;
    if coalesce(s ->> 'nivel', '') not in ('alta','media','baixa') then return 'prioridade_apuracao.supressao.nivel deve ser alta, media ou baixa'; end if;
    if coalesce(s ->> 'fatores_para_sinalizar', '') !~ '^[1-6]$' then return 'prioridade_apuracao.supressao.fatores_para_sinalizar deve ir de 1 a 6'; end if;
    foreach x in array array['referencia_ha','referencia_percentual'] loop
      if s ->> x is not null and (jsonb_typeof(s -> x) <> 'number' or (s ->> x)::numeric <= 0) then return 'prioridade_apuracao.supressao.' || x || ' deve ser um número maior que zero, ou vazio'; end if;
    end loop;
    foreach x in array array['termos','sensibilidade','social','acumulado','contexto'] loop v_listas := v_listas || jsonb_build_array(s -> x); end loop;
  end if;
  for s in select value from jsonb_array_elements(v_listas) loop
    if jsonb_typeof(s) is distinct from 'array' or jsonb_array_length(s) = 0 or exists (select 1 from jsonb_array_elements(s) t where jsonb_typeof(t) <> 'string' or length(btrim(t #>> '{}')) < 3) then
      return 'prioridade_apuracao: cada lista de termos precisa de ao menos um termo com 3 letras ou mais'; end if;
  end loop;
  return null;
end $f$;
create or replace function app_private.prioridade_apuracao_confere_config() returns trigger language plpgsql set search_path = pg_catalog as $f$
declare v text := app_private.prioridade_apuracao_config_erro(new.config -> 'prioridade_apuracao');
begin
  if v is not null then raise exception '%', v using errcode = 'check_violation'; end if;
  return new;
end $f$;
drop trigger if exists trg_prioridade_apuracao_config on public.regras_editoriais_carteira;
create trigger trg_prioridade_apuracao_config before insert or update of config on public.regras_editoriais_carteira for each row execute function app_private.prioridade_apuracao_confere_config();

-- Termos que o trecho afirma. Termo negado logo antes ("não há nascente", "sem risco à comunidade") não conta.
create or replace function app_private.licenciamento_termos_afirmados(p_trecho text, p_termos jsonb) returns text[] language sql immutable set search_path = pg_catalog as $f$
  select coalesce(array_agg(s order by s), '{}') from jsonb_array_elements_text(p_termos) s,
    lateral (select app_private.licenciamento_normalizar(p_trecho) as t, regexp_replace(app_private.licenciamento_normalizar(s), '([.*+?^${}()|\[\]\\])', '\\\1', 'g') as x) n
   where (select count(*) from regexp_matches(n.t, '\m' || n.x, 'g'))
       > (select count(*) from regexp_matches(n.t, '\m(?:nao|sem|nem|nenhum|nenhuma|inexiste|inexistencia|inexistem|ausencia)\M(?:[^a-z0-9.,;:]+[a-z0-9-]+){0,3}[^a-z0-9.,;:]+' || n.x, 'g')) $f$;

-- Maior número antes da unidade, no formato brasileiro: 1.234,5 e 0,9901.
create or replace function app_private.licenciamento_maior_medida(p_trecho text, p_unidade text) returns numeric language sql immutable set search_path = pg_catalog as $f$
  select max(case when m[1] like '%,%' or m[1] ~ '^[0-9]{1,3}(\.[0-9]{3})+$' then replace(replace(m[1], '.', ''), ',', '.') else m[1] end::numeric)
    from regexp_matches(p_trecho, '(?<![0-9.,])([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?) ?(?:' || p_unidade || ')', 'gi') m $f$;

create or replace function app_private.licenciamento_supressao(p_trecho text, s jsonb) returns jsonb language plpgsql immutable set search_path = pg_catalog as $f$
declare v_ha numeric; v_pct numeric; f jsonb; n int := 0; x text;
begin
  if s is null or cardinality(app_private.licenciamento_termos_afirmados(p_trecho, s -> 'termos')) = 0 then return null; end if;
  v_ha := app_private.licenciamento_maior_medida(p_trecho, 'hectares?\M|ha\M'); v_pct := app_private.licenciamento_maior_medida(p_trecho, '%');
  f := jsonb_build_object('hectares', v_ha, 'percentual', v_pct);
  if v_ha >= (s ->> 'referencia_ha')::numeric then n := n + 1; end if;
  if v_pct >= (s ->> 'referencia_percentual')::numeric then n := n + 1; end if;
  foreach x in array array['sensibilidade','social','acumulado','contexto'] loop
    f := f || jsonb_build_object(x, to_jsonb(app_private.licenciamento_termos_afirmados(p_trecho, s -> x)));
    if jsonb_array_length(f -> x) > 0 then n := n + 1; end if;
  end loop;
  return f || jsonb_build_object('contam', n, 'sinaliza', n >= (s ->> 'fatores_para_sinalizar')::int);
end $f$;

-- Sinal: conta em quantos grupos há termo afirmado e dispara a partir do mínimo. Vários trechos (escopo caso) somam grupos, e a resposta diz quais trechos contaram.
create or replace function app_private.licenciamento_sinal(p_trechos jsonb, s jsonb) returns jsonb language sql immutable set search_path = pg_catalog as $f$
  with a as (select t.n, g.n as grupo, t.j, app_private.licenciamento_termos_afirmados(t.j ->> 'trecho', g.j) as termos
               from jsonb_array_elements(p_trechos) with ordinality t(j, n), jsonb_array_elements(s -> 'grupos') with ordinality g(j, n)),
    f as (select * from a where cardinality(termos) > 0)
  select case when (select count(distinct grupo) from f) >= (s ->> 'minimo')::int then
    jsonb_build_object('nome', s ->> 'nome', 'rotulo', s ->> 'rotulo', 'nivel', s ->> 'nivel',
      'termos', (select to_jsonb(array_agg(distinct x order by x)) from f, unnest(termos) x),
      'trechos', (select jsonb_agg(j order by n) from (select distinct n, j from f) z)) end $f$;

-- Só leitura. Vale o que a pessoa marcou; o trecho ainda sem resposta entra como sugestão a confirmar. O que ela marcou como de outro empreendimento, sem novidade ou já retirou não entra.
create or replace function app_private.licenciamento_prioridade_apuracao(p_event uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
declare r public.regras_editoriais_carteira := app_private.editorial_regra(p_event); c jsonb := r.config -> 'prioridade_apuracao'; i record; mt jsonb; sp jsonb; v_itens jsonb := '[]'; n_class int := 0; n_sem int := 0; v_ordem int := 0; v_nivel text; v_conf boolean := false; o int; v_tr jsonb; v_todos jsonb := '[]'; v_mon jsonb := '[]'; v_caso jsonb := '[]'; g jsonb; v jsonb;
begin
  if r.id is null or r.modo = 'desligada' or coalesce(c ->> 'modo', 'desligada') = 'desligada' then return null; end if;
  for i in
    select 1 as g, m.marcada_em as em, 'marcado' as origem, m.ocorrencia as tipo, m.documento_id::text as doc, d.tipo as tipo_doc, v.pagina_secao as pagina, v.trecho_literal as trecho, m.do_empreendimento = 'nao_sei' as a_confirmar
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id and not coalesce(v.superseded, false) join public.documentos d on d.id = m.documento_id and not coalesce(d.superseded, false)
     where m.event_id = p_event and m.retirada_em is null and m.do_empreendimento <> 'nao' and m.novidade
    union all
    select 2, null, 'sugerido', s #>> '{leitura,ocorrencia}', s ->> 'documento_id', (select d.tipo from public.documentos d where d.id = (s ->> 'documento_id')::uuid), s ->> 'pagina', s ->> 'trecho', true
      from jsonb_array_elements(app_private.licenciamento_sugestoes(p_event)) s where not (s ->> 'retirada_antes')::boolean
    order by 1, 2, 5, 7, 8 loop
    v_tr := jsonb_build_object('tipo', i.tipo, 'origem', i.origem, 'documento_id', i.doc, 'pagina', i.pagina, 'trecho', i.trecho, 'a_confirmar', i.a_confirmar); v_todos := v_todos || jsonb_build_array(v_tr);
    mt := '[]'; sp := null;
    if i.tipo is null then n_sem := n_sem + 1;
    elsif (c -> 'tipos') ? i.tipo then n_class := n_class + 1;
    select coalesce(jsonb_agg(jsonb_build_object('nome', x ->> 'nome', 'rotulo', x ->> 'rotulo', 'nivel', x ->> 'nivel', 'termos', to_jsonb(t.t))), '[]') into mt
      from jsonb_array_elements(c -> 'tipos' -> i.tipo) x, lateral (select app_private.licenciamento_termos_afirmados(i.trecho, x -> 'termos') as t) t where cardinality(t.t) > 0;
    sp := app_private.licenciamento_supressao(i.trecho, c -> 'supressao');
    if (sp ->> 'sinaliza')::boolean then mt := mt || jsonb_build_array(jsonb_build_object('nome', 'supressao', 'rotulo', 'supressão relevante por ' || (sp ->> 'contam') || ' fatores', 'nivel', c #>> '{supressao,nivel}', 'termos', '[]'::jsonb)); end if;
    end if;
    -- sinais do trecho: valem em qualquer situação, até sem nenhuma, e não mudam a situação dele
    -- o grave vem depois do que ele substitui, qualquer que seja a ordem na configuração. Estudo da empresa e notícia não comprovam gravidade
    for g in select value from jsonb_array_elements(coalesce(c -> 'sinais', '[]')) where value ->> 'escopo' = 'trecho'
        and not (coalesce((value ->> 'so_documento_oficial')::boolean, false) and i.tipo_doc in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental','noticia_oficial')) order by value ? 'substitui' loop
      v := app_private.licenciamento_sinal(jsonb_build_array(v_tr), g); continue when v is null;
      if g ->> 'efeito' = 'monitoramento' then v_mon := v_mon || jsonb_build_array(v); else
        if g ? 'substitui' then select coalesce(jsonb_agg(x), '[]') into mt from jsonb_array_elements(mt) x where x ->> 'nome' <> g ->> 'substitui'; end if;
        mt := mt || jsonb_build_array(v - 'trechos'); end if;
    end loop;
    if mt = '[]'::jsonb and sp is null then continue; end if;
    select coalesce(max(case x ->> 'nivel' when 'alta' then 3 when 'media' then 2 else 1 end), 0) into o from jsonb_array_elements(mt) x;
    if o > v_ordem then v_ordem := o; v_conf := false; end if;
    if o > 0 and o = v_ordem and i.origem = 'marcado' then v_conf := true; end if;
    v_itens := v_itens || jsonb_build_array(v_tr || jsonb_build_object('motivos', mt, 'supressao', sp));
  end loop;
  -- sinais do caso: porte, construção e exposição só valem juntos, ainda que em trechos diferentes
  for g in select value from jsonb_array_elements(coalesce(c -> 'sinais', '[]')) where value ->> 'escopo' = 'caso' loop
    v := app_private.licenciamento_sinal(v_todos, g); continue when v is null;
    if g ->> 'efeito' = 'monitoramento' then v_mon := v_mon || jsonb_build_array(v); continue; end if;
    v_caso := v_caso || jsonb_build_array(v); o := case v ->> 'nivel' when 'alta' then 3 when 'media' then 2 else 1 end;
    if o > v_ordem then v_ordem := o; v_conf := not exists (select 1 from jsonb_array_elements(v -> 'trechos') x where x ->> 'origem' <> 'marcado'); end if;
  end loop;
  v_nivel := case v_ordem when 3 then 'alta' when 2 then 'media' when 1 then 'baixa' end;
  return jsonb_build_object('modo', c ->> 'modo', 'versao', r.versao, 'nivel', v_nivel, 'confirmada', v_conf,
    'situacao', case when v_nivel is not null then 'sinalizada' when n_class > 0 then 'sem_motivo' else 'evidencia_insuficiente' end,
    'itens', v_itens, 'sinais_do_caso', v_caso, 'monitoramento', v_mon, 'classificados', n_class, 'sem_classificacao', n_sem);
end $f$;

create or replace function public.licenciamento_prova_abrir(p_event_id uuid) returns jsonb
language plpgsql stable security definer set search_path = pg_catalog, public as $f$
begin
  perform app_private.licenciamento_evento(p_event_id);
  return jsonb_build_object(
    'documentos', (select coalesce(jsonb_agg(jsonb_build_object('id', d.id, 'url', d.url, 'tipo', d.tipo, 'data_documento', d.data_documento) order by array_position(array['parecer_tecnico','relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'], d.tipo) nulls last, d.created_at, d.id), '[]')
      from public.documentos d join public.events e on e.id = d.event_id and e.empresa_id = d.empresa_id where d.event_id = p_event_id and not coalesce(d.superseded, false) and app_private.licenciamento_documento_serve(d.tipo, d.url)),
    'marcacoes', (select coalesce(jsonb_agg(jsonb_build_object('id', m.id, 'documento_id', m.documento_id, 'pagina', v.pagina_secao, 'trecho', v.trecho_literal, 'ocorrencia', m.ocorrencia, 'do_empreendimento', m.do_empreendimento,
        'novidade', m.novidade, 'tipo', m.tipo, 'grau', m.grau, 'marcada_em', m.marcada_em) order by m.marcada_em, m.id), '[]')
      from public.licenciamento_marcacoes m join public.evidencias v on v.id = m.evidencia_id where m.event_id = p_event_id and m.retirada_em is null),
    'situacoes', '["constatado","risco","previsao","autorizado","alegacao"]'::jsonb,
    'sugestoes', app_private.licenciamento_sugestoes(p_event_id),
    'prioridade_apuracao', app_private.licenciamento_prioridade_apuracao(p_event_id),
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;

revoke all on function app_private.prioridade_apuracao_config_erro(jsonb), app_private.prioridade_apuracao_confere_config(), app_private.licenciamento_termos_afirmados(text, jsonb), app_private.licenciamento_maior_medida(text, text),
  app_private.licenciamento_supressao(text, jsonb), app_private.licenciamento_sinal(jsonb, jsonb), app_private.licenciamento_prioridade_apuracao(uuid) from public, anon, authenticated;

-- Uma versão nova, desligada, só na carteira 4 · Licenciamento e água. O resto da configuração e o modo da carteira não mudam.
do $do$
declare a public.regras_editoriais_carteira;
begin
  if exists (select 1 from public.regras_editoriais_carteira where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and config ? 'prioridade_apuracao') then raise notice 'já configurada; nada a fazer'; return; end if;
  select * into a from public.regras_editoriais_carteira where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa' and vigente for update;
  if not found then raise exception 'carteira de licenciamento sem regra editorial: nada foi mudado'; end if;
  update public.regras_editoriais_carteira set vigente = false where id = a.id;
  insert into public.regras_editoriais_carteira (empresa_id, carteira_id, versao, modo, config, observacao)
  values (a.empresa_id, a.carteira_id, a.versao + 1, a.modo, a.config || jsonb_build_object('prioridade_apuracao', $cfg${
  "modo": "desligada",
  "tipos": {
    "risco": [
      {"nome": "pessoas_expostas", "rotulo": "pessoas na área exposta", "nivel": "alta", "termos": ["comunidade", "morador", "famílias", "população", "residência", "quilombol", "indígena"]},
      {"nome": "agua", "rotulo": "água ou captação na área exposta", "nivel": "alta", "termos": ["captação", "abastecimento", "manancial", "nascente", "lençol freático", "água subterrânea"]},
      {"nome": "barragem_ou_pilha", "rotulo": "barragem, rejeito ou pilha", "nivel": "alta", "termos": ["barragem", "barragens", "rejeito", "pilha de estéril", "pilhas de estéril"]},
      {"nome": "correcao_pendente", "rotulo": "correção vencida ou descumprida", "nivel": "media", "termos": ["prazo vencido", "descumpri", "não atendid", "não foi atendid", "não cumpri"]},
      {"nome": "risco_aumentou", "rotulo": "o risco aumentou", "nivel": "alta", "termos": ["agravamento", "aumento do risco", "nível de emergência"]}
    ],
    "previsao": [
      {"nome": "remocao", "rotulo": "remoção de famílias", "nivel": "alta", "termos": ["reassentamento", "remoção de famílias", "remoção da comunidade", "desapropria"]},
      {"nome": "perda_de_agua", "rotulo": "perda de água", "nivel": "media", "termos": ["rebaixamento do lençol", "rebaixamento do nível", "redução da vazão", "nascente", "captação"]},
      {"nome": "area_ou_comunidade", "rotulo": "área protegida ou comunidade tradicional", "nivel": "media", "termos": ["unidade de conservação", "preservação permanente", "quilombol", "indígena", "comunidade tradicional", "comunidades tradicionais"]}
    ],
    "autorizado": [
      {"nome": "contraria_parecer", "rotulo": "contraria parecer ou decisão anterior", "nivel": "alta", "termos": ["parecer contrário", "parecer desfavorável", "apesar do parecer", "contrariando o parecer"]},
      {"nome": "dispensa", "rotulo": "dispensa de estudo ou consulta", "nivel": "media", "termos": ["dispensa de estudo", "dispensa do estudo", "dispensada a apresentação", "dispensado o estudo", "dispensa de consulta", "sem consulta prévia"]},
      {"nome": "condicao_descumprida", "rotulo": "condição descumprida", "nivel": "media", "termos": ["descumpri", "não cumpri", "condicionante não atendida"]}
    ]
  },
  "sinais": [
    {"nome": "falha_de_procedimento", "rotulo": "falha ou lacuna no procedimento", "nivel": "media", "efeito": "apuracao", "escopo": "trecho", "minimo": 1, "grupos": [["insuficiência de elementos", "insuficiência de informações", "insuficiência técnica", "impede a conclusão", "de fora da decisão", "sem consulta prévia", "não foram consultad", "não foram ouvid"]]},
    {"nome": "divergencia_tecnica", "rotulo": "divergência entre o estudo e o órgão", "nivel": "media", "efeito": "apuracao", "escopo": "trecho", "minimo": 1, "grupos": [["em desacordo com os resultados", "invalida o estudo", "invalidam o estudo", "divergência entre", "diverge do estudo", "divergem do estudo"]]},
    {"nome": "lacuna_grave", "rotulo": "lacuna técnica grave: impede concluir a análise", "nivel": "alta", "efeito": "apuracao", "escopo": "trecho", "minimo": 2, "so_documento_oficial": true, "substitui": "falha_de_procedimento", "grupos": [
      ["insuficiência de elementos", "insuficiência de informações", "insuficiência técnica", "ausência de estudo", "ausência de estudos", "não foram apresentad", "não foi apresentad"],
      ["impede a conclusão", "impedem a conclusão", "impossibilita a conclusão", "impossibilita a análise", "impossibilitam a análise", "inviabiliza a análise", "inviabilizam a análise"]]},
    {"nome": "inconsistencia_grave", "rotulo": "inconsistência grave comprovada: a verificação do órgão invalida o estudo", "nivel": "alta", "efeito": "apuracao", "escopo": "trecho", "minimo": 2, "so_documento_oficial": true, "substitui": "divergencia_tecnica", "grupos": [
      ["invalida o estudo", "invalidam o estudo", "invalidou o estudo", "invalidando o estudo", "invalida os estudos", "invalidam os estudos", "informação falsa", "informações falsas", "omissão de informações", "omitiu"],
      ["vistoria", "fiscalização", "constatou", "constatad", "foram identificad", "foi identificad", "verificou-se"]]},
    {"nome": "porte_construcao_e_exposicao", "rotulo": "porte, construção e exposição de pessoas ou território, juntos", "nivel": "media", "efeito": "apuracao", "escopo": "caso", "minimo": 3, "grupos": [
      ["volume útil", "volume total", "volume final", "altura máxima", "capacidade total"],
      ["método construtivo", "alteamento", "a montante", "fator de segurança", "drenagem interna", "fundação da pilha", "pilha de rejeito", "empilhamento"],
      ["comunidade", "moradores", "residência", "população a jusante", "zona de autossalvamento", "mancha de inundação", "captação para abastecimento"]]},
    {"nome": "area_protegida", "rotulo": "sobreposição com área protegida", "nivel": "media", "efeito": "monitoramento", "escopo": "trecho", "minimo": 2, "grupos": [
      ["inserida n", "inserido n", "inseridas n", "inseridos n", "sobreposição", "sobrepõe", "dentro dos limites d"],
      ["unidade de conservação", "área de proteção ambiental", "zona de amortecimento", "monumento natural", "parque estadual", "parque nacional", "estação ecológica", "terra indígena", "território quilombola"]]}
  ],
  "supressao": {
    "termos": ["supress", "suprimid", "desmat"],
    "nivel": "media",
    "fatores_para_sinalizar": 2,
    "referencia_ha": null,
    "referencia_percentual": null,
    "sensibilidade": ["mata atlântica", "estágio médio", "estágio avançado", "ameaçada", "nascente", "preservação permanente", "unidade de conservação", "campo rupestre", "cavidade"],
    "social": ["comunidade", "abastecimento", "captação", "uso tradicional", "quilombol", "indígena"],
    "acumulado": ["cumulativ", "sinérgic", "acumulad", "já suprimid", "outras supressões"],
    "contexto": ["parecer contrário", "parecer desfavorável", "autuad", "auto de infração", "sem autorização", "dispensad", "corretiv"]
  }
}$cfg$::jsonb), 'PRIORIDADE_APURACAO_V1: desligada, para homologação');
end $do$;
commit;
