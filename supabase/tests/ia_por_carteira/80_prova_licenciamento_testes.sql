-- Nota de licenciamento pela marcação humana. Trechos e processos de documentos públicos da Semad de dezembro/2026.
create function t.caso(p_id text, p_mod text, p_classe text, p_ativ text, p_regra uuid, p_status text default 'em_apuracao') returns uuid language sql as $$
  insert into public.events (id_evento, titulo_fato, tipo_evento, status_editorial, empresa_id, carteira_id, modulo, data_evento, data_publicacao, processo, classe, atividade, regra_evento_id, regra_evento_versao)
  select p_id, p_id, 'licenciamento', p_status::public.status_editorial, '4a8f5089-7662-4b38-a07b-907b76428a88', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa', p_mod::public.modulo_semad, t.hoje() - 5, t.hoje() - 5, p_id, p_classe, p_ativ, r.id, r.versao
    from (select 1) x left join public.regras_evento r on r.id = p_regra returning id $$;
create function t.docl(p_ev text, p_tipo text, p_url text default 'https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/') returns uuid language sql as $$
  insert into public.documentos (event_id, url, hash_documento, tipo, status, empresa_id) select id, p_url || p_ev || p_tipo, md5(p_ev || p_tipo), p_tipo, 'processado', empresa_id from public.events where id_evento = p_ev returning id $$;
create function t.eid(p text) returns uuid language sql as $$ select id from public.events where id_evento = p $$;
create function t.marcar(p_ev text, p_doc text, p_trecho text, p_oc text default 'constatado', p_emp text default 'sim', p_nov boolean default true, p_tipo text default 'ambiental', p_grau text default 'relevante', p_pag text default 'p. 15', p_do text default null) returns jsonb language plpgsql as $$
begin return public.licenciamento_prova_registrar(t.eid(p_ev), (select id from public.documentos where event_id = t.eid(coalesce(p_do, p_ev)) and tipo = p_doc), p_pag, p_trecho, p_oc, p_emp, p_nov, p_tipo, p_grau);
exception when others then return jsonb_build_object('erro', sqlerrm); end $$;
create function t.notas(p_ev text) returns bigint language sql as $$ select count(*) from public.event_scores where event_id = t.eid(p_ev) $$;
create function t.pts(p jsonb) returns numeric language sql as $$ select (p #>> '{nota,pontos}')::numeric $$;

select t.caso('itabirito','M1_licenciamento','classe 3','A-02-06-2 Lavra a céu aberto - rochas ornamentais e de revestimento',:'lic'), t.caso('turmalina','M5_audiencias_eia_rima','classe 5','A-05-04-5',:'aud'),
  t.caso('juscelino','M1_licenciamento','classe 2','A-02-07-0-Lavra a céu aberto - Minerais não metálicos',:'lic'), t.caso('areia','M1_licenciamento','classe 3','A-03-01-8 Extração de areia e cascalho',:'lic'),
  t.caso('sem-regra','M1_licenciamento','classe 3','A-02',null), t.caso('fechado','M1_licenciamento','classe 3','A-02',:'lic','descartado'), t.caso('manual','M1_licenciamento','classe 3','A-02',:'lic');
select t.docl('itabirito','parecer_tecnico'), t.docl('itabirito','certificado_de_licenca'), t.docl('turmalina','edital_audiencia_publica'), t.docl('turmalina','reportagem','https://www.otempo.com.br/'), t.docl('turmalina','noticia_oficial','https://www.mpmg.mp.br/'),
  t.docl('juscelino','parecer_tecnico'), t.docl('areia','parecer_tecnico'), t.docl('sem-regra','parecer_tecnico'), t.docl('fechado','parecer_tecnico'), t.docl('manual','parecer_tecnico');
insert into public.event_scores (event_id, empresa_id, score_relevancia, prioridade, versao_score, vigente) select t.eid('manual'), empresa_id, 77, 'B', 'MANUAL', true from public.events where id = t.eid('manual');
create table t.antes_lic as select (select md5(string_agg(e::text, '|' order by id)) from public.events e) ev, (select count(*) from public.api_execucoes) ia, (select count(*) from public.event_scores) sc;
\set tr '''Na vistoria realizada no dia 27/09/2019, foi constatada pela equipe técnica a supressão irregular'''

select t.sou('00000000-0000-0000-0000-00000000000b');
select t.chk('quem não é master não marca', t.marcar('itabirito','parecer_tecnico',:tr) ->> 'erro' like 'só o master%');
do $$ begin perform public.licenciamento_prova_abrir(t.eid('itabirito')); insert into t.res(nome, ok) values ('quem não é master não abre a tela', false);
exception when insufficient_privilege then perform t.chk('quem não é master não abre a tela', true); end $$;
select t.sou('00000000-0000-0000-0000-00000000000a');

-- rascunho: só prévia
select t.chk('regra em rascunho: a conta aparece e nada é gravado', (select t.pts(j) = 65 and j #>> '{nota,prioridade}' = 'B' and j #>> '{nota,gravada}' = 'false' and j #>> '{nota,motivo}' like 'prévia%' from t.marcar('itabirito','parecer_tecnico',:tr) j) and t.notas('itabirito') = 0);
update public.regras_evento set status_homologacao = 'homologada' where id in (:'lic', :'aud');
select t.chk('homologar não liga a coleta', (select bool_and(not ativo) from public.regras_evento where id in (:'lic', :'aud')));
select t.chk('Itabirito: depois de homologada, aplicar grava', (select j ->> 'gravada' = 'true' from public.licenciamento_nota_aplicar(t.eid('itabirito')) j));
select t.chk('Itabirito: 65, B, final, com a regra e a versão', (select count(*) = 1 and bool_and(score_normalizado = 65 and prioridade = 'B' and estagio = 'final' and versao_score like 'PROVA-licencas-mineracao-semad-v%' and regra_evento_id = :'lic') from public.event_scores where event_id = t.eid('itabirito') and vigente));
select t.chk('aplicar de novo não cria outra nota', (public.licenciamento_nota_aplicar(t.eid('itabirito')) ->> 'gravada')::boolean and t.notas('itabirito') = 1);
select t.chk('marcar o mesmo trecho com espaços diferentes não duplica', t.marcar('itabirito','parecer_tecnico',replace(:tr, 'foi ', E'foi \n ')) ? 'id' and t.notas('itabirito') = 1 and (select count(*) = 1 from public.licenciamento_marcacoes where event_id = t.eid('itabirito')));
-- cada resposta que impede a nota
select t.chk('autorizado para o futuro fica registrado e não pontua', (select t.pts(j) = 0 and j ? 'id' from t.marcar('juscelino','parecer_tecnico','Fica autorizada a supressão de 8,547 hectares','autorizado') j) and t.notas('juscelino') = 0);
select t.chk('só risco não pontua', t.pts(t.marcar('juscelino','parecer_tecnico','Há risco de contaminação do lençol freático','risco')) = 0);
select t.chk('de outro empreendimento não pontua', t.pts(t.marcar('juscelino','parecer_tecnico','A área vizinha teve contaminação confirmada','constatado','nao')) = 0);
select t.chk('empreendimento incerto não pontua', t.pts(t.marcar('juscelino','parecer_tecnico','O deslizamento atingiu casas da região','constatado','nao_sei')) = 0);
select t.chk('fato antigo sem novidade não pontua', t.pts(t.marcar('juscelino','parecer_tecnico','Vegetação suprimida entre 2012 e 2016 na área','constatado','sim',false)) = 0 and t.notas('juscelino') = 0);
-- ajustes e maior grau
select t.chk('Conceição do Pará: grave + classe 5 + pilha = 95, A', (select t.pts(j) = 95 and j #>> '{nota,prioridade}' = 'A' and j #>> '{nota,ajuste}' = '15' from t.marcar('turmalina','noticia_oficial','O colapso da pilha causou a evacuação forçada de mais de 300 pessoas','constatado','sim',true,'social','grave') j));
select t.chk('uma segunda marcação menor não soma nem baixa', t.pts(t.marcar('turmalina','edital_audiencia_publica','Houve assoreamento constatado no curso de água','constatado','sim',true,'ambiental','moderado')) = 95);
select t.chk('areia: o redutor da regra vale (50 - 10)', t.pts(t.marcar('areia','parecer_tecnico','Foi constatado assoreamento do córrego','constatado','sim',true,'ambiental','moderado')) = 40);
-- recusas
select t.chk('reportagem não prova', t.marcar('turmalina','reportagem','O valor de R$ 319 milhões foi aplicado como multa') ->> 'erro' like 'este documento não serve%');
select t.chk('documento de outro caso é recusado', t.marcar('juscelino','certificado_de_licenca',:tr, p_do => 'itabirito') ->> 'erro' like 'o documento não está ligado%');
select t.chk('sem página ou com trecho curto é recusado', t.marcar('juscelino','parecer_tecnico',:tr, p_pag => ' ') ->> 'erro' like 'informe a página%' and t.marcar('juscelino','parecer_tecnico','dano') ->> 'erro' like 'informe a página%');
select t.chk('pergunta sem resposta é recusada', t.marcar('juscelino','parecer_tecnico','Outro trecho literal do parecer', p_nov => null) ->> 'erro' like 'responda as quatro%');
select t.chk('resposta fora da lista é recusada', t.marcar('juscelino','parecer_tecnico','Outro trecho literal do parecer', p_grau => 'gravíssimo') ? 'erro');
select t.chk('caso descartado fica como está', t.marcar('fechado','parecer_tecnico',:tr) ->> 'erro' like 'este caso já tem decisão%');
select t.chk('nota dada por uma pessoa é preservada', (select j #>> '{nota,motivo}' like 'nota dada%' from t.marcar('manual','parecer_tecnico',:tr) j) and t.notas('manual') = 1 and (select vigente from public.event_scores where event_id = t.eid('manual')));
select t.chk('evento sem regra: guarda a marcação, sem nota', (select j #>> '{nota,situacao}' = 'sem_regra' and j ? 'id' from t.marcar('sem-regra','parecer_tecnico',:tr) j) and t.notas('sem-regra') = 0);
-- mudar de ideia e retirar
select t.chk('responder de novo substitui: grave vira moderado', t.pts(t.marcar('itabirito','parecer_tecnico',:tr,'constatado','sim',true,'ambiental','moderado')) = 50);
select t.chk('responder de novo: uma marcação ativa e uma nota vigente', (select count(*) = 1 from public.licenciamento_marcacoes where event_id = t.eid('itabirito') and retirada_em is null)
  and (select count(*) = 2 and count(*) filter (where vigente) = 1 from public.event_scores where event_id = t.eid('itabirito')));
select t.chk('retirar zera a nota e guarda as anteriores', (select (j #>> '{nota,pontos}')::numeric = 0 and j #>> '{nota,gravada}' = 'true' from public.licenciamento_prova_retirar((select id from public.licenciamento_marcacoes where event_id = t.eid('itabirito') and retirada_em is null)) j));
select t.chk('retirar: a nota zero é a vigente e as anteriores ficam', (select count(*) = 3 and count(*) filter (where vigente and score_normalizado = 0 and prioridade = 'D') = 1 from public.event_scores where event_id = t.eid('itabirito')));
select t.chk('a marcação e a evidência retiradas continuam no banco', (select count(*) = 2 from public.licenciamento_marcacoes where event_id = t.eid('itabirito')) and (select bool_and(superseded) from public.evidencias where event_id = t.eid('itabirito') and campo_sustentado = 'impacto_licenciamento'));
select t.chk('a tela lista só o que serve de prova', (select jsonb_array_length(j -> 'documentos') = 2 and jsonb_array_length(j -> 'marcacoes') = 2 from public.licenciamento_prova_abrir(t.eid('turmalina')) j));
select t.chk('tudo ficou na auditoria, com quem fez', (select count(*) filter (where acao = 'licenciamento_nota') >= 4 and count(*) filter (where acao = 'licenciamento_prova_registrar') >= 9 and count(*) filter (where acao = 'licenciamento_prova_retirar') = 1 and bool_and(usuario_id is not null) from public.admin_auditoria where acao like 'licenciamento%'));
select t.chk('evento não muda e nenhuma IA é chamada', (select a.ev = (select md5(string_agg(e::text, '|' order by id)) from public.events e) and a.ia = (select count(*) from public.api_execucoes) from t.antes_lic a));
-- a conta do banco e a do coletor (motor_regras.py) têm de ser a mesma: classe e atividade reais, um grau fixo
select t.chk('mesmo ajuste do motor do coletor em ' || count(*) || ' combinações', bool_and(p.esperado = least(20, (select coalesce(sum((g ->> 'pontos')::numeric), 0) from public.regras_evento r, jsonb_array_elements((r.config_json #> '{pontuacao,gatilhos}') || (r.config_json #> '{pontuacao,redutores}')) g
    where r.id = p.regra and app_private.licenciamento_condicao(g -> 'quando', jsonb_build_object('classe', p.classe, 'atividade', p.atividade))))), string_agg(p::text, ' ; ')) from t.paridade p;
