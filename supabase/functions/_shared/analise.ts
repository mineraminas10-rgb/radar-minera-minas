// Operação assistida (analise_editorial): entrada montada no servidor + validação da resposta.
// Tudo aqui é puro (sem rede/banco) para ser testado por inteiro.
import { exigirMaster } from './autorizacao.ts';
import type { Chamador } from './autorizacao.ts';
import { HttpError, isUuid } from './errors.ts';
import type { Dossie, Elegibilidade, Repo } from './types.ts';


// Lote fixo do piloto: o navegador NÃO escolhe (um lote novo por requisição burlaria o teto).
// Para um novo lote de testes, troque este valor num deploy — nunca por parâmetro.
export const LOTE_PILOTO_ID = 'PILOTO_M6_M8_M9A_2026_11_R7';
export const LIMITE_MAX_LOTE = 100;


// 'M8_acidentes_ambientais' -> 'm8'; 'M9A_anm_movimentacoes' -> 'm9a'; 'M6_outorgas' -> 'm6'
export function moduloCurto(moduloEnum: string | undefined | null): string | null {
  const m = /^(M\d+[A-Z]?)_/.exec(String(moduloEnum ?? ''));
  return m ? m[1].toLowerCase() : null;
}


const ROTULOS: Array<[string, string]> = [
  ['tipo_evento', 'Tipo do evento'], ['titulo_fato', 'Título do fato'], ['resumo_factual', 'Resumo factual'], ['empresa', 'Empresa/titular'],
  ['cnpj', 'CNPJ'], ['municipio', 'Município'], ['atividade', 'Atividade'], ['decisao', 'Decisão'], ['processo', 'Processo/portaria'],
  ['data_evento', 'Data do evento'], ['data_publicacao', 'Data de publicação'], ['estrutura', 'Estrutura'], ['instrumento', 'Instrumento'],
  ['empreendimento', 'Empreendimento'], ['url_oficial', 'URL oficial'],
];


// Texto enviado ao provedor. Não inclui score/prioridade (a IA não os vê nem os altera).
export function montarEntrada(d: Dossie): string {
  const linhas: string[] = ['DOSSIÊ DO EVENTO (única fonte permitida)', `Evento: ${d.id_evento}`, `Módulo: ${d.modulo}`, '', 'CAMPOS DO EVENTO'];
  for (const [k, rot] of ROTULOS) {
    const v = d.evento?.[k];
    if (v !== null && v !== undefined && String(v).trim() !== '') linhas.push(`- ${rot}: ${String(v).trim()}`);
  }
  linhas.push('', 'EVIDÊNCIAS NUMERADAS');
  for (const e of d.evidencias) {
    const meta = [e.campo, e.tipo, e.pagina_secao].filter((x) => x).join(' | ');
    linhas.push(`[${e.n}] (${meta}) ${String(e.trecho).replace(/\s+/g, ' ').trim()}`);
  }
  return linhas.join('\n');
}


// ---------------------------------------------------------------------------------------------
// Validação da resposta. Inválida => a chamada vira 'erro' (resposta bruta preservada), nada é promovido.
// ---------------------------------------------------------------------------------------------
export interface Analise {
  fato_confirmado: { texto: string; citacoes: number[] };
  contexto_documental: { texto: string; citacoes: number[] };
  avaliacao_editorial: { texto: string };
  hipotese_apuracao: { texto: string };
  lacunas: string[];
  perguntas_redacao: string[];
  proposta_abordagem: { texto: string; rascunho_pre_release: string | null };
  gatilho_pontuavel?: { classificacao: string; categorias: string[]; justificativa: string; citacoes: number[] };
}
export interface Validacao { ok: boolean; erros: string[]; avisos: string[]; analise?: Analise }


const MAX_TEXTO = 1500;
const MAX_ITEM = 300;
const MAX_RASCUNHO = 1200;
const CHAVES_RAIZ = ['fato_confirmado', 'contexto_documental', 'avaliacao_editorial', 'hipotese_apuracao', 'lacunas', 'perguntas_redacao', 'proposta_abordagem'];
const CHAVES_RAIZ_V4 = [...CHAVES_RAIZ.slice(0, 2), 'gatilho_pontuavel', ...CHAVES_RAIZ.slice(2)];

