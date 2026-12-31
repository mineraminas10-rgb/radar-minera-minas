-- Cinco situações do impacto (20270134). Roda depois de 81_prova_sugerida_testes.sql, no mesmo banco.
select t.chk('leitura: ' || w.txt, t.ler(w.doc, w.txt) = w.quer, t.ler(w.doc, w.txt)) from (values
  ('noticia_oficial','Moradores alegam contaminação do córrego pela mina','alegacao'), ('oficio','Segundo a denúncia, o assoreamento atingiu a nascente','alegacao/ambiental'),
  ('parecer_tecnico','A empresa informou a recuperação da área degradada','alegacao'), ('parecer_tecnico','A denúncia procede: foi constatada a contaminação do córrego, como alegado','sinais_em_conflito/ambiental'),
  ('parecer_tecnico','A alegação foi analisada pela equipe','sem_sinal')) w(doc, txt, quer);
select t.chk('a tela recebe as cinco situações aceitas', public.licenciamento_prova_abrir(t.eid('sugestao')) -> 'situacoes' = '["constatado","risco","previsao","autorizado","alegacao"]');
select t.caso('cinco','M1_licenciamento','classe 3','A-02',:'lic'); select t.docl('cinco','parecer_tecnico');
create table t.m82 (s text, j jsonb);
insert into t.m82 select s, t.marcar('cinco','parecer_tecnico','Trecho literal suficiente sobre ' || s, s) from unnest(array['risco','previsao','autorizado','alegacao']) s;
select t.chk('as quatro situações sem dano ocorrido ficam registradas com o próprio nome e a régua segue sem pontuar', (select bool_and(j ? 'id' and t.pts(j) = 0) from t.m82) and t.notas('cinco') = 0
  and (select count(distinct ocorrencia) = 4 from public.licenciamento_marcacoes where event_id = t.eid('cinco') and retirada_em is null), (select string_agg(j::text, ' ') from t.m82));
insert into t.m82 select 'constatado', t.marcar('cinco','parecer_tecnico','Foi constatada a supressão irregular na área','constatado');
select t.chk('impacto ocorrido pontua igual a antes', (select t.pts(j) = 65 from t.m82 where s = 'constatado'), (select j::text from t.m82 where s = 'constatado'));
select t.chk('situação fora da lista continua recusada', t.marcar('cinco','parecer_tecnico','Trecho literal suficiente para o teste','boato') ? 'erro');
