-- PREPARADA, NÃO APLICADA. Ajuste da régua V2 da carteira 4 (M1, M5, M6 e M7): só textos de instrução, a partir da versão vigente.
-- Não altera evento, nota, resposta de IA já guardada nem elegibilidade. Reverter: 20270118_regua_licenciamento_v2_1_rollback.sql
begin;
do $do$
declare v public.carteira_ia; m text; p jsonb; c text; a text; v_cart uuid := '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid;
  v2 text := 'REGUA_LICENCIAMENTO_V2 — relevância comprovada, potencial ou indeterminada';
  v21 text := 'REGUA_LICENCIAMENTO_V2_1 — prioridade alta exige urgência ou dano grave documentado';
  -- âncoras: trechos da V2 que precisam existir uma única vez
  c1 text := 'Diga por que o leitor se importaria e o que confirmar primeiro.';
  c2 text := 'Cite as evidências numeradas que sustentam a classificação.';
  a1 text := 'A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato.';
  a2 text := 'O título traz o fato mais forte do dossiê, com empresa ou município.';
  a3 text := '(ADA, AID, APP, LAS, LAC, PDER, RAS)';
begin
  foreach m in array array['m1','m5','m6','m7'] loop
    if exists (select 1 from public.carteira_ia where carteira_id = v_cart and modulo = m and vigente and observacao = v21) then continue; end if;
    select * into v from public.carteira_ia where carteira_id = v_cart and modulo = m and vigente;
    if not found or v.observacao is distinct from v2 then raise exception 'a versão vigente de % não é a régua V2: revise antes de aplicar', m; end if;
    c := v.prompt ->> 'criterios'; a := v.prompt ->> 'abordagem';
    if position(c1 in c) = 0 or position(c2 in c) = 0 or position(a1 in a) = 0 or position(a2 in a) = 0 or position(a3 in a) = 0 then raise exception 'o texto vigente de % mudou: revise antes de aplicar', m; end if;
    c := replace(c, c1, c1 || $t$
Use "alta" somente quando uma evidência mostrar urgência (prazo aberto, obra prestes a começar, dano em curso ou que não se desfaz) ou dano ou risco grave já registrado. Sem isso, use "média" ou "baixa", mesmo que haja contradição entre documentos ou espécie ameaçada. Pedido arquivado ou negado, sem prazo aberto nem dano registrado, não é "alta". Se você escrever que a urgência não está demonstrada, a prioridade não pode ser "alta" só pela oportunidade jornalística.$t$);
    c := replace(c, c2, c2 || $t$ Escolha só categorias que a justificativa sustenta: não use impacto_social se você disser que não há impacto social documentado. Resultado de modelagem ou previsão é "Relevância potencial.", e não medição nem dano comprovado. Nota de índice oficial só pode ser citada em fato_confirmado, contexto_documental ou no rascunho, com as palavras da evidência. Não use a palavra "dossiê" em nenhuma seção.$t$);
    a := replace(a, a1, a1 || $t$ Isso vale também para pedido arquivado ou negado: abra pelo que motivou a decisão.$t$);
    a := replace(a, a2, a2 || $t$ Não atribua à empresa o ato do órgão: quem abre prazo ou consulta é o órgão ambiental.$t$);
    a := replace(a, a3, '(ADA, AID, APP, LAS, LAC, PDER, RAS, RADA, PTS, MP₁₀, ROM)');
    p := v.prompt || jsonb_build_object('criterios', c, 'abordagem', a);
    update public.carteira_ia set vigente = false where id = v.id;
    if exists (select 1 from public.carteira_ia where carteira_id = v_cart and modulo = m and observacao = v21) then
      update public.carteira_ia set vigente = true where carteira_id = v_cart and modulo = m and observacao = v21;
    else
      insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt, observacao)
      values (v.empresa_id, v_cart, m, (select max(versao) + 1 from public.carteira_ia where carteira_id = v_cart and modulo = m), v.atualidade, p, v21);
    end if;
  end loop;
end $do$;
commit;
