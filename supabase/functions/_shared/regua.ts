// Régua editorial de Licenciamento e água (V2): confere, sem IA e sem rede, se a resposta trouxe os fatos materiais do dossiê.
// Só aponta o que o editor precisa olhar. Não reprova a chamada, não muda score, prioridade nem status.
import type { Analise } from './analise.ts';
import type { Dossie } from './types.ts';

export type Classe = 'comprovada' | 'potencial' | 'indeterminada' | 'rotina';
export interface Achado { criterio: string; detalhe: string }

const PERMITIDAS: Record<Classe, string[]> = {
  comprovada: ['BAIXA', 'MEDIA', 'ALTA', 'CRITICO'], potencial: ['BAIXA', 'MEDIA'], indeterminada: ['NAO_AVALIAVEL'], rotina: ['ROTINA'],
};

// Cada linha é um tipo de fato material: se aparece na evidência, a resposta precisa tratar dele.
const MATERIAIS: Array<[string, RegExp]> = [
  ['cavernas', /cavidade|caverna|gruta/i],
  ['supressão de vegetação', /supress|desmat|(corte|retirada|retirar) .{0,40}(mata|vegeta)/i],
  ['espécie ameaçada', /amea[cç]ad|vulner[aá]ve[li]|em perigo|\b(VU|EN|CR) - \d/i],
  ['área protegida', /unidades? de conserva|[aá]rea de prote[cç][aã]o|monumento natural|\bAPA\b/i],
  ['multa ou autuação', /multa|auto de infra|autua[cçd]|penalidade|infra[cç][aã]o/i],
  ['valor em dinheiro', /R\$ ?\d/],
  ['suspensão ou embargo', /suspens[aã]o (das|de|dessas) atividade|embarg|interdi[cç]|interdit/i],
  ['redução da validade', /redu[cç][aã]o de .{0,20}anos|reduziu .{0,40}(validade|anos)|validade .{0,30}reduzida/i],
  ['pessoas removidas', /evacua|realocad|removid|retiradas? de casa|desalojad|deixar (as|suas) casas|retorno d(as|os) (pessoas|moradores)/i],
  ['rompimento ou deslizamento', /colaps|desliza|romp(eu|imento)|desabou/i],
  ['incômodo relatado', /poeira|trincas|vibra[cç]/i],
  ['contaminação', /contamina|vazamento|derramamento/i],
];
const QUANTIDADE = /(R\$ ?)?(\d[\d.]*(?:,\d+)?)(?= ?(?:ha\b|hectares?|m³|pessoas|resid[eê]ncias|casas|edifica[cç][oõ]es|fam[ií]lias|milh[oõ]es|anos?\b))|R\$ ?(\d[\d.]*(?:,\d+)?)/g;
const BUROCRATICA = /^(o |a )?(edital|processo|pedido|decis[aã]o|[oó]rg[aã]o|semad|feam)\b|solicitou licenciamento|torn(a|ou) p[uú]blico|edital publicado/i;
const JARGAO: Array<[string, RegExp]> = [
  ['dossiê', /dossi[eê]/i], ['"o órgão" sem nome', /\b[oao]+ [oó]rg[aã]o\b(?! (ambiental )?(estadual|federal|municipal))/i], ['áreas antropizadas', /antropizad/i], ['feições espeleológicas', /espeleol/i],
  // sigla com o nome por extenso logo antes, entre parênteses, não é problema
  ...['ADA', 'AID', 'APP', 'PDER', 'LAS', 'LAC\\d?', 'RAS', 'LOC', 'PTS', 'ROM', 'RADA'].map((s): [string, RegExp] => [s.replace('\\d?', ''), new RegExp(`(?<!\\()\\b${s}\\b`)]),
  ['MP₁₀', /(?<!\()\bMP ?(₁₀|₂[,.]₅|10\b|2[,.]5\b)/],
];
const SEM_URGENCIA = /urg[eê]ncia (ainda )?n[aã]o (est[aá]|foi|ficou|[eé]) |n[aã]o h[aá] urg[eê]ncia|sem urg[eê]ncia/i;
const NEGA_SOCIAL = /(n[aã]o (comprova|demonstra|registra|h[aá])|sem)\b[^.;]{0,60}impactos? socia/i;
// quem abre prazo ou consulta é o órgão ambiental, não a empresa
const ATO_DA_EMPRESA = /^t[ií]tulo:(?!\s*(o |a )?(semad|copam|feam|estado|governo|edital|[oó]rg[aã]o)\b)[^\n]*\babre\s+(uma? |o |a )?(consulta|prazo|audi[eê]ncia)/im;

const tipos = (t: string) => MATERIAIS.filter(([, re]) => re.test(t)).map(([n]) => n);
const quantidades = (t: string) => [...t.matchAll(QUANTIDADE)].map((m) => m[2] ?? m[3]);
const temNumero = (t: string, n: string) => new RegExp(`(?<![\\d.,])${n.replace(/[.,]/g, '\\$&')}(?![\\d]|[.,]\\d)`).test(t);
const primeiraFrase = (t: string) => t.split(/(?<=[a-zà-ú)][.!?]) (?=[A-ZÀ-Ú])/)[0];

export function classeDeclarada(justificativa: string): Classe | null {
  const m = /^\s*(relev[aâ]ncia (comprovada|potencial|indeterminada)|sem relev[aâ]ncia material)\./i.exec(justificativa);
  return m ? ((m[2]?.toLowerCase() ?? 'rotina') as Classe) : null;
}

// Estes não se confundem com outro fato da mesma evidência: se estão nela, têm de estar no texto.
const PROPRIOS = ['espécie ameaçada', 'redução da validade', 'pessoas removidas'];

// Prioridade de apuração: o que investigar primeiro. É independente da relevância comprovada e da nota: nenhuma combinação entre as duas é erro.
export type PrioridadeApuracao = 'alta' | 'média' | 'baixa';
export function prioridadeDeApuracao(avaliacao: string): PrioridadeApuracao | null {
  const m = /^\s*prioridade de apura[cç][aã]o: (alta|m[eé]dia|baixa)\./i.exec(avaliacao);
  return m ? (m[1].toLowerCase().replace('e', 'é') as PrioridadeApuracao) : null;
}

// Um fato material está tratado quando o texto fala do mesmo tipo de fato e, se a evidência traz quantidades, cita ao menos uma delas.
const tratado = (texto: string, trecho: string) => {
  const nums = quantidades(trecho);
  const tem = tipos(texto);
  return tipos(trecho).some((x) => tem.includes(x)) && tipos(trecho).every((x) => !PROPRIOS.includes(x) || tem.includes(x)) && (nums.length === 0 || nums.some((n) => temNumero(texto, n)));
};

export function conferirRegua(a: Analise, d: Dossie): Achado[] {
  const out: Achado[] = [];
  const falha = (criterio: string, detalhe: string) => out.push({ criterio, detalhe });
  const g = a.gatilho_pontuavel;
  const rascunho = a.proposta_abordagem.rascunho_pre_release ?? '';
  const fatos = [a.fato_confirmado.texto, a.contexto_documental.texto, rascunho].join('\n');
  const materiais = d.evidencias.filter((e) => tipos(e.trecho).length > 0);

  const classe = classeDeclarada(g?.justificativa ?? '');
  if (!classe) falha('classe_de_relevancia', 'a justificativa não diz se a relevância é comprovada, potencial, indeterminada ou inexistente');
  else if (!PERMITIDAS[classe].includes(g!.classificacao)) falha('classe_de_relevancia', `relevância ${classe} não combina com ${g!.classificacao}`);
  if (g?.classificacao === 'NAO_AVALIAVEL' && materiais.length) falha('nao_avaliavel_com_fato', `há ${materiais.length} evidência(s) com fato material: ${materiais.map((e) => `[${e.n}]`).join(' ')}`);

  if (!prioridadeDeApuracao(a.avaliacao_editorial.texto)) falha('prioridade_de_apuracao', 'a avaliação editorial não diz se a prioridade de apuração é alta, média ou baixa');
  else if (a.avaliacao_editorial.texto.replace(/^[^.]*\./, '').trim().length < 40) falha('prioridade_de_apuracao', 'falta o motivo: magnitude do risco, alcance, urgência ou oportunidade');

  if (prioridadeDeApuracao(a.avaliacao_editorial.texto) === 'alta' && SEM_URGENCIA.test(a.avaliacao_editorial.texto)) falha('prioridade_alta_sem_urgencia', 'a prioridade é alta, mas o próprio texto diz que não há urgência');
  if (g?.categorias.includes('impacto_social') && NEGA_SOCIAL.test(g.justificativa)) falha('categoria_contradiz_motivo', 'a categoria é impacto social, mas a justificativa diz que ele não está provado');
  if (ATO_DA_EMPRESA.test(a.proposta_abordagem.texto)) falha('ato_atribuido_a_empresa', 'o título diz que a empresa abriu a consulta ou o prazo; quem abre é o órgão ambiental');
  const interno = [g?.justificativa ?? '', a.avaliacao_editorial.texto].some((t) => /dossi[eê]/i.test(t));

  for (const e of materiais) {
    // só informa: nem todo número cabe no texto, mas o editor precisa saber qual ficou de fora
    const fora = quantidades(e.trecho).filter((n) => !temNumero(fatos, n));
    if (fora.length && tratado(fatos, e.trecho)) falha('numero_fora_do_texto', `[${e.n}] ${fora.join('; ')}`);
    if (!tratado(fatos, e.trecho)) falha('fato_material_omitido', `[${e.n}] ${tipos(e.trecho).join(', ')}${quantidades(e.trecho).length ? ` (${quantidades(e.trecho).join('; ')})` : ''}`);
  }
  if (rascunho) {
    const no = materiais.filter((e) => tratado(rascunho, e.trecho)).length;
    const minimo = Math.min(3, materiais.length);
    if (no < minimo) falha('rascunho_com_poucos_fatos', `${no} fato(s) material(is) no rascunho; o mínimo aqui é ${minimo}`);
    const abre = primeiraFrase(rascunho);
    if (materiais.length && (BUROCRATICA.test(abre) || tipos(abre).length === 0)) falha('abertura_burocratica', abre.slice(0, 120));
    const j = JARGAO.filter(([, re]) => re.test(rascunho)).map(([n]) => n);
    if (j.length) falha('linguagem_interna', j.join(', '));
  } else if (materiais.length) falha('sem_rascunho', 'há fato material e nenhum rascunho');
  if (interno) falha('linguagem_interna', '"dossiê" na avaliação ou na justificativa');
  const soltas = a.lacunas.filter((l) => !/^apurar (com|em|no|na|nos|nas|junto)\b.*:/i.test(l)).length;
  if (soltas) falha('lacuna_sem_destino', `${soltas} de ${a.lacunas.length} não dizem com quem apurar`);
  return out;
}
