-- PREPARADA, NÃO APLICADA. Régua V2 da carteira 4 (Licenciamento e água): textos novos de M1, M5, M6 e M7 e nome do órgão no dossiê de M1 e M5.
-- Não altera evento, nota, prioridade, resposta de IA já guardada nem elegibilidade. Versões anteriores ficam na tabela. Reverter: 20270117_regua_licenciamento_v2_rollback.sql
begin;
-- O dossiê passa a dizer quem emitiu cada documento e quando (só M1 e M5; nos demais módulos a saída é idêntica).
create or replace function public.ia_dossie_evento(p_event_id uuid, p_max_evidencias int default 12) returns jsonb
language plpgsql security definer set search_path = public, pg_catalog as $$
declare ev record; ev_json jsonb;
begin
  select id, empresa_id, carteira_id, execucao_criacao_id, modulo::text as modulo, id_evento, tipo_evento, titulo_fato, resumo_factual,
         empresa, cnpj, municipio, atividade, decisao, processo, data_evento, data_publicacao, url_oficial, estrutura, instrumento,
         empreendimento, status_editorial::text as status_editorial, revisao_humana
    into ev from public.events where id = p_event_id;
  if not found then return null; end if;
  select coalesce(jsonb_agg(jsonb_build_object('n', r.rn, 'campo', r.campo_sustentado, 'tipo', r.tipo, 'trecho', r.trecho, 'pagina_secao', r.pagina_secao)
           || case when ev.modulo in ('M1_licenciamento', 'M5_audiencias_eia_rima') then jsonb_strip_nulls(jsonb_build_object('orgao', r.orgao, 'data_documento', r.data_documento)) else '{}'::jsonb end order by r.rn), '[]'::jsonb)
    into ev_json
  from (
    select row_number() over (order by d.prio, d.created_at, d.id) as rn, d.campo_sustentado, d.tipo, left(d.trecho_literal, 700) as trecho, d.pagina_secao, d.orgao, d.data_documento
    from (
      select distinct on (v.campo_sustentado, v.trecho_literal) v.id, v.created_at, v.campo_sustentado, v.tipo_afirmacao::text as tipo,
             v.trecho_literal, v.pagina_secao, doc.orgao, doc.data_documento,
             case when v.campo_sustentado in ('verbo_decisorio_literal', 'evento_tipo', 'descricao_tipo_evento') then 0 else 1 end as prio
      from public.evidencias v left join public.documentos doc on doc.id = v.documento_id
      where v.event_id = p_event_id and not coalesce(v.superseded, false) and v.trecho_literal is not null and length(trim(v.trecho_literal)) > 0
      order by v.campo_sustentado, v.trecho_literal, v.created_at
    ) d
    order by d.prio, d.created_at, d.id
    limit greatest(1, least(coalesce(p_max_evidencias, 12), 20))
  ) r;
  return jsonb_build_object(
    'event_id', ev.id, 'empresa_id', ev.empresa_id, 'carteira_id', ev.carteira_id, 'execucao_criacao_id', ev.execucao_criacao_id,
    'modulo', ev.modulo, 'id_evento', ev.id_evento,
    'evento', jsonb_build_object(
      'tipo_evento', ev.tipo_evento, 'titulo_fato', ev.titulo_fato, 'resumo_factual', ev.resumo_factual, 'empresa', ev.empresa, 'cnpj', ev.cnpj,
      'municipio', ev.municipio, 'atividade', ev.atividade, 'decisao', ev.decisao, 'processo', ev.processo, 'data_evento', ev.data_evento,
      'data_publicacao', ev.data_publicacao, 'url_oficial', ev.url_oficial, 'estrutura', ev.estrutura, 'instrumento', ev.instrumento,
      'empreendimento', ev.empreendimento),
    'evidencias', ev_json);
end $$;

create temp table _regua (modulo text primary key, orientacao text, abordagem text) on commit drop;
insert into _regua values
  ('m1', $t$Avalie o fato a partir do parecer técnico e da decisão do próprio processo de licenciamento. Distinga o que a empresa pediu, o que o órgão constatou, o que o parecer recomendou e o que foi decidido. Procure no parecer o que foi achado em campo, o que contradiz o estudo da empresa, o que já foi feito sem autorização, o que ainda será retirado ou alterado, as espécies ameaçadas, as áreas protegidas, as multas anteriores e o efeito delas na licença. Licença concedida não comprova início nem retomada de operação; licença negada não comprova dano. Autuação, multa, suspensão, vistoria e embargo só entram quando o documento os registra, com data.$t$, $t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. O título traz o fato mais forte do dossiê, com empresa ou município. Em rascunho_pre_release redija de 110 a 150 palavras, em até 1.100 caracteres.
Antes de escrever, leia todas as evidências e escolha os fatos materiais: o que foi encontrado, retirado, destruído, multado, suspenso, exigido ou pago; quantas pessoas, que área, que espécie, que volume, que valor.
A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato. Exemplo do tipo de abertura: vistoria encontrou algo que o estudo da empresa negava. Depois diga o que foi decidido, por quem e quando, e o motivo registrado.
Leve ao rascunho pelo menos três fatos materiais, quando houver, com o número e a unidade como estão na evidência. Fato material que ficar fora do rascunho entra em contexto_documental, com citação.
Explique o que o fato significa na prática para quem mora perto, trabalha ou depende do lugar, só com o que o dossiê sustenta. Inclua o porte da operação em uma frase. Diga a data de cada fato; se o fato for antigo, diga o ano na mesma frase.
Nomeie quem fez cada constatação, pelo nome do órgão ou da empresa que aparece na evidência. Constatação de órgão, afirmação da empresa e relato de morador nunca se misturam.
Escreva para quem não conhece licenciamento. Não use no rascunho siglas técnicas sem explicar (ADA, AID, APP, LAS, LAC, PDER, RAS), nem "áreas antropizadas", "feições espeleológicas", "o órgão" sem nome ou a palavra "dossiê".
Feche com o que falta saber e de quem, em uma frase. Se não houver fato material comprovável, use null e explique a lacuna; não crie matéria só para abastecer o estoque.$t$),
  ('m5', $t$Avalie o fato a partir do edital, da página oficial da consulta e dos estudos e registros do dossiê. O que está confirmado é a abertura do prazo para pedir audiência pública de um projeto em licenciamento, e não a realização da audiência, a concessão da licença ou o início da obra. O prazo aberto é a oportunidade; o assunto é o projeto e quem ele alcança. A data-limite só vale se estiver escrita no documento. Pedido de audiência cancelado não é pedido em andamento. Quando o edital não nomear a estrutura, diga isso e não a nomeie no título nem no subtítulo como certa: o estudo ou o episódio de outra estrutura entra como provável ligação a apurar. Episódio anterior grave da mesma empresa no mesmo município é contexto obrigatório, com data, números e a ressalva de que o vínculo com este processo não está confirmado.$t$, $t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. O título traz o fato mais forte do dossiê, com empresa ou município. Em rascunho_pre_release redija de 110 a 150 palavras, em até 1.100 caracteres.
Antes de escrever, leia todas as evidências e escolha os fatos materiais: o que foi encontrado, retirado, destruído, multado, suspenso, exigido ou pago; quantas pessoas, que área, que espécie, que volume, que valor.
A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato. Abra pelo que o projeto muda no lugar ou pelo que já aconteceu ali, e ligue em seguida ao prazo aberto, com a data-limite. Não diga que haverá audiência, que há risco ou que a comunidade não foi ouvida sem evidência.
Leve ao rascunho pelo menos três fatos materiais, quando houver, com o número e a unidade como estão na evidência. Fato material que ficar fora do rascunho entra em contexto_documental, com citação.
Explique o que o fato significa na prática para quem mora perto, trabalha ou depende do lugar, só com o que o dossiê sustenta. Inclua o porte da operação em uma frase. Diga a data de cada fato; se o fato for antigo, diga o ano na mesma frase.
Nomeie quem fez cada constatação, pelo nome do órgão ou da empresa que aparece na evidência. Constatação de órgão, afirmação da empresa e relato de morador nunca se misturam.
Escreva para quem não conhece licenciamento. Não use no rascunho siglas técnicas sem explicar (ADA, AID, APP, LAS, LAC, PDER, RAS), nem "áreas antropizadas", "feições espeleológicas", "o órgão" sem nome ou a palavra "dossiê".
Feche com o que falta saber e de quem, em uma frase. Se não houver fato material comprovável, use null e explique a lacuna; não crie matéria só para abastecer o estoque.$t$),
  ('m6', $t$Avalie o ato de outorga pela água envolvida: quanto, de onde, para quê, por quanto tempo e quem mais depende dela, quando documentado. Separe os impactos documentados do vínculo minerário, que pode não estar provado; se não estiver, diga isso em lacunas. Outorga concedida não comprova captação em curso, e indeferimento não comprova uso irregular.$t$, $t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. O título traz o fato mais forte do dossiê, com empresa ou município. Em rascunho_pre_release redija de 110 a 150 palavras, em até 1.100 caracteres.
Antes de escrever, leia todas as evidências e escolha os fatos materiais: o que foi encontrado, retirado, destruído, multado, suspenso, exigido ou pago; quantas pessoas, que área, que espécie, que volume, que valor.
A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato. Abra pela quantidade de água, pelo manancial ou pelo motivo da decisão, quando documentados.
Leve ao rascunho pelo menos três fatos materiais, quando houver, com o número e a unidade como estão na evidência. Fato material que ficar fora do rascunho entra em contexto_documental, com citação.
Explique o que o fato significa na prática para quem mora perto, trabalha ou depende do lugar, só com o que o dossiê sustenta. Inclua o porte da operação em uma frase. Diga a data de cada fato; se o fato for antigo, diga o ano na mesma frase.
Nomeie quem fez cada constatação, pelo nome do órgão ou da empresa que aparece na evidência. Constatação de órgão, afirmação da empresa e relato de morador nunca se misturam.
Escreva para quem não conhece licenciamento. Não use no rascunho siglas técnicas sem explicar (ADA, AID, APP, LAS, LAC, PDER, RAS), nem "áreas antropizadas", "feições espeleológicas", "o órgão" sem nome ou a palavra "dossiê".
Feche com o que falta saber e de quem, em uma frase. Se for apenas ato de rotina, redija um alerta factual curto, sem inflar relevância nem recomendar publicação. Use null somente se nenhum fato puder ser afirmado com segurança.$t$),
  ('m7', $t$Avalie o fato minerário a partir dos documentos do item da CMI/Copam. Distinga agenda, parecer técnico, voto, deliberação, licença emitida e cumprimento de condicionantes. Uma recomendação do órgão técnico não é decisão do colegiado. Uma decisão sobre outro item ou reunião não comprova o resultado deste processo. Distinga proximidade, sobreposição territorial e impacto comprovado.$t$, $t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. O título traz o fato mais forte do dossiê, com empresa ou município. Em rascunho_pre_release redija de 110 a 150 palavras, em até 1.100 caracteres.
Antes de escrever, leia todas as evidências e escolha os fatos materiais: o que foi encontrado, retirado, destruído, multado, suspenso, exigido ou pago; quantas pessoas, que área, que espécie, que volume, que valor.
A primeira frase é o fato material mais forte, e não o edital, o processo ou o ato. Se o parecer for o fato confirmado, atribua a recomendação ao órgão e declare que a decisão ainda não foi confirmada. Se houver deliberação comprovada, identifique o ato e a etapa.
Leve ao rascunho pelo menos três fatos materiais, quando houver, com o número e a unidade como estão na evidência. Fato material que ficar fora do rascunho entra em contexto_documental, com citação.
Explique o que o fato significa na prática para quem mora perto, trabalha ou depende do lugar, só com o que o dossiê sustenta. Inclua o porte da operação em uma frase. Diga a data de cada fato; se o fato for antigo, diga o ano na mesma frase.
Nomeie quem fez cada constatação, pelo nome do órgão ou da empresa que aparece na evidência. Constatação de órgão, afirmação da empresa e relato de morador nunca se misturam.
Escreva para quem não conhece licenciamento. Não use no rascunho siglas técnicas sem explicar (ADA, AID, APP, LAS, LAC, PDER, RAS), nem "áreas antropizadas", "feições espeleológicas", "o órgão" sem nome ou a palavra "dossiê".
Feche com o que falta saber e de quem, em uma frase. Se não houver fato material comprovável, use null e explique a lacuna; não crie matéria só para abastecer o estoque. Pauta isolada, item de ata sem identificação e mero registro administrativo não geram pré-release.$t$);
do $do$
declare r record; v public.carteira_ia; v_cart uuid := '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid; v_obs text := 'REGUA_LICENCIAMENTO_V2 — relevância comprovada, potencial ou indeterminada';
begin
  for r in select * from _regua loop
    if exists (select 1 from public.carteira_ia where carteira_id = v_cart and modulo = r.modulo and vigente and observacao = v_obs) then continue; end if;
    select * into v from public.carteira_ia where carteira_id = v_cart and modulo = r.modulo and vigente;
    if not found then raise exception 'sem versão vigente de % na carteira 4', r.modulo; end if;
    if v.versao <> 1 then raise exception 'a versão vigente de % é a %, e não a 1: revise antes de aplicar', r.modulo, v.versao; end if;
    update public.carteira_ia set vigente = false where carteira_id = v_cart and modulo = r.modulo and vigente;
    if exists (select 1 from public.carteira_ia where carteira_id = v_cart and modulo = r.modulo and observacao = v_obs) then
      update public.carteira_ia set vigente = true where carteira_id = v_cart and modulo = r.modulo and observacao = v_obs;
    else
      insert into public.carteira_ia (empresa_id, carteira_id, modulo, versao, atualidade, prompt, observacao)
      values (v.empresa_id, v_cart, r.modulo, (select max(versao) + 1 from public.carteira_ia where carteira_id = v_cart and modulo = r.modulo), v.atualidade,
        jsonb_build_object('orientacao', r.orientacao, 'abordagem', r.abordagem, 'criterios', $t$Relevância. Abra gatilho_pontuavel.justificativa com uma destas quatro expressões, seguida de ponto, e depois explique o motivo em linguagem comum:
"Relevância comprovada." quando um órgão público, uma decisão, um laudo, uma vistoria ou a própria empresa registra achado, dano, risco, descumprimento ou consequência concreta ligada a este caso. Classifique em BAIXA, MEDIA, ALTA ou CRITICO pela gravidade e pelo alcance registrados.
"Relevância potencial." quando há fato concreto (projeto, área, volume, supressão prevista, espécie ameaçada, comunidade próxima, episódio anterior na mesma empresa ou no mesmo lugar) que justifica apurar, mas a consequência ou o vínculo com este processo ainda não está documentado. Classifique em BAIXA ou MEDIA e diga o que falta para passar a comprovada.
"Relevância indeterminada." somente quando o dossiê não traz nenhum fato material que permita dizer o que está em jogo. Use NAO_AVALIAVEL e a categoria indeterminado.
"Sem relevância material." quando o ato foi lido e é rotina sem achado, dano, risco ou consequência. Use ROTINA e a categoria ato_administrativo_rotineiro ou nenhum.
Informação complementar que falta (resposta da empresa, recurso, condicionantes, situação atual) não torna o fato não avaliável: classifique o que está documentado e leve a falta para lacunas.
Para a relevância, considere só o que está comprovado: a causa registrada; as consequências ambientais, sociais e econômicas; quantas pessoas, que área ou que serviço foram alcançados; a atualidade, isto é, o que é novo e de quando é; e o porte da operação, que só aumenta ou reduz o alcance. Natureza do ato, classe do licenciamento e fama da empresa não criam relevância.
Prioridade de apuração. É outra decisão: diz o que a redação deve investigar primeiro, e não o que já está provado. Abra avaliacao_editorial.texto com "Prioridade de apuração: alta.", "Prioridade de apuração: média." ou "Prioridade de apuração: baixa." e explique o motivo por quatro critérios: a magnitude do risco se ele se confirmar; o alcance potencial em pessoas, água, área ou serviço; a urgência, como prazo aberto, obra prestes a começar ou dano que não se desfaz; e a oportunidade jornalística, como contradição entre documentos, repetição de infração ou decisão que muda a vida de alguém. Diga por que o leitor se importaria e o que confirmar primeiro.
A prioridade de apuração pode ser alta com relevância potencial ou indeterminada, e baixa com relevância comprovada. Ela nunca aumenta a classificação do gatilho nem serve de prova: trate o risco como possibilidade e aponte o fato do dossiê que o torna plausível; sem esse fato, não o mencione. Ela também não é score, nota nem a prioridade editorial da fila, que continuam proibidos aqui. Não a mencione no rascunho.
Categorias permitidas: contaminacao, dano_ambiental, impacto_social, impacto_cultural, area_protegida, risco_estrutural, interrupcao_servico_essencial, perda_direito_minerario, outorga_agua, ato_administrativo_rotineiro, nenhum ou indeterminado. Cite as evidências numeradas que sustentam a classificação.
Lacunas: escreva cada uma como tarefa de apuração, no formato "Apurar com [quem]: [o quê]". Não registre como lacuna o que uma evidência já informa.
Não deduza impacto, responsabilidade, causa ou irregularidade. Não calcule valores nem prazos. Não atribua score ou prioridade e não promova o status. O texto é sempre um rascunho sujeito a revisão humana.$t$), v_obs);
    end if;
  end loop;
end $do$;
commit;
