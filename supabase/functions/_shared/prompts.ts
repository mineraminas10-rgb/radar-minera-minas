// Prompts VERSIONADOS. Nenhum texto de prompt fica solto no código: toda operação de módulo
// (M8, M9A, ...) usa uma entrada deste registro, identificada por nome + versão. A versão e o
// hash do texto são gravados em api_execucoes. Para mudar um prompt: criar NOME_V2 (nova
// versão) e desativar a anterior — mudar o texto de uma versão existente é proibido (o teste
// de "congelamento" falha).
export interface PromptReg {
  nome: string;
  versao: string;
  modulo: string;
  operacao: string;
  ativo: boolean;
  da_carteira?: boolean;               // true: `instructions` é só o contrato técnico; o texto editorial vem da carteira
  instructions: string;
  schema: Record<string, unknown>;      // JSON Schema (modo estrito) da resposta esperada
}

const REGRA_BASE =
  'Use SOMENTE o texto fornecido. Não invente fatos, números, datas, nomes, processos ou fontes. ' +
  'Se uma informação não estiver no texto, use null. Não atribua score, prioridade nem faixa. ' +
  'Responda apenas com o JSON do schema, sem comentários.';

const obj = (props: Record<string, unknown>) => ({
  type: 'object', additionalProperties: false, required: Object.keys(props), properties: props,
});
const str = { type: 'string' };
const strNull = { type: ['string', 'null'] };

// Prompts da primeira fase, com texto no código: ninguém os chama. Ficam só como registro das versões antigas.
export const PROMPTS: PromptReg[] = [
  {
    nome: 'M8_CLASSIFICACAO', versao: 'V1', modulo: 'm8', operacao: 'classificacao', ativo: false,
    instructions: 'Você classifica um comunicado de acidente ambiental da SEMAD/MG quanto ao vínculo com atividade minerária. ' +
      'Escolha vinculo: "confirmado" (o texto liga o acidente a empresa, mina, barragem ou estrutura minerária), ' +
      '"provavel" (indícios fortes, sem confirmação literal), "ambiguo" ou "nao_minerario". Cite em trecho_literal o trecho do texto que sustenta a escolha. ' + REGRA_BASE,
    schema: obj({ vinculo: { enum: ['confirmado', 'provavel', 'ambiguo', 'nao_minerario'] }, trecho_literal: strNull }),
  },
  {
    nome: 'M8_EXTRACAO', versao: 'V1', modulo: 'm8', operacao: 'extracao_estruturada', ativo: false,
    instructions: 'Extraia do comunicado de acidente ambiental os campos pedidos, copiando valores como aparecem no texto. ' + REGRA_BASE,
    schema: obj({ empresa_citada: strNull, local_descrito: strNull, data_hora_ocorrencia: strNull, produto: strNull, volume_quantidade: strNull, atingiu_curso_agua: { type: ['boolean', 'null'] }, trecho_evidencia: strNull }),
  },
  {
    nome: 'M8_PRE_RELEASE', versao: 'V1', modulo: 'm8', operacao: 'pre_release', ativo: false,
    instructions: 'Redija um rascunho de pré-release (até 120 palavras, tom factual e neutro) sobre o acidente descrito, usando apenas os fatos do texto fornecido. ' +
      'Liste em lacunas o que NÃO consta no texto e seria necessário apurar. O rascunho passa por revisão humana antes de qualquer uso. ' + REGRA_BASE,
    schema: obj({ rascunho: str, lacunas: { type: 'array', items: str } }),
  },
  {
    nome: 'M9A_CLASSIFICACAO', versao: 'V1', modulo: 'm9a', operacao: 'classificacao', ativo: false,
    instructions: 'Você classifica uma movimentação de processo minerário da ANM quanto à natureza do ato. ' +
      'Escolha natureza: "ato_material" (muda direitos, titularidade, fase ou prazo), "ato_acessorio" ou "indeterminado". ' + REGRA_BASE,
    schema: obj({ natureza: { enum: ['ato_material', 'ato_acessorio', 'indeterminado'] }, justificativa_curta: strNull }),
  },
  {
    nome: 'M9A_ENRIQUECIMENTO', versao: 'V1', modulo: 'm9a', operacao: 'avaliacao_editorial', ativo: false,
    instructions: 'Resuma o que mudou no processo minerário entre o estado anterior e o atual (campo delta), em até 60 palavras e tom factual. ' +
      'Em lacunas, liste o que não consta nos dados e exigiria apuração humana. ' + REGRA_BASE,
    schema: obj({ resumo_delta: str, lacunas: { type: 'array', items: str } }),
  },
  {
    nome: 'M6_ENRIQUECIMENTO', versao: 'V1', modulo: 'm6', operacao: 'avaliacao_editorial', ativo: false,
    instructions: 'Resuma, em até 60 palavras e tom factual, o ato de outorga/portaria do IGAM descrito no texto: o que foi decidido (verbo decisório), sobre qual processo ou portaria e para qual usuário. ' +
      'Em lacunas, liste o que não consta no texto e exigiria apuração humana (por exemplo finalidade do uso da água, vazão, vínculo com atividade minerária). ' + REGRA_BASE,
    schema: obj({ resumo_ato: str, lacunas: { type: 'array', items: str } }),
  },
];

// ---------------------------------------------------------------------------------------------
// OPERAÇÃO ASSISTIDA — analise_editorial (7 seções separadas, saída validada no servidor).
// A entrada é o DOSSIÊ do evento montado no servidor (campos do evento + evidências numeradas [n]).
// A IA nunca altera score/status, nunca libera publicação: a resposta é rascunho para revisão humana.
// ---------------------------------------------------------------------------------------------
const citacoes = { type: 'array', items: { type: 'integer' } };

export const SCHEMA_ANALISE_EDITORIAL: Record<string, unknown> = obj({
  fato_confirmado: obj({ texto: str, citacoes }),
  contexto_documental: obj({ texto: str, citacoes }),
  avaliacao_editorial: obj({ texto: str }),
  hipotese_apuracao: obj({ texto: str }),
  lacunas: { type: 'array', items: str },
  perguntas_redacao: { type: 'array', items: str },
  proposta_abordagem: obj({ texto: str, rascunho_pre_release: strNull }),
});

const REGRA_ANALISE =
  'Trabalhe SOMENTE com o dossiê fornecido (campos do evento e evidências numeradas [n]). ' +
  'Nunca invente fatos, números, datas, nomes, processos, valores, causas ou consequências; se algo não está no dossiê, não afirme: registre em "lacunas". ' +
  'Separe estritamente as 7 seções do schema. ' +
  '(1) fato_confirmado: apenas o que está literalmente sustentado pelas evidências, com os números [n] usados em "citacoes". ' +
  '(2) contexto_documental: o que os documentos do dossiê informam além do fato (tipo de ato, instrumento, local), também com citações. ' +
  '(3) avaliacao_editorial: seu julgamento sobre o interesse jornalístico, escrito como opinião e sem números que não estejam no dossiê. ' +
  '(4) hipotese_apuracao: uma hipótese a VERIFICAR, redigida como hipótese, nunca como fato. ' +
  '(5) lacunas: o que falta no dossiê para confirmar o caso. ' +
  '(6) perguntas_redacao: perguntas objetivas que a redação deve fazer a fontes, empresa ou órgão. ' +
  '(7) proposta_abordagem: sugestão de abordagem e, se couber, rascunho_pre_release (até 120 palavras, factual, só com o que está em fato_confirmado; senão null). ' +
  'Não atribua score, nota, prioridade ou faixa e não recomende publicar ou liberar: a decisão é humana. ' +
  'Não afirme vínculo com mineração, dano ambiental, infração ou responsabilidade que o dossiê não afirme literalmente. ' +
  'Responda apenas com o JSON do schema.';

PROMPTS.push(
  {
    nome: 'M8_ANALISE_EDITORIAL', versao: 'V1', modulo: 'm8', operacao: 'analise_editorial', ativo: false,
    instructions: 'O dossiê descreve um comunicado de acidente ambiental da SEMAD/MG que uma regra determinística já classificou como de vínculo provável ou confirmado com atividade minerária. ' + REGRA_ANALISE,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M9A_ANALISE_EDITORIAL', versao: 'V1', modulo: 'm9a', operacao: 'analise_editorial', ativo: false,
    instructions: 'O dossiê descreve um ato ou movimentação de processo minerário da ANM que uma regra determinística já classificou como mudança material. ' + REGRA_ANALISE,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M6_ANALISE_EDITORIAL', versao: 'V1', modulo: 'm6', operacao: 'analise_editorial', ativo: false,
    instructions: 'O dossiê descreve um ato de outorga ou portaria do IGAM que o filtro determinístico do coletor manteve em apuração. O vínculo com atividade minerária pode não estar estabelecido: se não estiver, diga isso em lacunas. ' + REGRA_ANALISE,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
);

// V2 (piloto, 1ª rodada): a V1 não dizia o tamanho máximo das listas (uma resposta veio com 7 perguntas) nem como escrever datas
// (uma data ISO do dossiê foi reescrita em formato brasileiro). O texto da V1 fica congelado e desativado; a V2 acrescenta só isso.
const LIMITES_V2 =
  'Limites obrigatórios: "lacunas" com no máximo 8 itens e "perguntas_redacao" com no máximo 6 itens (escolha as mais importantes, não liste todas); ' +
  'cada item de lista com no máximo 280 caracteres; cada texto com no máximo 1.400 caracteres. ' +
  'Datas: copie-as como estão no dossiê (aaaa-mm-dd) ou escreva dd/mm/aaaa com os mesmos dia, mês e ano; nunca calcule nem deduza datas, prazos ou vencimentos que o dossiê não traga. ';
const REGRA_ANALISE_V2 = REGRA_ANALISE.replace(/Responda apenas com o JSON do schema\.$/, LIMITES_V2 + 'Responda apenas com o JSON do schema.');

PROMPTS.push(
  {
    nome: 'M8_ANALISE_EDITORIAL', versao: 'V2', modulo: 'm8', operacao: 'analise_editorial', ativo: true,
    instructions: 'O dossiê descreve um comunicado de acidente ambiental da SEMAD/MG que uma regra determinística já classificou como de vínculo provável ou confirmado com atividade minerária. ' + REGRA_ANALISE_V2,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M9A_ANALISE_EDITORIAL', versao: 'V2', modulo: 'm9a', operacao: 'analise_editorial', ativo: true,
    instructions: 'O dossiê descreve um ato ou movimentação de processo minerário da ANM que uma regra determinística já classificou como mudança material. ' + REGRA_ANALISE_V2,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M6_ANALISE_EDITORIAL', versao: 'V2', modulo: 'm6', operacao: 'analise_editorial', ativo: true,
    instructions: 'O dossiê descreve um ato de outorga ou portaria do IGAM que o filtro determinístico do coletor manteve em apuração. O vínculo com atividade minerária pode não estar estabelecido: se não estiver, diga isso em lacunas. ' + REGRA_ANALISE_V2,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
);

/*
 * V3 — enriquecimento jornalístico como última etapa, depois da coleta, evidências,
 * filtros, score, prioridade e checklist. Mantém as 7 seções e entrega pré-release.
 */
const REGRA_ANALISE_V3 =
  REGRA_ANALISE_V2.replace(
    '(7) proposta_abordagem: sugestão de abordagem e, se couber, rascunho_pre_release (até 120 palavras, factual, só com o que está em fato_confirmado; senão null). ',
    '(7) proposta_abordagem: produza um pacote editorial final. Em "texto", use exatamente os rótulos "Título:", "Subtítulo:" e "Abordagem:", com título informativo, subtítulo que acrescente contexto e ângulo de apuração. Em "rascunho_pre_release", redija 80 a 120 palavras em português jornalístico, claro e pronto para revisão humana: abra pelo fato novo; explique quem fez o quê, onde e quando apenas se constar no dossiê; contextualize o instrumento/decisão e o efeito documentado; encerre com prazo, próximos passos ou lacunas somente quando sustentados. Identifique consulta/proposta como não aprovada quando o dossiê disser que está em consulta. Atribua a informação à fonte oficial quando identificável. Não invente nem transforme hipótese em fato; se faltarem dados para um texto responsável, use null e explique em "lacunas". '
  );
PROMPTS.push(
  {
    nome: 'M8_ANALISE_EDITORIAL', versao: 'V3', modulo: 'm8', operacao: 'analise_editorial', ativo: true,
    instructions: 'O evento SEMAD/MG já passou pela coleta, extração, triagem determinística, score, prioridade e checklist. Esta é a etapa final de enriquecimento editorial. ' + REGRA_ANALISE_V3,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M9A_ANALISE_EDITORIAL', versao: 'V3', modulo: 'm9a', operacao: 'analise_editorial', ativo: true,
    instructions: 'O ato ou movimentação da ANM já passou pela coleta, consolidação, evidências, triagem, score, prioridade e checklist. Esta é a etapa final de enriquecimento editorial. ' + REGRA_ANALISE_V3,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
  {
    nome: 'M6_ANALISE_EDITORIAL', versao: 'V3', modulo: 'm6', operacao: 'analise_editorial', ativo: true,
    instructions: 'O ato de outorga ou portaria do IGAM já passou pela coleta, evidências, triagem, score, prioridade e checklist. O vínculo minerário pode não estar provado; explicite essa limitação em lacunas. Esta é a etapa final de enriquecimento editorial. ' + REGRA_ANALISE_V3,
    schema: SCHEMA_ANALISE_EDITORIAL,
  },
);

export function buscarPrompt(nomeCompleto: string): PromptReg | null {
  return PROMPTS.find((p) => `${p.nome}_${p.versao}` === nomeCompleto) ?? null;
}
export const idPrompt = (p: PromptReg) => `${p.nome}_${p.versao}`;


const SCHEMA_GATILHO_PONTUAVEL = obj({
  classificacao: { enum: ['CRITICO', 'ALTA', 'MEDIA', 'BAIXA', 'ROTINA', 'NAO_AVALIAVEL'] },
  categorias: { type: 'array', minItems: 1, maxItems: 5, items: { enum: ['contaminacao', 'dano_ambiental', 'impacto_social', 'impacto_cultural', 'area_protegida', 'risco_estrutural', 'interrupcao_servico_essencial', 'perda_direito_minerario', 'outorga_agua', 'ato_administrativo_rotineiro', 'nenhum', 'indeterminado'] } },
  justificativa: str,
  citacoes,
});
const SCHEMA_ANALISE_EDITORIAL_V4 = obj({
  fato_confirmado: obj({ texto: str, citacoes }),
  contexto_documental: obj({ texto: str, citacoes }),
  gatilho_pontuavel: SCHEMA_GATILHO_PONTUAVEL,
  avaliacao_editorial: obj({ texto: str }),
  hipotese_apuracao: obj({ texto: str }),
  lacunas: { type: 'array', items: str },
  perguntas_redacao: { type: 'array', items: str },
  proposta_abordagem: obj({ texto: str, rascunho_pre_release: strNull }),
});
const REGRA_GATILHO_PONTUAVEL_V4 =
  'Classifique o gatilho pontuável pelo incidente e pelos impactos documentados; porte ou notoriedade da empresa não entram nessa classificação e não criam gatilho. Use CRITICO, ALTA, MEDIA ou BAIXA apenas com evidência concreta de impacto, dano ou risco; ROTINA para movimentação administrativa sem impacto relevante documentado; NAO_AVALIAVEL quando faltarem evidências. ' +
  'Em categorias, escolha apenas as sustentadas: contaminacao, dano_ambiental, impacto_social, impacto_cultural, area_protegida, risco_estrutural, interrupcao_servico_essencial, perda_direito_minerario, outorga_agua, ato_administrativo_rotineiro, nenhum ou indeterminado. Cite em citacoes as evidências que sustentam a classificação. ROTINA usa ato_administrativo_rotineiro ou nenhum; NAO_AVALIAVEL usa indeterminado. Não deduza contaminação, dano, risco, causa ou responsabilidade. Perda, decadência ou extinção de direito minerário, por si só, não é gatilho grave: classifique pelo motivo e impactos concretos, como contaminação ou incidência em área protegida. Não atribua score, nota ou prioridade, nem altere o estágio provisório/final; esta avaliação assistida continua sujeita a revisão humana. ';
const REGRA_ANALISE_EDITORIAL_V4 = REGRA_ANALISE_V3.replace('Responda apenas com o JSON do schema.', REGRA_GATILHO_PONTUAVEL_V4 + 'Responda apenas com o JSON do schema.');
const REGRA_ANALISE_EDITORIAL_V5 = REGRA_ANALISE_EDITORIAL_V4.replace(
  'Responda apenas com o JSON do schema.',
  'A nota de score e a prioridade editorial servem apenas para ordenar a fila; nunca deixe de analisar ou de preparar pré-release por score baixo, prioridade D ou falta de score. Se fato_confirmado contiver ao menos um fato concreto, preencha rascunho_pre_release com um parágrafo factual de 80 a 120 palavras para revisão humana, mesmo quando o fato for uma movimentação rotineira ou de baixa prioridade. Nesse caso, trate-o como alerta factual, sem inflar relevância nem recomendar publicação. Use null somente se nenhum fato puder ser afirmado com segurança, explicando a lacuna em lacunas. Responda apenas com o JSON do schema.'
);
PROMPTS.push(
  { nome: 'M8_ANALISE_EDITORIAL', versao: 'V4', modulo: 'm8', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie o fato e os impactos documentados para detectar gatilho pontuável, sem presumir vínculo causal com mineração. ' + REGRA_ANALISE_EDITORIAL_V4, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M9A_ANALISE_EDITORIAL', versao: 'V4', modulo: 'm9a', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie a mudança e o motivo documentado para detectar gatilho pontuável. Perda de direito minerário sem impacto grave comprovado pode ser rotina ou baixa relevância. ' + REGRA_ANALISE_EDITORIAL_V4, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M6_ANALISE_EDITORIAL', versao: 'V4', modulo: 'm6', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie os impactos documentados e separe-os do vínculo minerário, que pode não estar provado. ' + REGRA_ANALISE_EDITORIAL_V4, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
);
PROMPTS.push(
  { nome: 'M8_ANALISE_EDITORIAL', versao: 'V5', modulo: 'm8', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie o fato e os impactos documentados para detectar gatilho pontuável, sem presumir vínculo causal com mineração. ' + REGRA_ANALISE_EDITORIAL_V5, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M9A_ANALISE_EDITORIAL', versao: 'V5', modulo: 'm9a', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie a mudança e o motivo documentado para detectar gatilho pontuável. Perda de direito minerário sem impacto grave comprovado pode ser rotina ou baixa relevância. ' + REGRA_ANALISE_EDITORIAL_V5, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M6_ANALISE_EDITORIAL', versao: 'V5', modulo: 'm6', operacao: 'analise_editorial', ativo: true, instructions: 'Reavalie os impactos documentados e separe-os do vínculo minerário, que pode não estar provado. ' + REGRA_ANALISE_EDITORIAL_V5, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
);

/*
 * V6 — o texto editorial saiu do código e mora na carteira (tabela carteira_ia, versionada, um registro por módulo).
 * Aqui fica só o contrato técnico: fonte única é o dossiê, 7 seções, citações, limites de tamanho, proibição de score e
 * de publicação. A carteira preenche três espaços: {{orientacao}}, {{abordagem}} e {{criterios}}. Sem texto na carteira
 * a chamada é recusada; não existe texto reserva no código. Preenchido com o texto que estava na V5, o resultado é
 * idêntico à V5, letra por letra (conferido em teste contra o hash congelado).
 */
export interface PromptCarteira { orientacao: string; abordagem: string; criterios: string }
const PARTES: Array<keyof PromptCarteira> = ['orientacao', 'abordagem', 'criterios'];
const FECHO = 'Responda apenas com o JSON do schema.';
const CONTRATO_V6 = '{{orientacao}} ' + REGRA_ANALISE_V2
  .replace(/\(7\) proposta_abordagem: .*?senão null\)\. /, '(7) proposta_abordagem: {{abordagem}} ')
  .replace(FECHO, '{{criterios}} ' + FECHO);
if (PARTES.some((k) => CONTRATO_V6.split(`{{${k}}}`).length !== 2)) throw new Error('contrato V6 sem os três espaços da carteira');

export function comporPrompt(contrato: string, texto: PromptCarteira): string {
  // função no replace: o texto da carteira pode conter "$&" e afins sem ser interpretado
  return PARTES.reduce((t, k) => t.replace(`{{${k}}}`, () => texto[k].trim()), contrato);
}

// Devolve null quando falta qualquer parte: quem chama recusa a execução (nunca completa com texto do código).
export function lerPromptCarteira(v: unknown): PromptCarteira | null {
  if (!v || typeof v !== 'object' || Array.isArray(v)) return null;
  const o = v as Record<string, unknown>;
  if (PARTES.some((k) => typeof o[k] !== 'string' || !(o[k] as string).trim() || /\{\{|\}\}/.test(o[k] as string))) return null;
  return { orientacao: o.orientacao as string, abordagem: o.abordagem as string, criterios: o.criterios as string };
}

PROMPTS.push(
  { nome: 'M8_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm8', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M9A_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm9a', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M6_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm6', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M7_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm7', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M1_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm1', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
  { nome: 'M5_ANALISE_EDITORIAL', versao: 'V6', modulo: 'm5', operacao: 'analise_editorial', ativo: true, da_carteira: true, instructions: CONTRATO_V6, schema: SCHEMA_ANALISE_EDITORIAL_V4 },
);
