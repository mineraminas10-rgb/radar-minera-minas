-- IA assistida para licenciamento (M1) e audiências públicas (M5), só por seleção humana e com prova documental do processo.
-- Recria ia_elegibilidade_evento_para_ia (a de 20270105 com um bloco a mais) e cadastra o texto da carteira "Licenciamento e água".
-- Não altera eventos, notas ou status, não liga regra de coleta e não chama IA. M6, M7, M8 e M9A continuam como estavam.
-- Volta: 20270116_ia_licenciamento_rollback.sql
begin;
create or replace function public.ia_elegibilidade_evento_para_ia(p_event_id uuid)
returns jsonb language plpgsql stable security definer set search_path to 'public', 'pg_catalog' as $f$
declare v jsonb; f jsonb; c record; a jsonb; v_flag text; e record;
begin
  v := public.ia_elegibilidade_evento_base(p_event_id);
  if v is null or coalesce(v ->> 'encontrado', 'false') <> 'true' then return v; end if;
  f := coalesce(v -> 'flags', '{}'::jsonb);
  if v ->> 'modulo' not in ('M1_licenciamento', 'M5_audiencias_eia_rima', 'M6_outorgas', 'M7_copam_cmi', 'M8_acidentes_ambientais', 'M9A_anm_movimentacoes') then return v; end if;
  if v ->> 'modulo' = 'M7_copam_cmi' then
    select id, empresa_id, carteira_id, pre_release, status_editorial::text as status_editorial
      into e from public.events where id = p_event_id;
    -- Nunca reabrir matéria concluída, descartada ou de outra carteira.
    if not found or e.status_editorial not in ('novo','em_apuracao') then return v; end if;
    f := f - 'fora_de_escopo'; -- apenas a exclusão genérica de módulo da função-base
    if nullif(btrim(e.pre_release),'') is not null or coalesce(v ->> 'ia_sucesso_previo','false') = 'true' then
      f := f || '{"enriquecimento_ja_concluido":true}'::jsonb;
    end if;
    if exists (select 1 from public.api_execucoes x where x.event_id=e.id and x.empresa_id=e.empresa_id and x.operacao='analise_editorial' and x.status in ('pendente','sucesso','erro')) then
      f := f || '{"registro_identico":true}'::jsonb;
    end if;
    -- Uma agenda, a existência de um arquivo e uma decisão de outra reunião NÃO são prova do item.
    -- O extrator/revisor deve registrar a evidência específica com página e trecho original.
    if not exists (
      select 1 from public.evidencias ev join public.documentos d on d.id=ev.documento_id
       where ev.event_id=e.id and d.event_id=e.id and ev.empresa_id=e.empresa_id and d.empresa_id=e.empresa_id
         and not coalesce(ev.superseded,false) and not coalesce(d.superseded,false)
         and d.url like 'https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/%'
         and d.data_documento <= (now() at time zone 'America/Sao_Paulo')::date
         and nullif(btrim(ev.trecho_literal),'') is not null and nullif(btrim(ev.pagina_secao),'') is not null
         and ((ev.campo_sustentado='parecer_item_material' and d.tipo='documento_item_pauta')
           or (ev.campo_sustentado='decisao_item_copam' and d.tipo in ('documento_item_pauta','decisao_copam')))
    ) then
      f := f || '{"bloqueado_por_falta_de_documento":true}'::jsonb;
    end if;
    v := v || jsonb_build_object('regra_pre_ia','PRE_IA_M7_DOCUMENTO_ITEM_V1');
  end if;
  if v ->> 'modulo' in ('M1_licenciamento', 'M5_audiencias_eia_rima') then
    select id, empresa_id, carteira_id, pre_release, status_editorial::text as status_editorial into e
      from public.events where id = p_event_id;
    if not found or e.status_editorial not in ('novo','em_apuracao') then return v; end if;
    f := f - 'fora_de_escopo';  -- apenas a exclusão genérica de módulo da função-base
    if nullif(btrim(e.pre_release),'') is not null or coalesce(v ->> 'ia_sucesso_previo','false') = 'true' then
      f := f || '{"enriquecimento_ja_concluido":true}'::jsonb;
    end if;
    if exists (select 1 from public.api_execucoes x where x.event_id=e.id and x.empresa_id=e.empresa_id
               and x.operacao='analise_editorial' and x.status in ('pendente','sucesso','erro')) then
      f := f || '{"registro_identico":true}'::jsonb;
    end if;
    -- Linha de listagem não é prova: exige o parecer, a decisão ou o edital do próprio processo, com página e trecho original.
    if not exists (
      select 1 from public.evidencias ev join public.documentos d on d.id=ev.documento_id
       where ev.event_id=e.id and d.event_id=e.id and ev.empresa_id=e.empresa_id and d.empresa_id=e.empresa_id
         and not coalesce(ev.superseded,false) and not coalesce(d.superseded,false)
         and d.url like 'https://sistemas.meioambiente.mg.gov.br/licenciamento/%'
         and d.data_documento <= (now() at time zone 'America/Sao_Paulo')::date
         and nullif(btrim(ev.trecho_literal),'') is not null and nullif(btrim(ev.pagina_secao),'') is not null
         and ((v ->> 'modulo' = 'M1_licenciamento' and ev.campo_sustentado in ('parecer_licenca_ambiental','decisao_licenca_ambiental'))
           or (v ->> 'modulo' = 'M5_audiencias_eia_rima' and ev.campo_sustentado = 'edital_audiencia_publica'))
    ) then
      f := f || '{"bloqueado_por_falta_de_documento":true}'::jsonb;
    end if;
    v := v || jsonb_build_object('regra_pre_ia', 'PRE_IA_LICENCIAMENTO_DOCUMENTO_V1');
  end if;
  select versao, atualidade into c from public.carteira_ia
   where carteira_id = (v ->> 'carteira_id')::uuid and modulo = lower(split_part(v ->> 'modulo', '_', 1)) and vigente;
  if not found then
    a := jsonb_build_object('classe', 'sem_configuracao'); v_flag := 'atualidade_sem_configuracao';
  else
    a := app_private.evento_atualidade(p_event_id, c.atualidade, (now() at time zone 'America/Sao_Paulo')::date) || jsonb_build_object('config_versao', c.versao);
    v_flag := case when a ->> 'classe' = 'sem_data' then 'sem_data_do_fato'
                   when c.atualidade -> 'classes' ? (a ->> 'classe') then null
                   when a ->> 'classe' = 'historico' then 'fato_historico'
                   else 'classe_fora_da_carteira' end;
  end if;
  if v_flag is not null then f := f || jsonb_build_object(v_flag, true); end if;
  return v || jsonb_build_object('flags', f, 'elegivel', f = '{}'::jsonb, 'atualidade', a);
end $f$;
revoke all on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) from public, anon, authenticated;
grant execute on function public.ia_elegibilidade_evento_base(uuid), public.ia_elegibilidade_evento_para_ia(uuid) to service_role;


-- O prazo para pedir audiência é de 45 dias: por isso o M5 aceita fato de até 45 dias; o M1 segue os 30 dias da carteira.
insert into public.carteira_ia (empresa_id,carteira_id,modulo,versao,atualidade,prompt,observacao)
select c.empresa_id,c.id,'m1',1,
  '{"dias_fato_novo":30,"dias_desdobramento":60,"dias_mesmo_fato":7,"marcos":[],"classes":["fato_novo","desdobramento"]}'::jsonb,
  jsonb_build_object(
    'orientacao',$t$Avalie o fato a partir do parecer técnico e da decisão do próprio processo de licenciamento. Distinga o que o empreendedor pediu, o que o órgão constatou, o que o parecer recomendou e o que foi decidido. Licença concedida não comprova início nem retomada de operação; licença negada não comprova dano. Autuação, multa, suspensão, vistoria e embargo só entram quando o documento os registra, com número e data. Identifique o que veio da empresa e o que foi verificado pelo órgão.$t$,
    'abordagem',$t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. Em rascunho_pre_release redija 100 a 140 palavras que comecem pelo achado concreto do parecer ou da vistoria, e não pelo ato administrativo: o que foi encontrado, onde, com que consequência para a decisão. Traga empresa, município, processo, data da decisão, quantidades com unidade e o motivo registrado. Atribua cada constatação a quem a fez. Diga o que ainda não se sabe da versão da empresa. Se não houver fato material comprovável, use null e explique a lacuna; não crie matéria só para abastecer o estoque.$t$,
    'criterios',$t$A relevância depende da causa, do contexto, das consequências ambientais, sociais e econômicas verificadas e da abrangência; o porte é só modulador. Não pontue pela natureza do ato, pela classe ou pela notoriedade da empresa. Use CRITICO, ALTA, MEDIA ou BAIXA somente com evidência concreta de impacto, dano ou risco; ROTINA quando se tratar de ato sem impacto relevante documentado; NAO_AVALIAVEL quando faltarem evidências. Categorias permitidas: contaminacao, dano_ambiental, impacto_social, impacto_cultural, area_protegida, risco_estrutural, interrupcao_servico_essencial, perda_direito_minerario, outorga_agua, ato_administrativo_rotineiro, nenhum ou indeterminado. ROTINA usa ato_administrativo_rotineiro ou nenhum; NAO_AVALIAVEL usa indeterminado. Cite evidências numeradas. Não deduza impacto, responsabilidade, causa ou irregularidade, não calcule valores nem prazos, não atribua score ou prioridade e não promova o status. O texto é sempre um rascunho sujeito a revisão humana.$t$),
  'LICENCIAMENTO_DOCUMENTO_V1 — homologação assistida'
from public.carteiras c where c.id='3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and c.empresa_id='4a8f5089-7662-4b38-a07b-907b76428a88'::uuid
and not exists (select 1 from public.carteira_ia x where x.carteira_id=c.id and x.modulo='m1');
insert into public.carteira_ia (empresa_id,carteira_id,modulo,versao,atualidade,prompt,observacao)
select c.empresa_id,c.id,'m5',1,
  '{"dias_fato_novo":45,"dias_desdobramento":60,"dias_mesmo_fato":7,"marcos":[],"classes":["fato_novo","desdobramento"]}'::jsonb,
  jsonb_build_object(
    'orientacao',$t$Avalie o fato a partir do edital e da página oficial da consulta. O fato confirmado é a abertura do prazo para pedir audiência pública de um projeto em licenciamento, e não a realização da audiência, a concessão da licença ou o início da obra. A data-limite só vale se estiver escrita no documento. Um pedido de audiência só entra com o solicitante e a situação registrados no documento; pedido cancelado não é pedido em andamento. Fato de outro processo, unidade ou estrutura é contexto, e precisa ser apresentado como tal.$t$,
    'abordagem',$t$Em texto, use os rótulos Título:, Subtítulo: e Abordagem:. Em rascunho_pre_release redija 100 a 140 palavras com o projeto, a empresa, o município, o processo, a classe, a modalidade, a data de publicação do edital e a data-limite para pedir a audiência. Explique por que o projeto importa para quem mora perto usando apenas o que as evidências registram, e separe esse contexto do processo atual. Não diga que haverá audiência, que há risco ou que a comunidade não foi ouvida sem evidência. Se não houver fato material comprovável, use null e explique a lacuna.$t$,
    'criterios',$t$A relevância depende da causa, do contexto, das consequências ambientais, sociais e econômicas verificadas e da abrangência; o porte é só modulador. Não pontue pela natureza do ato, pela classe ou pela notoriedade da empresa. Use CRITICO, ALTA, MEDIA ou BAIXA somente com evidência concreta de impacto, dano ou risco; ROTINA quando se tratar de ato sem impacto relevante documentado; NAO_AVALIAVEL quando faltarem evidências. Categorias permitidas: contaminacao, dano_ambiental, impacto_social, impacto_cultural, area_protegida, risco_estrutural, interrupcao_servico_essencial, perda_direito_minerario, outorga_agua, ato_administrativo_rotineiro, nenhum ou indeterminado. ROTINA usa ato_administrativo_rotineiro ou nenhum; NAO_AVALIAVEL usa indeterminado. Cite evidências numeradas. Não deduza impacto, responsabilidade, causa ou irregularidade, não calcule valores nem prazos, não atribua score ou prioridade e não promova o status. O texto é sempre um rascunho sujeito a revisão humana.$t$),
  'LICENCIAMENTO_DOCUMENTO_V1 — homologação assistida'
from public.carteiras c where c.id='3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and c.empresa_id='4a8f5089-7662-4b38-a07b-907b76428a88'::uuid
and not exists (select 1 from public.carteira_ia x where x.carteira_id=c.id and x.modulo='m5');
-- Reaplicar depois do rollback religa a mesma versão.
update public.carteira_ia a set vigente=true where a.carteira_id='3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and a.modulo in ('m1','m5') and a.versao=1
  and a.observacao='LICENCIAMENTO_DOCUMENTO_V1 — homologação assistida' and not a.vigente
  and not exists (select 1 from public.carteira_ia x where x.carteira_id=a.carteira_id and x.modulo=a.modulo and x.vigente);
commit;
