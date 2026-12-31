-- PENDENTE: não aplicada. Exige 20270131_prova_sugerida.sql. Desfaz com 20270134_cinco_situacoes_do_impacto_rollback.sql.
--
-- Prova do impacto (RAD-013): cinco situações separadas.
--   constatado  impacto ocorrido         documento oficial diz que aconteceu
--   risco       risco fundamentado       documento oficial aponta o risco e o motivo técnico
--   previsao    previsão de impacto      estudo ou órgão projeta o que deve acontecer
--   autorizado  autorização formal       ato oficial permite a intervenção; não prova que ela foi feita
--   alegacao    alegação sem comprovação alguém afirma, e nenhum documento oficial confirma
-- A régua não muda: só `constatado` pontua, como antes. As outras ficam registradas com o próprio nome; não pontuar não quer dizer que o fato
-- seja irrelevante. Risco citado em estudo da empresa não é sugerido como risco fundamentado: quem decide é a pessoa.
begin;
do $do$
declare r record;
begin
  for r in select * from (values
    ('app_private.licenciamento_ler_trecho(text, text)', array['852656a68b2f9593fd135eee743cafc6','7de147746e2650d73e466700f35b54de']),
    ('public.licenciamento_prova_abrir(uuid)', array['f527f3ba16a8a342fde4d682d86ed511','3b4d568f58bbae924a7ed7b29e8000ea'])
  ) x(f, aceitos) loop
    if not md5((select prosrc from pg_proc where oid = r.f::regprocedure)) = any (r.aceitos) then raise exception 'a função % mudou: revise esta migração', r.f; end if;
  end loop;
end $do$;

alter table public.licenciamento_marcacoes drop constraint if exists licenciamento_marcacoes_ocorrencia_check;
alter table public.licenciamento_marcacoes add constraint licenciamento_marcacoes_ocorrencia_check check (ocorrencia in ('constatado','risco','previsao','autorizado','alegacao'));

create or replace function app_private.licenciamento_ler_trecho(p_tipo_documento text, p_trecho text) returns jsonb
language plpgsql immutable set search_path = pg_catalog as $f$
declare t text := app_private.licenciamento_normalizar(p_trecho); s text[] := '{}'; k text[] := '{}'; v_estudo boolean := p_tipo_documento in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'); v_nega boolean; v_motivo text;
begin
  v_nega := t ~ '\mnao (se )?(foi|foram|ha|houve|haver|constat|verific|identific|observ|ocorr)|\m(nenhum|nenhuma|inexistencia|ausencia de (impacto|dano|risco))\M';
  if t ~ '\m(constatou-se|constatad[oa]s?|verificou-se|foi verificad[oa]|foram verificad[oa]s|foi autuad[oa]|auto de infracao|sem autorizacao)\M' then s := s || 'constatado'::text; end if;
  if t ~ '\m(fica|ficam) autorizad[oa]s?\M|\mautoriza(-se)? (a|o|as|os)\M' then s := s || 'autorizado'::text; end if;
  if t ~ '\m(riscos?|possibilidade de|passive(l|is) de)\M' then s := s || 'risco'::text; end if;
  if t ~ '\m(sera|serao|havera|devera|deverao|ocorrera|ocorrerao|podera|poderao|previst[oa]s?|estima-se|estimad[oa]s?|prognostico|a ser(em)? (suprimid|implantad|impactad|afetad)[oa]s?)\M' then s := s || 'previsao'::text; end if;
  if t ~ '\m(alega(m|ram|-se)?|alegad[oa]s?|suposta(mente)?|supost[oa]s?|teria(m)?|denuncia(m|ram|-se)?|denuncias|segundo (a|o|os|as) (denuncias?|denunciantes?|empresa|empreendedor|moradores)|de acordo com (a|o) (empresa|empreendedor|denunciante)|(empresa|empreendedor|empreendimento) (informou|informa|declarou|declara|afirmou|afirma))\M' then s := s || 'alegacao'::text; end if;
  -- sinal sem impacto no mesmo trecho não diz nada: "verificou-se que a área fica na APA" é localização
  if t !~ '\m(supress(ao|oes)|suprimid[oa]s?|desmatamento|intervenc(ao|oes)|contaminac(ao|oes)|contaminad[oa]s?|poluic(ao|oes)|assoreamento|erosao|degradac(ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimento|rebaixamento|deslizamento|rachaduras?|irregular(es|idades?)?|infrac(ao|oes)|sem autorizacao|evacuacao|desalojad[oa]s?|reassentamento|mortes?|mortandade|demiss(ao|oes)|impactos? (negativ|advers|signific)[a-z]*)\M' then s := '{}'; end if;
  -- "risco" dito no futuro continua sendo risco
  if s @> array['risco','previsao'] then s := array_remove(s, 'previsao'); end if;
  v_motivo := case when cardinality(s) = 0 then 'sem_sinal' when cardinality(s) > 1 then 'sinais_em_conflito' when v_nega then 'negacao' when v_estudo and s[1] in ('constatado','autorizado','risco') then 'estudo_da_empresa' end;
  if t ~ '\m(supress(ao|oes)|suprimid[oa]s?|vegetacao|nascentes?|cursos? d.?agua|corregos?|contaminac(ao|oes)|assoreamento|cavidades?|fauna|flora)\M' then k := k || 'ambiental'::text; end if;
  if t ~ '\m(comunidades?|familias?|moradores?|reassentamento|quilombolas?|evacuacao|desalojad[oa]s?)\M' then k := k || 'social'::text; end if;
  if t ~ '\m(empregos?|demiss(ao|oes)|arrecadacao|producao paralisada)\M' then k := k || 'economico'::text; end if;
  return jsonb_build_object('ocorrencia', case when v_motivo is null then s[1] end, 'sem_sugestao', v_motivo, 'sinais', to_jsonb(s), 'tipo', case when cardinality(k) = 1 then k[1] end,
    'medidas', (select coalesce(jsonb_agg(distinct btrim(m[1])), '[]') from regexp_matches(p_trecho, '((?:R\$ ?)?[0-9][0-9.,]*(?: (?:mil|milhão|milhões|bilhão|bilhões))? ?(?:hectares|hectare|ha|km²|km|m³|m²|toneladas|pessoas|famílias|indivíduos|espécimes)\M|R\$ ?[0-9][0-9.,]*[0-9](?: (?:mil|milhões|milhão|bilhões|bilhão))?)', 'g') m),
    'datas', (select coalesce(jsonb_agg(distinct m[1]), '[]') from regexp_matches(p_trecho, '(?<![0-9/])([0-3][0-9]/[01][0-9]/[12][0-9]{3})(?![0-9])', 'g') m));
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
    'nota', app_private.licenciamento_calcular(p_event_id));
end $f$;
commit;
