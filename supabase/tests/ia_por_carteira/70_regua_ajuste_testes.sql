-- Ajuste da régua V2 (20270118): só o texto muda, e a V2 fica guardada.
select t.chk('ajuste: quatro módulos na versão 3 e a V2 guardada intacta', (select count(*) = 4 and bool_and(versao = 3) from public.carteira_ia where vigente and observacao like 'REGUA_LICENCIAMENTO_V2_1%')
  and (select count(*) = 4 from public.carteira_ia c join t.v2 v using (id) where not c.vigente and c.versao = 2 and c.prompt = v.prompt and c.modulo in ('m1','m5','m6','m7')));
select t.chk('ajuste: cada instrução nova entra uma vez por módulo', (select bool_and(
  (length(prompt ->> 'criterios') - length(replace(prompt ->> 'criterios', 'Use "alta" somente quando', ''))) = length('Use "alta" somente quando')
  and position('não use impacto_social' in prompt ->> 'criterios') > 0 and position('RADA, PTS, MP₁₀, ROM' in prompt ->> 'abordagem') > 0
  and position('Não atribua à empresa o ato do órgão' in prompt ->> 'abordagem') > 0 and position('abra pelo que motivou a decisão' in prompt ->> 'abordagem') > 0)
  from public.carteira_ia where vigente and observacao like 'REGUA_LICENCIAMENTO_V2_1%'));
select t.chk('ajuste: orientação e janela de datas iguais às da V2', (select count(*) = 4 and bool_and(c.atualidade = v.atualidade and c.prompt ->> 'orientacao' = v.prompt ->> 'orientacao') from public.carteira_ia c join t.v2 v on v.carteira_id = c.carteira_id and v.modulo = c.modulo and v.vigente where c.vigente and c.versao = 3));
