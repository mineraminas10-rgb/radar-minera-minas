-- Régua V2 da carteira 4: textos novos ligados, versão 1 guardada, dossiê com órgão e data só em M1 e M5.
select t.chk('régua: M1, M5, M6 e M7 com a versão 2 ligada e a 1 guardada', (select count(*) = 4 and bool_and(versao = 2) from public.carteira_ia where vigente and observacao like 'REGUA_LICENCIAMENTO_V2%')
  and (select count(*) = 4 from public.carteira_ia where not vigente and versao = 1 and modulo in ('m1','m5','m6','m7')));
select t.chk('régua: janela de datas igual à da versão 1', not exists (select 1 from public.carteira_ia a join public.carteira_ia b using (carteira_id, modulo) where a.versao = 2 and b.versao = 1 and a.atualidade <> b.atualidade));
select t.chk('régua: elegibilidade não muda', (select bool_and(public.ia_elegibilidade_evento_para_ia(id) #- '{atualidade,config_versao}' = j #- '{atualidade,config_versao}') from t.elig_regua));
select t.chk('dossiê: M1 traz órgão e data do documento', (select public.ia_dossie_evento(id) #>> '{evidencias,0,orgao}' = 'Feam' and public.ia_dossie_evento(id) #>> '{evidencias,0,data_documento}' is not null from public.events where id_evento = 'l-ok'));
select t.chk('dossiê: sem órgão registrado, o campo não aparece', (select not (public.ia_dossie_evento(id) #> '{evidencias,0}' ? 'orgao') from public.events where id_evento = 'l-decisao'));
select t.chk('dossiê: nos demais módulos a saída é idêntica', (select count(*) > 5 and bool_and(public.ia_dossie_evento(e.id) = r.d) from t.elig_regua r join public.events e using (id) where e.modulo::text !~ '^M[15]_'));
select t.chk('régua: os quatro textos separam relevância comprovada de prioridade de apuração', (select count(*) = 4 from public.carteira_ia where vigente and versao = 2
  and position('Relevância potencial.' in prompt ->> 'criterios') > 0 and position('Prioridade de apuração: alta.' in prompt ->> 'criterios') > 0 and position('nunca aumenta a classificação' in prompt ->> 'criterios') > 0));
