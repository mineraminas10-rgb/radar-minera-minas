-- PENDENTE: não aplicada. Exige 20270134_cinco_situacoes_do_impacto.sql. Desfaz com 20270137_autuacao_sem_dano_rollback.sql.
-- Publicar a página (index.html) antes de instalar: ela traz o texto do motivo novo, `autuacao_sem_dano`.
--
-- Prova do impacto (RAD-013): duas correções na leitura do trecho, achadas na classificação independente de 31/12/2026.
--   1. Auto de infração sem descrição do dano deixa de sugerir "impacto ocorrido". O campo fica em branco, com o motivo.
--   2. "Denúncias" no nome de um setor deixa de sugerir "alegação".
-- Muda só a sugestão calculada quando a pessoa abre o caso. Marcações, notas, régua, status e fila não mudam, e nada é reprocessado.
begin;
do $do$
begin
  if not md5((select prosrc from pg_proc where oid = 'app_private.licenciamento_ler_trecho(text, text)'::regprocedure)) = any (array['7de147746e2650d73e466700f35b54de','4fc181b1c8f8d721bf41a7b7b7bfc492']) then
    raise exception 'a função licenciamento_ler_trecho mudou: revise esta migração';
  end if;
end $do$;

create or replace function app_private.licenciamento_ler_trecho(p_tipo_documento text, p_trecho text) returns jsonb
language plpgsql immutable set search_path = pg_catalog as $f$
declare t text := app_private.licenciamento_normalizar(p_trecho); s text[] := '{}'; k text[] := '{}'; v_estudo boolean := p_tipo_documento in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental'); v_nega boolean; v_motivo text;
  v_autuacao boolean; v_dano boolean;
begin
  v_nega := t ~ '\mnao (se )?(foi|foram|ha|houve|haver|constat|verific|identific|observ|ocorr)|\m(nenhum|nenhuma|inexistencia|ausencia de (impacto|dano|risco))\M';
  -- nome de setor não é denúncia: "Coordenação de Fiscalização e Gestão de Denúncias"
  t := regexp_replace(t, '\m(gestao|coordenacao|setor|central|canal|nucleo|ouvidoria)( (de|e|para))+ denuncias\M', ' ', 'g');
  -- autuação sozinha não descreve dano: o próprio trecho precisa constatar um fato e dizer qual dano ou intervenção
  v_autuacao := t ~ '\m(autos? de infracao|foi autuad[oa]|foram autuad[oa]s)\M';
  v_dano := t ~ '\m(constatou-se|constataram-se|constatad[oa]s?|verificou-se|foi verificad[oa]|foram verificad[oa]s|sem autorizacao)\M'
    and t ~ '\m(supress(ao|oes)|suprimid[oa]s?|desmatamento|intervenc(ao|oes)|contaminac(ao|oes)|contaminad[oa]s?|poluic(ao|oes)|assoreamento|erosao|degradac(ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimento|rebaixamento|deslizamento|rachaduras?|evacuacao|desalojad[oa]s?|mortes?|mortandade)\M';
  if t ~ '\m(constatou-se|constatad[oa]s?|verificou-se|foi verificad[oa]|foram verificad[oa]s|foi autuad[oa]|auto de infracao|sem autorizacao)\M' then s := s || 'constatado'::text; end if;
  if t ~ '\m(fica|ficam) autorizad[oa]s?\M|\mautoriza(-se)? (a|o|as|os)\M' then s := s || 'autorizado'::text; end if;
  if t ~ '\m(riscos?|possibilidade de|passive(l|is) de)\M' then s := s || 'risco'::text; end if;
  if t ~ '\m(sera|serao|havera|devera|deverao|ocorrera|ocorrerao|podera|poderao|previst[oa]s?|estima-se|estimad[oa]s?|prognostico|a ser(em)? (suprimid|implantad|impactad|afetad)[oa]s?)\M' then s := s || 'previsao'::text; end if;
  if t ~ '\m(alega(m|ram|-se)?|alegad[oa]s?|suposta(mente)?|supost[oa]s?|teria(m)?|denuncia(m|ram|-se)?|denuncias|segundo (a|o|os|as) (denuncias?|denunciantes?|empresa|empreendedor|moradores)|de acordo com (a|o) (empresa|empreendedor|denunciante)|(empresa|empreendedor|empreendimento) (informou|informa|declarou|declara|afirmou|afirma))\M' then s := s || 'alegacao'::text; end if;
  -- sinal sem impacto no mesmo trecho não diz nada: "verificou-se que a área fica na APA" é localização
  if t !~ '\m(supress(ao|oes)|suprimid[oa]s?|desmatamento|intervenc(ao|oes)|contaminac(ao|oes)|contaminad[oa]s?|poluic(ao|oes)|assoreamento|erosao|degradac(ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimento|rebaixamento|deslizamento|rachaduras?|irregular(es|idades?)?|infrac(ao|oes)|sem autorizacao|evacuacao|desalojad[oa]s?|reassentamento|mortes?|mortandade|demiss(ao|oes)|impactos? (negativ|advers|signific)[a-z]*)\M' then s := '{}'; end if;
  -- "risco" dito no futuro continua sendo risco
  if s @> array['risco','previsao'] then s := array_remove(s, 'previsao'); end if;
  v_motivo := case when cardinality(s) = 0 then 'sem_sinal' when cardinality(s) > 1 then 'sinais_em_conflito' when v_nega then 'negacao' when s[1] = 'constatado' and v_autuacao and not v_dano then 'autuacao_sem_dano' when v_estudo and s[1] in ('constatado','autorizado','risco') then 'estudo_da_empresa' end;
  if t ~ '\m(supress(ao|oes)|suprimid[oa]s?|vegetacao|nascentes?|cursos? d.?agua|corregos?|contaminac(ao|oes)|assoreamento|cavidades?|fauna|flora)\M' then k := k || 'ambiental'::text; end if;
  if t ~ '\m(comunidades?|familias?|moradores?|reassentamento|quilombolas?|evacuacao|desalojad[oa]s?)\M' then k := k || 'social'::text; end if;
  if t ~ '\m(empregos?|demiss(ao|oes)|arrecadacao|producao paralisada)\M' then k := k || 'economico'::text; end if;
  return jsonb_build_object('ocorrencia', case when v_motivo is null then s[1] end, 'sem_sugestao', v_motivo, 'sinais', to_jsonb(s), 'tipo', case when cardinality(k) = 1 then k[1] end,
    'medidas', (select coalesce(jsonb_agg(distinct btrim(m[1])), '[]') from regexp_matches(p_trecho, '((?:R\$ ?)?[0-9][0-9.,]*(?: (?:mil|milhão|milhões|bilhão|bilhões))? ?(?:hectares|hectare|ha|km²|km|m³|m²|toneladas|pessoas|famílias|indivíduos|espécimes)\M|R\$ ?[0-9][0-9.,]*[0-9](?: (?:mil|milhões|milhão|bilhões|bilhão))?)', 'g') m),
    'datas', (select coalesce(jsonb_agg(distinct m[1]), '[]') from regexp_matches(p_trecho, '(?<![0-9/])([0-3][0-9]/[01][0-9]/[12][0-9]{3})(?![0-9])', 'g') m));
end $f$;
commit;
