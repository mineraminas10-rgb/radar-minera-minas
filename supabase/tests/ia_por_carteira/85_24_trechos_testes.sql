-- Os 24 trechos sorteados para a homologação da prova do impacto (documentos públicos), como casos de teste. Roda depois de 84, no mesmo banco.
create table t.t24 (n int primary key, caso text, doc text, pagina text, trecho text);
insert into t.t24 values
  (1, 'semad-licenca-47079', 'parecer_tecnico', 'p. 4', 'Em 07/10/2025, foi formalizado o processo administrativo nº 42166/2025, posteriormente concluído pelo indeferimento do requerimento. Na sequência, em 22/01/2026, foi formalizado o processo administrativo nº 3518/2026, o qual foi posteriormente arquivado.'),
  (2, 'caso-vigia-tribunal-de-contas-fe865ee8c4c03ac7', 'noticia_oficial', 'notícia do tribunal', 'o passivo radioativo da Unidade de Descomissionamento de Caldas (UDC), das Indústrias Nucleares do Brasil (INB). As atividades dessa unidade foram interrompidas em 1995.'),
  (3, 'semad-licenca-47079', 'parecer_tecnico', 'p. 6', 'onde se observou alteração significativa da cobertura vegetal entre os anos de 2012 e 2016, evidenciando a conversão de vegetação nativa em área de pastagem.'),
  (4, 'semad-licenca-47046', 'folha_de_decisao', 'p. 6', 'Considerando que a insuficiência de elementos indispensáveis à instrução de processo, em especial quanto à caracterização da icitiofauna e à avaliação dos impactos da ampliação pretendida, impede a conclusão da análise de viabilidade ambiental do empreendimento.'),
  (5, 'semad-licenca-47069', 'parecer_tecnico', 'p. 15', 'foi aprovada sua ampliação em função do aumento da produção de ROM de mais 420.000 t/ano, somadas as 180.000 t/ano já licenciadas, chegando a 600.000 t/ano.'),
  (6, 'semad-licenca-47015', 'folha_de_decisao', 'p. 1', 'comunica que o pedido de licença ambiental analisado no âmbito do processo administrativo indicado a seguir foi INDEFERIDO.'),
  (7, 'semad-audiencia-1037', 'edital_audiencia_publica', 'edital', 'dentro do prazo de 45 (quarenta e cinco) dias a contar da data desta publicação (18/11/2026).'),
  (8, 'semad-licenca-47015', 'parecer_tecnico', 'p. 3', 'O processo em questão, referente ao empreendimento CSC Serviços de Geologia e Mineração Ltda, foi formalizado via Ecossistemas/Sistema de Licenciamento Ambiental em 22/05/2026, sendo enquadrado em licenciamento ambiental simplificado LAS/RAS sob o número 24918/2026, com finalidade principal de lavra a céu aberto de calcário para a utilização na construção civil da região. O empreendimento está dentro dos limites do imóvel rural “Fazenda Água Santa”, zona rural do município de Presidente Juscelino/MG,'),
  (9, 'semad-licenca-47069', 'parecer_tecnico', 'p. 34', 'O primeiro monitoramento ocorreu em 27/12/2025. Entretanto, até a conclusão do RADA, os resultados ainda não haviam sido consolidados pela consultoria responsável.'),
  (10, 'semad-audiencia-1039', 'relatorio_de_impacto_ambiental', 'p. 42 (estudo de novembro de 2024)', 'considerando a área total de supressão de 29,4002 hectares.'),
  (11, 'semad-licenca-47015', 'parecer_tecnico', 'p. 6', 'No entanto, em vistoria realizada em 14/12/2026, foram identificadas três cavidades e uma reentrância na ADA, além de duas feições espeleológico na AID, em desacordo com os resultados apresentados pela consultoria responsável, que não identificou a ocorrência de cavidades nas áreas avaliadas. Os fatos registrados invalidam o estudo espeleológico apresentado pelo empreendedor.'),
  (12, 'semad-licenca-47069', 'parecer_tecnico', 'p. 41', 'O Plano de Mitigação de Material Particulado deverá ser encaminhado à URA-LM até o dia 31 de janeiro de cada ano, contemplando as ações e os resultados referentes ao ano anterior.'),
  (13, 'semad-audiencia-1043', 'relatorio_de_impacto_ambiental', 'p. 22 (estudo de junho de 2026)', 'Não haverá captação em recursos hídricos, uma vez que a demanda já outorgada para a MML é suficiente para atender o Projeto de Ampliação.'),
  (14, 'semad-audiencia-1042', 'noticia_oficial', 'notícia', 'O retorno das pessoas atingidas ao local ficou condicionado à apresentação, pela empresa, de estudos técnicos detalhados, incluindo um estudo de ruptura hipotética, conhecido como “stack break”, que definirá o perímetro seguro para ocupação humana;'),
  (15, 'semad-licenca-47038', 'parecer_tecnico', 'p. 57', 'verificou-se que a Área Diretamente Afetada (ADA) está inserida na Área de Proteção Ambiental Sul da Região Metropolitana de Belo Horizonte (APA Sul RMBH), unidade de conservação estadual de uso sustentável, bem como na Zona de Amortecimento do Monumento Natural Estadual Pico do Itabirito, unidade de conservação estadual de proteção integral.'),
  (16, 'semad-licenca-47046', 'folha_de_decisao', 'p. 7', 'determino, no uso de minhas atribuições legais, o arquivamento do processo de licenciamento ambiental de ampliação nº 18859/2026'),
  (17, 'semad-audiencia-1039', 'relatorio_de_impacto_ambiental', 'p. 14 (estudo de novembro de 2024)', 'não haverá a necessidade da formação de uma barragem para a contenção de rejeito.'),
  (18, 'semad-audiencia-1043', 'edital_audiencia_publica', 'edital', 'dentro do prazo de 45 (quarenta e cinco) dias a contar da data desta publicação (30/12/2026).'),
  (19, 'semad-audiencia-1037', 'relatorio_de_impacto_ambiental', 'slide 7', 'Volume útil projetado: 1.140.698,37 m³'),
  (20, 'semad-audiencia-1042', 'noticia_oficial', 'notícia', 'O colapso da Pilha de Disposição de Estéreis e Rejeitos (PDER) Satinoco, da Mina Turmalina, ocorreu em 7 de dezembro de 2024 e atingiu a comunidade rural de Casquilho de Cima, causando a evacuação forçada de mais de 300 pessoas, a interdição de mais de 160 residências e danos diretos a 7 edificações, além de impactos à vegetação protegida pela Lei da Mata Atlântica. Os rejeitos percorreram aproximadamente 250 metros até alcançar a comunidade.'),
  (21, 'caso-vigia-tribunal-de-contas-fe865ee8c4c03ac7', 'noticia_oficial', 'notícia do tribunal', 'Ficaram de fora da decisão cerca de 50 famílias ciganas da etnia Calon, residentes nos bairros Jardim Kennedy e Vila Nova, e integrantes do Terreiro de Umbanda Nossa Senhora da Conceição, no bairro São José, em Poços de Caldas.'),
  (22, 'semad-licenca-47069', 'parecer_tecnico', 'p. 35', 'Os resultados indicaram que a maior Velocidade de Vibração de Partícula correspondeu a 93,5% abaixo do limite da ABNT NBR 9653:2018.'),
  (23, 'semad-audiencia-1043', 'edital_audiencia_publica', 'edital', 'torna público que o Empreendimento MML - METAIS MINERACAO LTDA solicitou licenciamento ambiental através do processo nº 68328/2026/___/____ - classe 3, LAC - LAC1 (LP+LI+LO)'),
  (24, 'semad-licenca-47038', 'parecer_tecnico', 'p. 15', 'Na vistoria realizada no dia 27/09/2019, foi constatada pela equipe técnica a supressão irregular, sendo lavrado o segundo o Auto de Infração nº 211582/2019: “Instalar e operar atividade degradadora do meio ambiente, sem a devida licença ambiental. Foi observada a explotação de rocha ornamental (blocos de quartzito) sem regularização ambiental. Auto de Infração foi lavrado com suspensão dessas atividades”.');
-- cada trecho num caso só dele: 't24-7' é o trecho 7
select t.caso('t24-' || n, 'M1_licenciamento', 'classe 3', 'A-02', :'lic') from t.t24;
select t.docl('t24-' || n, doc, case when doc = 'noticia_oficial' then 'https://www.mpmg.mp.br/' else 'https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/' end) from t.t24;
select t.evi('t24-' || n, doc, trecho, pagina) from t.t24;
create view t.p24 as select n, t.pri('t24-' || n) j, (select jsonb_agg(m ->> 'nome') from jsonb_array_elements(t.pri('t24-' || n) -> 'itens') i, jsonb_array_elements(i -> 'motivos') m) motivos from t.t24;
-- B: sinais de apuração sem situação
select t.chk('trecho ' || n || ': sinaliza apuração sem virar dano nem risco', (motivos ? quer and j ->> 'nivel' = nivel and jsonb_array_length(motivos) = 1 and j ->> 'confirmada' = 'false' and j #>> '{itens,0,tipo}' is null and j ->> 'classificados' = '0'), j::text)
  from t.p24 join (values (4, 'lacuna_grave', 'alta'), (11, 'inconsistencia_grave', 'alta'), (21, 'falha_de_procedimento', 'media')) w(k, quer, nivel) on k = n;
select t.chk('trecho 15: sobreposição eleva o monitoramento, sem nível e com zero ponto', (select j ->> 'nivel' is null and j -> 'itens' = '[]' and j #>> '{monitoramento,0,nome}' = 'area_protegida' and j #>> '{monitoramento,0,nivel}' = 'media' from t.p24 where n = 15)
  and t.pts(public.licenciamento_prova_abrir(t.eid('t24-15'))) = 0, (select j::text from t.p24 where n = 15));
select t.chk('trecho 19: volume sozinho não sinaliza por porte', (select j ->> 'nivel' is null and j -> 'sinais_do_caso' = '[]' from t.p24 where n = 19), (select j::text from t.p24 where n = 19));
select t.chk('entre os 24, só 4, 11 e 21 acendem sinal de apuração e só o 15 pede monitoramento', (select array_agg(n order by n) filter (where motivos ?| array['falha_de_procedimento','divergencia_tecnica','lacuna_grave','inconsistencia_grave']) = '{4,11,21}' and array_agg(n order by n) filter (where j -> 'monitoramento' <> '[]') = '{15}'
  and count(*) filter (where j -> 'sinais_do_caso' <> '[]') = 0 from t.p24), (select string_agg(n || ':' || coalesce(motivos::text, '-') || (j -> 'monitoramento')::text, ' ') from t.p24 where motivos is not null or j -> 'monitoramento' <> '[]'));
-- rotina e gravidade: só vira alta com verificação do órgão, efeito grave no próprio trecho e documento oficial
create table t.s85 (n serial, doc text, trecho text, quer text);
insert into t.s85 (doc, trecho, quer) values
  ('parecer_tecnico', 'Há divergência entre o estudo e o cadastro quanto à grafia do nome da fazenda', 'divergencia_tecnica:media'),
  ('parecer_tecnico', 'A medição ficou em desacordo com os resultados do estudo e a empresa corrigiu a tabela', 'divergencia_tecnica:media'),
  ('parecer_tecnico', 'A correção apresentada na vistoria não invalida o estudo', null),
  ('parecer_tecnico', 'Em vistoria, a equipe constatou nascentes omitidas, o que invalida o estudo hídrico', 'inconsistencia_grave:alta'),
  ('noticia_oficial', 'Segundo a nota, a vistoria encontrou falhas que invalidam o estudo', 'divergencia_tecnica:media'),
  ('parecer_tecnico', 'Houve insuficiência de informações, sanada pela empresa no prazo', 'falha_de_procedimento:media'),
  ('folha_de_decisao', 'A insuficiência de informações sobre a fauna impossibilita a análise do pedido', 'lacuna_grave:alta');
select t.caso('s85-' || n, 'M1_licenciamento', 'classe 3', 'A-02', :'lic') from t.s85;
select t.docl('s85-' || n, doc, case when doc = 'noticia_oficial' then 'https://www.mpmg.mp.br/' else 'https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/' end) from t.s85;
select t.evi('s85-' || n, doc, trecho) from t.s85;
create table t.foto85 as select (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select md5(string_agg(s::text, '|' order by id)) from public.event_scores s) sc, (select count(*) from public.api_execucoes) ia;
select t.chk('rotina ou grave: ' || trecho, x is not distinct from quer and t.pri('s85-' || n) ->> 'nivel' is not distinct from split_part(quer, ':', 2), t.pri('s85-' || n)::text) from (select *, (select string_agg((m ->> 'nome') || ':' || (m ->> 'nivel'), ',') from jsonb_array_elements(t.pri('s85-' || n) -> 'itens') i, jsonb_array_elements(i -> 'motivos') m) x from t.s85) q;
select t.evi('t24-19','relatorio_de_impacto_ambiental','A pilha terá alteamento em bancadas, com drenagem interna','slide 9');
select t.chk('porte e construção, sem exposição, ainda não sinalizam', t.pri('t24-19') -> 'sinais_do_caso' = '[]', t.pri('t24-19')::text);
select t.evi('t24-19','relatorio_de_impacto_ambiental','A comunidade mais próxima fica a jusante da estrutura','slide 12');
select t.chk('porte, construção e exposição juntos sinalizam, com os três trechos', (select j ->> 'nivel' = 'media' and j ->> 'confirmada' = 'false' and jsonb_array_length(j #> '{sinais_do_caso,0,trechos}') = 3 from t.pri('t24-19') j), t.pri('t24-19')::text);
select t.evi('t24-22','parecer_tecnico','Há risco de contaminação da nascente que abastece a comunidade','p. 40');
select t.chk('trecho 22: medição favorável de vibração não baixa outro risco', (select j ->> 'nivel' = 'alta' and not j::text like '%93,5%' from t.pri('t24-22') j), t.pri('t24-22')::text);
select t.evi('t24-6','parecer_tecnico','O empreendimento não está inserido em unidade de conservação','p. 2');
select t.chk('sobreposição negada não pede monitoramento', t.pri('t24-6') -> 'monitoramento' = '[]', t.pri('t24-6')::text);
select t.marcar('t24-11','parecer_tecnico',(select trecho from t.t24 where n = 11),'constatado','nao', p_pag => 'p. 6');
select t.chk('o que a pessoa marcou como de outro empreendimento não sinaliza', t.pri('t24-11') ->> 'nivel' is null, t.pri('t24-11')::text);
select t.chk('sinais: a carteira muda e a configuração inválida é recusada', t.recusa('sinais', '[{"nome":"x","rotulo":"x","nivel":"A","efeito":"apuracao","escopo":"trecho","minimo":1,"grupos":[["abc"]]}]') like '%alta, media ou baixa'
  and t.recusa('sinais', '[{"nome":"x","rotulo":"x","nivel":"alta","efeito":"pontos","escopo":"trecho","minimo":1,"grupos":[["abc"]]}]') like '%não dá ponto' and t.recusa('sinais', '[{"nome":"x","rotulo":"x","nivel":"alta","efeito":"apuracao","escopo":"trecho","minimo":2,"grupos":[["abc"]]}]') like '%número de grupos'
  and t.recusa('sinais', '[{"nome":"x","rotulo":"x","nivel":"alta","efeito":"apuracao","escopo":"trecho","minimo":1,"grupos":[["a"]]}]') like '%3 letras%' and t.recusa('sinais', '{}') is not null
  and t.recusa('sinais', '[{"nome":"x","rotulo":"x","nivel":"alta","efeito":"apuracao","escopo":"trecho","minimo":1,"substitui":"y","grupos":[["abc"]]}]') like '%outro sinal de trecho');
select t.chk('os 24 trechos: nenhum evento, nota ou chamada de IA mudou', (select ev = (select md5(string_agg(e::text, '|' order by id)) from public.events e) and sc = (select md5(string_agg(s::text, '|' order by id)) from public.event_scores s) and ia = (select count(*) from public.api_execucoes) from t.foto85));
