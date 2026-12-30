// (asserções mínimas locais, sem dependência de rede)
function assert(c: unknown, msg = 'asserção falhou'): asserts c { if (!c) throw new Error(msg); }
function assertEquals(a: unknown, b: unknown): void { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${JSON.stringify(a)} != ${JSON.stringify(b)}`); }
import { classeDeclarada, conferirRegua, prioridadeDeApuracao } from '../_shared/regua.ts';
import { montarEntrada, validarAnalise } from '../_shared/analise.ts';
import type { Analise } from '../_shared/analise.ts';
import type { Dossie } from '../_shared/types.ts';

// Caso inventado, só para exercitar a conferência.
const ev = (n: number, trecho: string) => ({ n, campo: 'c', tipo: 'fato', trecho, pagina_secao: 'p. 1' });
const dossie: Dossie = {
  event_id: 'e', empresa_id: 'x', carteira_id: null, execucao_criacao_id: null, modulo: 'M1_licenciamento', id_evento: 'teste', evento: {},
  evidencias: [ev(1, 'Foram identificadas duas cavidades na área.'), ev(2, 'Supressão de 4,50 ha sem autorização, com multa simples.'), ev(3, 'O deslizamento removeu 40 pessoas.'), ev(4, 'Produção bruta de 10.000 t/ano.')],
};
const boa = (): Analise => ({
  fato_confirmado: { texto: 'A vistoria achou duas cavernas.', citacoes: [1] }, contexto_documental: { texto: 'Contexto do processo.', citacoes: [4] },
  gatilho_pontuavel: { classificacao: 'MEDIA', categorias: ['dano_ambiental'], justificativa: 'Relevância comprovada. A vistoria registrou o achado.', citacoes: [1, 2] },
  avaliacao_editorial: { texto: 'Prioridade de apuração: média. Há dano registrado e o prazo de recurso está aberto; confirmar primeiro a área atingida.' }, hipotese_apuracao: { texto: 'Pode haver recurso.' },
  lacunas: ['Apurar com a empresa: se haverá recurso.'], perguntas_redacao: ['Haverá recurso?'],
  proposta_abordagem: { texto: 'Título: a\nSubtítulo: b\nAbordagem: c', rascunho_pre_release: 'Vistoria achou duas cavernas na área da mina. Houve supressão de 4,50 ha de mata, com multa. Em 2024, um deslizamento removeu 40 pessoas.' },
});
const criterios = (a: Analise) => conferirRegua(a, dossie).map((x) => x.criterio);

Deno.test('régua: resposta com os fatos materiais passa sem apontamento', () => assertEquals(conferirRegua(boa(), dossie), []));

Deno.test('régua: não avaliável com fato material é apontado', () => {
  const a = boa(); a.gatilho_pontuavel = { classificacao: 'NAO_AVALIAVEL', categorias: ['indeterminado'], justificativa: 'Relevância indeterminada. Falta ouvir a empresa.', citacoes: [] };
  assertEquals(criterios(a), ['nao_avaliavel_com_fato']);
});

Deno.test('régua: classe precisa ser dita e combinar com a classificação', () => {
  const a = boa(); a.gatilho_pontuavel!.justificativa = 'Há multa.'; assertEquals(criterios(a), ['classe_de_relevancia']);
  a.gatilho_pontuavel!.justificativa = 'Relevância potencial. Falta o vínculo.'; assertEquals(criterios(a), []);
  a.gatilho_pontuavel!.classificacao = 'ALTA'; assertEquals(criterios(a), ['classe_de_relevancia']);
  assertEquals(classeDeclarada('Sem relevância material. Rotina.'), 'rotina');
});

Deno.test('régua: prioridade de apuração alta convive com relevância potencial e não libera classificação maior', () => {
  const a = boa(); a.avaliacao_editorial.texto = a.avaliacao_editorial.texto.replace('média', 'alta');
  a.gatilho_pontuavel!.justificativa = 'Relevância potencial. Falta o vínculo.'; assertEquals(criterios(a), []);
  a.gatilho_pontuavel!.classificacao = 'ALTA'; assertEquals(criterios(a), ['classe_de_relevancia']);
  const b = boa(); b.avaliacao_editorial.texto = b.avaliacao_editorial.texto.replace('média', 'baixa'); assertEquals(criterios(b), []);
});

Deno.test('régua: prioridade de apuração precisa existir e ter motivo', () => {
  const a = boa(); a.avaliacao_editorial.texto = 'Interessa a quem mora perto.'; assertEquals(criterios(a), ['prioridade_de_apuracao']);
  a.avaliacao_editorial.texto = 'Prioridade de apuração: alta.'; assertEquals(criterios(a), ['prioridade_de_apuracao']);
  assertEquals(prioridadeDeApuracao('Prioridade de apuração: media. x'), 'média');
});

Deno.test('régua: a trava que proíbe a prioridade da fila aceita a prioridade de apuração', () => {
  const entrada = montarEntrada(dossie); const a = boa();
  a.proposta_abordagem.rascunho_pre_release = a.proposta_abordagem.rascunho_pre_release!.replace('Em 2024, um', 'Um');
  assertEquals(validarAnalise(JSON.stringify(a), entrada, 4, true).erros, []);
  a.avaliacao_editorial.texto += ' Fica na prioridade A.';
  assertEquals(validarAnalise(JSON.stringify(a), entrada, 4, true).erros, ['atribui_score_ou_prioridade']);
});

Deno.test('régua: fato que some da resposta é apontado com o número da evidência', () => {
  const a = boa(); a.proposta_abordagem.rascunho_pre_release = 'Vistoria achou duas cavernas na área da mina. Houve supressão de mata, com multa.';
  const r = conferirRegua(a, dossie);
  assertEquals(r.filter((x) => x.criterio === 'fato_material_omitido').map((x) => x.detalhe.slice(0, 3)), ['[2]', '[3]']);
  assert(r.some((x) => x.criterio === 'rascunho_com_poucos_fatos'));
});

Deno.test('régua: fato tratado com número de fora só informa o número', () => {
  const d = { ...dossie, evidencias: [ev(1, 'Supressão de 4,50 ha sem autorização e de mais 7,20 ha previstos.')] };
  assertEquals(conferirRegua(boa(), d), [{ criterio: 'numero_fora_do_texto', detalhe: '[1] 7,20' }]);
});

Deno.test('régua: falar da multa não cobre a redução da validade da mesma evidência', () => {
  const d = { ...dossie, evidencias: [ev(1, 'Pela multa, considera-se a redução de 2 (dois) anos na licença.')] };
  assertEquals(conferirRegua(boa(), d).map((x) => x.criterio).includes('fato_material_omitido'), true);
});

Deno.test('régua: número parecido não conta como o número da evidência', () => {
  const a = boa(); a.proposta_abordagem.rascunho_pre_release = a.proposta_abordagem.rascunho_pre_release!.replace('40 pessoas', '1.40 pessoas');
  assert(criterios(a).includes('fato_material_omitido'));
});

Deno.test('régua: abertura burocrática, linguagem interna, lacuna solta e falta de rascunho', () => {
  const a = boa(); const r = a.proposta_abordagem;
  r.rascunho_pre_release = 'O edital foi publicado ontem. O dossiê cita a ADA. ' + r.rascunho_pre_release; a.lacunas.push('Não há resposta da empresa.');
  assertEquals(criterios(a), ['abertura_burocratica', 'linguagem_interna', 'lacuna_sem_destino']);
  const b = boa(); b.proposta_abordagem.rascunho_pre_release = null;
  assert(criterios(b).includes('sem_rascunho'));
});

Deno.test('régua: evento sem fato material pode ser rotina', () => {
  const a = boa(); a.gatilho_pontuavel = { classificacao: 'ROTINA', categorias: ['nenhum'], justificativa: 'Sem relevância material. Só mudou o prazo.', citacoes: [] };
  a.proposta_abordagem.rascunho_pre_release = null;
  assertEquals(conferirRegua(a, { ...dossie, evidencias: [ev(1, 'Prorroga o prazo do processo.')] }), []);
});

Deno.test('dossiê: órgão e data do documento entram só quando existem', () => {
  const e = { ...ev(1, 'texto'), orgao: 'Feam', data_documento: '2026-12-17' };
  assert(montarEntrada({ ...dossie, evidencias: [e] }).includes('[1] (c | fato | p. 1 | fonte: Feam | documento de 2026-12-17) texto'));
  assert(montarEntrada({ ...dossie, evidencias: [ev(1, 'texto')] }).includes('[1] (c | fato | p. 1) texto'));
});

Deno.test('trava de nota: citar índice oficial com as palavras da evidência passa; atribuir nota continua barrado', () => {
  const d = { ...dossie, evidencias: [...dossie.evidencias, ev(5, 'Obteve-se uma nota final 100 no desempenho ambiental.')] };
  const entrada = montarEntrada(d);
  const nova = () => { const a = boa(); a.proposta_abordagem.rascunho_pre_release = a.proposta_abordagem.rascunho_pre_release!.replace('Em 2024, um', 'Um'); return a; };
  const erros = (a: Analise, e = entrada) => validarAnalise(JSON.stringify(a), e, 5, true).erros;
  const barrado = ['atribui_score_ou_prioridade'];
  const a = nova(); a.contexto_documental.texto = 'O parecer registra nota final 100.'; assertEquals(erros(a), []);
  assertEquals(erros(a, montarEntrada(dossie)).includes(barrado[0]), true);
  a.contexto_documental.texto = 'O parecer registra nota final 10.'; assertEquals(erros(a), barrado);
  a.contexto_documental.texto = 'O fato tem score 100.'; assertEquals(erros(a), barrado);
  const b = nova(); b.avaliacao_editorial.texto += ' O fato merece nota final 100.'; assertEquals(erros(b), barrado);
  const c = nova(); c.gatilho_pontuavel!.justificativa += ' Nota final 100.'; assertEquals(erros(c), barrado);
});

Deno.test('régua: prioridade alta sem urgência, categoria sem base, ato da empresa e siglas são apontados', () => {
  const a = boa(); a.avaliacao_editorial.texto = 'Prioridade de apuração: alta. A urgência não está demonstrada, mas há divergência entre os documentos.';
  assertEquals(criterios(a), ['prioridade_alta_sem_urgencia']);
  a.avaliacao_editorial.texto = a.avaliacao_editorial.texto.replace('alta', 'média'); assertEquals(criterios(a), []);
  a.gatilho_pontuavel!.categorias = ['impacto_social']; a.gatilho_pontuavel!.justificativa = 'Relevância comprovada. O documento não comprova dano à espécie nem impacto social.';
  assertEquals(criterios(a), ['categoria_contradiz_motivo']);
  const b = boa(); b.proposta_abordagem.texto = 'Título: Mineradora X abre consulta sobre mina\nSubtítulo: b'; assertEquals(criterios(b), ['ato_atribuido_a_empresa']);
  b.proposta_abordagem.texto = 'Título: Semad abre prazo para pedir audiência\nSubtítulo: b'; assertEquals(criterios(b), []);
  const c = boa(); c.proposta_abordagem.rascunho_pre_release += ' A modelagem indicou PTS e MP₁₀ acima do padrão.'; c.avaliacao_editorial.texto += ' O dossiê não mede isso.';
  assertEquals(criterios(c), ['linguagem_interna', 'linguagem_interna']);
});
