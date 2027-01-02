-- Publicar a página (index.html) antes de instalar: ela traz o texto dos motivos novos.
-- Ordem de instalação: 20270137 → 20270136 → 20270138 → esta. A 20270136 confere a versão anterior da função.
--
-- Prova do impacto (RAD-013): a leitura passa a olhar o papel de cada frase, e não só as palavras do trecho.
-- Achado na segunda amostra (02/01/2027): 25 de 31 sugestões erradas, porque o verbo ("verificou-se") e a palavra de impacto
-- ("intervenção") valiam mesmo quando uma não se referia à outra. A lista de palavras de impacto continua a mesma.
--   fato:        a constatação recai sobre o dano, ou o dano aparece como já realizado em frase de constatação
--   previsao:    o que está previsto é o próprio dano ou intervenção
--   risco:       o risco é de um dano nomeado
--   autorizacao: o ato autoriza a intervenção
--   sem impacto: condicionante, medida preventiva, norma ou definição, negação, constatação de outra coisa
-- Terceira amostra (02/01/2027, apoio de IA e revisão editorial; não é homologação humana independente), quatro critérios:
--   compensação não apaga a intervenção futura descrita no trecho, e a falta de quantidade não a exclui
--   risco dito em geral ("quando lançados sem tratamento, podem causar") fica em branco; risco ligado ao projeto é risco fundamentado
--   método de cálculo ou de inventário, sem resultado, fica em branco
--   "regularizada" ou "autorizada" não prova execução
-- Muda só a sugestão calculada quando a pessoa abre o caso. Marcações, notas, régua, status e fila não mudam, e nada é reprocessado.
begin;
do $do$
begin
  if not md5((select prosrc from pg_proc where oid = 'app_private.licenciamento_ler_trecho(text, text)'::regprocedure)) = any (array['4fc181b1c8f8d721bf41a7b7b7bfc492','340b79fb741459145c15e0dd48493d8f']) then
    raise exception 'instale antes a 20270137, ou revise esta migração: a função licenciamento_ler_trecho é outra';
  end if;
end $do$;

-- Papéis de uma frase já normalizada (minúsculas, sem acento).
create or replace function app_private.licenciamento_papeis_da_frase(p_frase text) returns text[]
language plpgsql immutable set search_path = pg_catalog as $f$
declare f text; g text; h text; r text[] := '{}'; v_constata boolean; v_autuacao boolean; v_deve boolean; v_hipotese boolean; v_norma boolean; v_nega boolean; v_geral boolean;
  m text; v_proprio boolean; v_metodo boolean; v_teorico boolean;
  -- o que se faz no terreno, e o que resulta disso
  acao constant text := '(supress(?:ao|oes)|desmatamentos?|intervenc(?:ao|oes)|rebaixamentos?|reassentamentos?|evacuac(?:ao|oes)|demiss(?:ao|oes))';
  efeito constant text := '(contaminac(?:ao|oes)|contaminad[oa]s?|poluic(?:ao|oes)|assoreamentos?|eros(?:ao|oes)|erosiv[oa]s?|degradac(?:ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimentos?|deslizamentos?|rachaduras?|desalojad[oa]s?|mortes?|mortandade|impactos? (?:negativ|advers|signific)[a-z]*)';
  dano text := '(' || acao || '|' || efeito || ')';
  constata constant text := '\m(constatou-se|constataram-se|constatad[oa]s?|verificou-se|verificaram-se|foi verificad[oa]|foram verificad[oa]s)\M';
  futuro constant text := '(sera|serao|havera|haverao|ocorrera|ocorrerao|previst[oa]s?|preve|preveem|prevendo|estima-se|estimad[oa]s?)';
begin
  -- "área de intervenção" é nome de lugar, não é fato
  f := regexp_replace(p_frase, '\mareas? (de|da|das) (intervenc(ao|oes)|supress(ao|oes))\M', 'area #', 'g');
  v_autuacao := f ~ '\m(autos? de infracao|foi autuad[oa]|foram autuad[oa]s)\M';
  v_constata := f ~ constata;
  -- "não foi constatada contaminação", "não representa risco", "não vislumbra a intervenção". "Não só" e "não é possível" não negam o dano.
  v_nega := f ~ ('\mnao (?!so\M|somente|apenas|obstante|e possivel|autorizad|regularizad)([a-z-]+ ){1,6}?(' || dano || '|riscos?|previst[oa]s?)\M')
    or f ~ ('\m(nenhum|nenhuma|inexistencia|ausencia|sem|tampouco|descartad[oa]) ([a-z-]+ ){0,4}?(' || dano || '|riscos?)\M') or f ~ '\m(baix[oa]|remot[oa]|minim[oa]|improvavel) (possibilidade|probabilidade|risco)\M';
  v_deve := f ~ '\m(deve|devem|devera|deverao|devendo|cabera|condicionantes?|condicionad[oa]s?|fica vedad[oa]|obrigad[oa]s?)\M|\mnao (podera|poderao|pode|podem)\M';
  v_hipotese := f ~ '\m(caso|eventual|eventuais|eventualmente|se houver|se necessari[oa]|quando necessari[oa])\M|\mpassive(l|is) de (controle|mitigacao|recuperacao|licenciamento)';
  -- texto de norma ou definição: "Impacto negativo reversível: intervenção que cause alteração"
  v_norma := f ~ '^\W*(art(igo)?\.? ?[0-9]|§|paragrafo unico|(impactos?|danos?|riscos?)[a-z ]{0,40}:)|\m(entende-se|considera-se|consideram-se|define-se) |\mque (cause|causem|implique|impliquem|possa|possam|venha|venham)\M|\m(artigo|lei|decreto|resolucao|deliberacao|portaria|instrucao normativa|manual)\M[^.;]{0,60}\m(preve|estabelece|determina|dispoe|veda|exige|define)\M';

  -- o trecho fala deste empreendimento ou do lugar dele, e não do que acontece em geral
  v_proprio := f ~ '\m([oa]s?|d[oa]s?|n[oa]s?) (projetos?|empreendimentos?|implantac(ao|oes)|operac(ao|oes)|ampliac(ao|oes)|instalac(ao|oes)|lavras?|minas?|cavas?|pilhas?|barragens?|taludes?|diques?|areas?|corregos?|rebaixamento|supressao|nascentes?|lencol freatico)\M|\mareas que serao\M';
  -- explicação teórica: "efluentes, quando lançados sem tratamento, podem ocasionar poluição"; ou risco citado sem causa nem lugar
  v_teorico := not v_proprio and (f ~ '\m(quando|se|caso|sempre que)\M( [a-z]+){1,8}? ?(sem|inadequad|incorret|indevid)|\msem o devido (tratamento|controle)\M'
    or not f ~ '\m(devido a[os]?|em (razao|decorrencia|funcao|virtude) d[aeo]s?|por causa d[aeo]s?|uma vez que|pois|porque|decorrentes? d[aeo]s?)\M');
  -- método de cálculo ou de inventário sem o resultado: "a estimativa dos indivíduos a serem suprimidos foi realizada com base em…"
  v_metodo := f ~ '\m(estimativas?|caracterizacao|amostragem|inventario|metodologia|metodo|calculo|censo|levantamento|densidade)\M'
    and f ~ '\m(com base n[oa]s?|a partir d[aeo]s?|por meio d[aeo]s?|foi possivel determinar|(foi|foram) (calculad|estimad|obtid|determinad|realizad)[oa]s?)\M'
    and not f ~ '[0-9] ?(ha|hectares?|m2|m3|m²|m³|%|individuos|arvores|especimes|cavidades)(\M|$)';

  -- "caso seja constatada contaminação" e "qualquer supressão sem autorização constitui infração" não relatam fato
  v_geral := f ~ ('\m(caso|se|quando|sempre que|na hipotese de|em caso de)\M( [a-z]+){0,4} ' || constata) or f ~ '^\W*(qualquer|tod[oa]s?)\M|\m(constitui|configura) (infracao|crime)';

  -- dano que é objeto de prevenção ou de controle não é dano previsto: "para evitar o vazamento", "monitoramento de áreas suscetíveis à erosão"
  g := f;
  for i in 1..6 loop
    g := regexp_replace(g, '\m((?:evit|preven|preveni|control|mitig|minimiz|reduz|contenc|conter|combat|monitor|recuper|estabiliz|mape|direcion|trat|impe[cd]i|gerenci|gestao|destinac|remediac|identific|inspec|avalia|checag)[a-z]*(?: [a-z,/-]+){0,12}? )' || efeito || '\M', '\1#', 'g');
  end loop;
  if g <> f then r := r || 'medida'::text; end if;
  -- diagnóstico ou dimensionamento de um risco não é o risco
  g := regexp_replace(g, '\m(diagnosticos?|estudos?|avaliac(?:ao|oes)|analises?|mapeamentos?|dimensionar|dimensionamento|quantificac(?:ao|oes)|modelagem|classes?|categorias?)((?: [a-z,]+){0,8}? )riscos?\M', '\1\2#', 'g');
  -- dano que só qualifica outra palavra não é o sujeito: "produto oriundo da intervenção será utilizado", "autorização para intervenção"
  m := regexp_replace(g, '\m(d[aeo]s?|para|por|pel[ao]s?|em|n[ao]s?|com|sobre|ao|aos) ((?:a|o|as|os) )?' || dano || '\M', '\1 #', 'g');

  -- o pedido, o estudo, a compensação ou a recuperação de um dano não são o dano: "requerimento de supressão", "recuperação da área degradada"
  h := regexp_replace(f, '\m(requerimentos?|pedidos?|solicitac(?:ao|oes)|projetos?|programas?|planos?|plantas?|estudos?|inventarios?|propostas?|relatorios?|compensac(?:ao|oes)|recuperac(?:ao|oes)|recomposic(?:ao|oes)|correc(?:ao|oes)|controles?|medidas?|estruturas?|regularidade|conformidade|legalidade|viabilidade|necessidade|possibilidade|probabilidade|potencial|riscos?|ausencia|inexistencia|analises?|avaliac(?:ao|oes))(?: [a-z]+)? (de|da|do|das|dos|a|ao|para|para a|pela|pelo|por)(?: area| areas| processos?| nova| novas)? ' || dano || '\M', '\1 #', 'g');

  -- fato: o dano é o que foi constatado ("foi constatada a supressão"), ou o sujeito do que já aconteceu ("verificou-se que a intervenção foi realizada")
  if not v_geral and (
       h ~ (constata || '(,[^,]{1,60},| em campo| in loco| em vistoria| tambem| ainda| pel[oa] (?:equipe tecnica|equipe|fiscalizacao|tecnico))?( que (?:houve|ocorreu|ocorreram|(?:foi|foram) (?:realizad|executad|praticad)[oa]s?))?( [ao]s?| uma?| duas| dois)?( (?:existencia|ocorrencia|presenca|pratica|realizacao|execucao|sinais|focos|pontos) (?:de|da|do|das|dos))?( (?!possive|potencia|eventua|futur|suposta|baix|nenhum|nao|sem)[a-z]+)? ?\m' || dano || '\M')
    or h ~ (constata || ' que ([ao]s? |uma? |parte d[ao]s? |houve )?' || dano || '\M[^.;:]{0,90}?\m(foi|foram|ja|ja foi|ja foram|anteriormente) (realizad|executad|praticad|ocorrid)[oa]s?\M')
    or ((v_constata or v_autuacao) and not v_nega and (
          h ~ ('\m' || dano || '( [a-z]+)? (extrapola|extrapolam|extrapolou|extrapolaram|atingiu|atingiram|ocorreu|ocorreram|causou|causaram|afetou|afetaram)\M')
       or h ~ ('\m' || dano || '\M[^.;:]{0,90}?\m(sem (a devida |a previa |previa |a )?(autorizacao|licenca|regularizacao)|nao (autorizad|licenciad)[oa]s?)\M')
       or h ~ ('\msem (a devida |a previa |previa |a )?(autorizacao|licenca|regularizacao)\M[^.;:]{0,60}?\m' || dano || '\M'))))
    and not f ~ '\mnao (se )?((foi|foram|houve|ha|havia|tendo sido|sendo|tendo|tenha|tenham) )?(sido )?(constat|verific|identific|observ)'
    -- autorizada ou regularizada não quer dizer executada
    and not (f ~ ('\m' || acao || '( [a-z]+){0,3} (?<!nao )(regularizad|autorizad|licenciad)[oa]s?\M') and not f ~ '\m(ja|iniciad[oa]s?|realizad[oa]s?|executad[oa]s?|sem (a devida |a previa |previa |a )?(autorizacao|licenca)|nao (autorizad|licenciad)[oa]s?)\M')
  then r := r || 'fato'::text;
  -- realizado, mas ninguém constata nesta frase: impede chamar o resto de previsão, e não vira "impacto ocorrido"
  elsif f ~ ('\m' || acao || '\M( [a-z]+){0,3} (ja )?(realizad|executad|ocorrid)[oa]s?\M') and not f ~ ('\m(ser|serem|sera|serao)\M( [a-z]+){0,3} (realizad|executad)') then r := r || 'realizado'::text;
  end if;
  if v_autuacao and not 'fato' = any(r) then r := r || 'autuacao'::text; end if;
  if v_constata and not 'fato' = any(r) then r := r || 'outra_constatacao'::text; end if;
  if v_nega then r := r || 'negacao'::text; end if;
  if v_deve then r := r || 'condicionante'::text; end if;
  if v_norma then r := r || 'norma'::text; end if;
  if v_metodo then r := r || 'metodologia'::text; end if;
  if f ~ ('\mregulariza(d[oa]s?|cao|r)\M[^.;:]{0,60}?\m' || acao || '\M|\m' || acao || '\M[^.;:]{0,60}?\mregularizad[oa]s?\M') then r := r || 'regularizacao'::text; end if;

  if f ~ '\m(fica|ficam) autorizad[oa]s?\M|\m(?<!nao )autoriza(-se)? (a|o|as|os)\M' and f ~ ('\m' || dano || '\M') then r := r || 'autorizado'::text; end if;

  -- "cavidades alvo de impacto negativo irreversível" prevê o impacto mesmo dentro de uma condicionante
  if (f ~ ('\m(alvo de|sujeit[oa]s? a|sofrer|sofrera|sofrerao|sofrerem|devera(o)? (ocorrer|haver))( [aeo]s?)?( [a-z]+)? ' || dano || '\M') or f ~ '\m(a ser(em)?|devera(o)? ser) (suprimid|impactad|afetad)[oa]s?\M'
      -- a compensação não apaga a intervenção futura que ela descreve
      or (not f ~ '^ ?se ' and f ~ ('\m' || acao || '\M( [a-z0-9]+){0,6} (a ser(em)?|que (sera|serao)) (realizad|executad)[oa]s?\M'))) and not v_norma and not v_nega and not v_metodo
  then r := r || 'previsao'::text;
  elsif not (v_deve or v_hipotese or v_norma or v_nega or v_metodo) and (
       -- sem preposição no meio: "prevista a supressão" prevê; "prevê pagamento por danos" não
       g ~ ('\m' || futuro || '\M( (?!por|para|de|da|do|das|dos|em|na|no|com|como|a ser)[a-z]+){0,3}?( (?:realizacao|ocorrencia|necessidade|execucao) (?:de|da|do|das|dos))? ?\m' || dano || '\M')
    or g ~ '\m(sera|serao|a ser|a serem) suprimid[oa]s?\M'
    or m ~ ('\m' || dano || '\M[^.;:]{0,60}?\m(sera|serao|previst[oa]s?) ?(necessari[oa]s?|realizad[oa]s?|executad[oa]s?|inevitave(l|is))?( [,a-z]+)?( (?:na|no|em|para|pel[oa])\M|[,.;]|$)') and not g ~ ('\m' || dano || '\M[^.;:]{0,60}?\mser(a|ao) (objeto|compensad|regularizad|controlad|mitigad|monitorad|tratad|apresentad|recuperad)')
    or (v_proprio and g ~ ('\m(podera|poderao|pode|podem|ira|irao)\M( [a-z]+){0,2} (causar|gerar|provocar|acarretar|ocasionar|resultar)\M[^.;:]{0,80}?\m' || dano || '\M'))
    or g ~ ('\m' || dano || '\M( [a-z]+){0,2} (podera|poderao|pode|podem) ocorrer\M|\m(podera|poderao|pode|podem) (ocorrer|haver)( [a-z]+)? ' || dano || '\M')
    or g ~ ('\m(impactos?|efeitos?)\M[^.;:]{0,30}\m(podera|poderao|pode|podem) ocorrer\M[^.;:]{0,160}?\m' || dano || '\M')
    or g ~ ('\mpassive(l|is) de (aprovacao|autorizacao)\M[^.;:]{0,80}?\m' || acao || '\M'))
  then r := r || 'previsao'::text; end if;

  -- dano possível, neste empreendimento, com o mecanismo explicado, é risco fundamentado
  if 'previsao' = any(r) and v_proprio and g ~ ('\m(podera|poderao|pode|podem)\M( [a-z]+){0,2} (causar|gerar|provocar|acarretar|ocasionar|resultar)\M[^.;:]{0,80}?\m' || efeito || '\M')
     and f ~ '\m(assim|pois|uma vez que|porque|consequentemente)\M' and not g ~ '\mimpactos? (negativ|advers|signific)' then r := array_remove(r, 'previsao') || 'risco'::text; end if;
  if v_teorico and (f ~ ('\mriscos?\M[^.;:]{0,40}?\m' || dano || '\M') or f ~ ('\m(pode|podem|podera|poderao)\M[^.;:]{0,60}?\m' || efeito || '\M')) then r := r || 'risco_generico'::text; end if;

  if not (v_norma or v_nega or v_hipotese or v_teorico) and (
       g ~ ('\mriscos? (de|da|do|das|dos|a|as|ao|aos|para|sobre)( [a-z]+){0,3}? ?\m' || dano || '\M')
    or g ~ ('\m(possibilidade de|passive(l|is) de (causar|gerar|provocar|sofrer))( [a-z]+)? ?\m' || dano || '\M')
    or g ~ '\mriscos? (a|as|ao|aos|para|sobre)( (a|o|as|os))? (nascentes?|comunidades?|moradores|populacao|cavidades?)\M') then
    r := array_remove(r, 'previsao') || 'risco'::text; end if;

  if f ~ ('\m(alega(m|ram|-se)?|alegad[oa]s?|suposta(mente)?|supost[oa]s?|teria(m)?|denuncia(m|ram|-se)?|denuncias|segundo (a|o|os|as) (denuncias?|denunciantes?|empresa|empreendedor|moradores)|de acordo com (a|o) (empresa|empreendedor|denunciante)|(empresa|empreendedor|empreendimento) (informou|informa|declarou|declara|afirmou|afirma))\M[^.;]*\m(' || dano || ')\M')
     and not v_nega and not f ~ '\m(minimiz|reduz|evit|mitig)[a-z]*\M|\m(pretende|pretendem|nos proximos|(autorizac(ao|oes)|cadastros?|projetos?|requerimentos?) (de|dos?|para))\M'
  then r := r || 'alegacao'::text; end if;
  return r;
end $f$;
revoke all on function app_private.licenciamento_papeis_da_frase(text) from public, anon, authenticated;

create or replace function app_private.licenciamento_ler_trecho(p_tipo_documento text, p_trecho text) returns jsonb
language plpgsql immutable set search_path = pg_catalog as $f$
declare t text := app_private.licenciamento_normalizar(p_trecho); s text[] := '{}'; k text[] := '{}'; r text[]; todos text[] := '{}'; v_motivo text;
  v_estudo boolean := p_tipo_documento in ('relatorio_de_impacto_ambiental','estudo_de_impacto_ambiental');
begin
  -- frase termina em ponto seguido de maiúscula (ou de título numerado); "n. 2100" e "art. 20" continuam na mesma frase
  for r in select app_private.licenciamento_papeis_da_frase(regexp_replace(app_private.licenciamento_normalizar(x), '\m(gestao|coordenacao|setor|central|canal|nucleo|ouvidoria)( (de|e|para))+ denuncias\M', ' ', 'g'))
             from regexp_split_to_table(p_trecho, '(?<=[.;!?”"])\s+(?=[“"✓]?\s?(?:[0-9]+(?:\.[0-9]+)+\.? )?[A-ZÀ-Ý])') x loop
    todos := todos || r;
  end loop;
  if 'fato' = any(todos) then s := s || 'constatado'::text; end if;
  if 'autorizado' = any(todos) then s := s || 'autorizado'::text; end if;
  if 'risco' = any(todos) then s := s || 'risco'::text; end if;
  if 'previsao' = any(todos) then s := s || 'previsao'::text; end if;
  if 'alegacao' = any(todos) then s := s || 'alegacao'::text; end if;
  -- "risco" dito no futuro continua sendo risco
  if s @> array['risco','previsao'] then s := array_remove(s, 'previsao'); end if;
  v_motivo := case
    when cardinality(s) > 1 or (cardinality(s) = 1 and s[1] in ('previsao','risco') and todos && array['realizado','autuacao']) then 'sinais_em_conflito'
    when cardinality(s) = 1 and v_estudo and s[1] in ('constatado','autorizado','risco') then 'estudo_da_empresa'
    when cardinality(s) = 1 then null
    when 'autuacao' = any(todos) then 'autuacao_sem_dano'
    when 'negacao' = any(todos) and not todos && array['norma','condicionante'] then 'negacao'
    when t !~ '\m(supress(ao|oes)|suprimid[oa]s?|desmatamento|intervenc(ao|oes)|contaminac(ao|oes)|contaminad[oa]s?|poluic(ao|oes)|assoreamento|erosao|degradac(ao|oes)|degradad[oa]s?|danos?|vazamentos?|rompimento|rebaixamento|deslizamento|rachaduras?|impactos? (negativ|advers|signific)[a-z]*)\M' then 'sem_sinal'
    when 'norma' = any(todos) then 'norma'
    when 'metodologia' = any(todos) then 'metodologia'
    when 'condicionante' = any(todos) then 'condicionante'
    when 'negacao' = any(todos) then 'negacao'
    when 'risco_generico' = any(todos) then 'risco_generico'
    when 'regularizacao' = any(todos) then 'regularizacao'
    when 'medida' = any(todos) then 'medida_preventiva'
    when 'outra_constatacao' = any(todos) then 'constatacao_sem_dano'
    else 'sem_sinal' end;
  if t ~ '\m(supress(ao|oes)|suprimid[oa]s?|vegetacao|nascentes?|cursos? d.?agua|corregos?|contaminac(ao|oes)|assoreamento|cavidades?|fauna|flora)\M' then k := k || 'ambiental'::text; end if;
  if t ~ '\m(comunidades?|familias?|moradores?|reassentamento|quilombolas?|evacuacao|desalojad[oa]s?)\M' then k := k || 'social'::text; end if;
  if t ~ '\m(empregos?|demiss(ao|oes)|arrecadacao|producao paralisada)\M' then k := k || 'economico'::text; end if;
  return jsonb_build_object('ocorrencia', case when v_motivo is null then s[1] end, 'sem_sugestao', v_motivo, 'sinais', to_jsonb(s), 'tipo', case when cardinality(k) = 1 then k[1] end,
    'medidas', (select coalesce(jsonb_agg(distinct btrim(m[1])), '[]') from regexp_matches(p_trecho, '((?:R\$ ?)?[0-9][0-9.,]*(?: (?:mil|milhão|milhões|bilhão|bilhões))? ?(?:hectares|hectare|ha|km²|km|m³|m²|toneladas|pessoas|famílias|indivíduos|espécimes)\M|R\$ ?[0-9][0-9.,]*[0-9](?: (?:mil|milhões|milhão|bilhões|bilhão))?)', 'g') m),
    'datas', (select coalesce(jsonb_agg(distinct m[1]), '[]') from regexp_matches(p_trecho, '(?<![0-9/])([0-3][0-9]/[01][0-9]/[12][0-9]{3})(?![0-9])', 'g') m));
end $f$;
commit;
