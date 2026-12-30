// Rotina automática e orçamento: sem rede, sem banco e sem chave real. O banco de verdade é testado em
// supabase/tests/producao_automatica; aqui um banco falso devolve as mesmas recusas.
// Rodar: deno test --no-lock --allow-read supabase/functions/tests/
function assertEquals(a: unknown, b: unknown, msg = ''): void {
  if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${msg} esperado ${JSON.stringify(b)} mas veio ${JSON.stringify(a)}`);
}
async function codigo(p: Promise<unknown>): Promise<string> { try { await p; return 'ok'; } catch (e) { return (e as { code?: string }).code ?? String(e); } }
import { executarTarefa, loteDoDia } from '../_shared/automatica.ts';
import type { ExecDeps } from '../_shared/executar.ts';
import type { Dossie, ExecucaoNova, ExecucaoPatch, Repo, TarefaIA } from '../_shared/types.ts';

const CHAVE = 'chave-de-servico-FALSA-0123456789';
const u = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`;
const EMP = u(1), CART = u(2), EV = u(3), EXEC = u(4), TAR = u(5);
type Linha = ExecucaoNova & ExecucaoPatch & { id: string };

function montar(over: { recusa?: string; tarefa?: Partial<TarefaIA> | null; semRotina?: boolean } = {}) {
  const linhas: Linha[] = [], liberacoes: string[][] = [], auditoria: unknown[] = []; let provedor = 0;
  const tarefa: TarefaIA | null = over.tarefa === null ? null : { id: TAR, empresa_id: EMP, carteira_id: CART, event_id: EV, responsavel: 'ia', modo: 'piloto', situacao: 'em_execucao', execucao_criacao_id: EXEC, modulo: 'M6_outorgas', ...over.tarefa };
  const dos: Dossie = { event_id: EV, empresa_id: EMP, carteira_id: CART, execucao_criacao_id: EXEC, modulo: 'M6_outorgas', id_evento: 'ev', evento: { titulo_fato: 'Fato' }, evidencias: [{ n: 1, campo: 'x', tipo: 'fato', trecho: 'trecho', pagina_secao: null }] };
  const repo = {
    getEmpresa: (id: string) => Promise.resolve({ id, nome: 'x', ativa: true }), getCarteira: (id: string) => Promise.resolve({ id, empresa_id: EMP, ativa: true }),
    getEvento: (id: string) => Promise.resolve({ id, empresa_id: EMP, carteira_id: CART }), getConsulta: (id: string) => Promise.resolve({ id, empresa_id: EMP, carteira_id: CART }),
    getConfig: () => Promise.resolve({ id: 'c', empresa_id: EMP, provider: 'openai', ativo: true, usa_credencial_global: true, secret_ref: null, modelo_padrao: 'modelo-x', limite_mensal_usd: null, limite_mensal_tokens: null, limite_diario_usd: null }),
    getPreco: () => Promise.resolve({ id: 'p', provider: 'openai', modelo: 'modelo-x', vigente_desde: '2026-01-01', input_usd_por_milhao: 1, cached_input_usd_por_milhao: null, output_usd_por_milhao: 2 }),
    getConsumoLimites: () => Promise.resolve({ dia_usd: 0, mes_usd: 0, mes_tokens: 0 }),
    getElegibilidade: () => Promise.resolve({ encontrado: true, elegivel: true, flags: {}, modulo: 'M6_outorgas', execucao_criacao_id: EXEC, evidencias: 1, ia_sucesso_previo: false }),
    getDossie: () => Promise.resolve(dos), lerChave: () => Promise.resolve('sk-falsa-000000000000'), buscarSucessoPorHash: () => Promise.resolve(null),
    getConfigIaCarteira: () => Promise.resolve({ versao: 1, prompt: { orientacao: 'o', abordagem: 'a', criterios: 'c' } }),
    estadoLote: () => Promise.resolve({ total: 0, evento_ja_chamado: false }), atualizarTotais: () => Promise.resolve(),
    insertAuditoria: (r: unknown) => { auditoria.push(r); return Promise.resolve(); },
    insertExecucao: (r: ExecucaoNova) => {
      if (over.recusa && r.status === 'pendente') return Promise.reject(new Error(`execucao: ${over.recusa}`));
      linhas.push({ ...r, id: `x${linhas.length}` } as Linha); return Promise.resolve({ id: `x${linhas.length - 1}` });
    },
    updateExecucao: (id: string, p: ExecucaoPatch) => { Object.assign(linhas.find((l) => l.id === id)!, p); return Promise.resolve(); },
    ...(over.semRotina ? {} : { getTarefa: () => Promise.resolve(tarefa), liberarAutomatica: (...a: string[]) => { liberacoes.push(a); return Promise.resolve(); } }),
  } as unknown as Repo;
  const deps: ExecDeps = {
    repo, getEnv: (n) => (n === 'SUPABASE_SERVICE_ROLE_KEY' ? CHAVE : undefined), now: () => new Date('2026-12-30T01:30:00Z'),
    fetchFn: (() => { provedor++; return Promise.resolve(new Response('{"error":{"message":"falso"}}', { status: 500 })); }) as unknown as typeof fetch,
  };
  return { deps, linhas, liberacoes, auditoria, chamadas: () => provedor };
}
const B = `Bearer ${CHAVE}`, corpo = { tarefa_id: TAR, prompt: 'M6_ANALISE_EDITORIAL_V6' };

Deno.test('rotina: só a chave de serviço entra; nada é lido antes disso', async () => {
  const m = montar();
  for (const a of [null, '', 'Bearer ', 'Bearer outra', `Bearer ${CHAVE}x`, `Bearer ${CHAVE.slice(0, -1)}`]) assertEquals(await codigo(executarTarefa(m.deps, a, corpo)), 'nao_autenticado', String(a));
  assertEquals(await codigo(executarTarefa({ ...m.deps, getEnv: () => undefined }, 'Bearer ', corpo)), 'nao_autenticado', 'sem chave no servidor ninguém entra');
  assertEquals([m.linhas.length, m.liberacoes.length, m.chamadas()], [0, 0, 0]);
});
Deno.test('rotina: tarefa inexistente, em simulação, na fila ou de especialista não chama a IA', async () => {
  for (const t of [null, { modo: 'simulacao' }, { situacao: 'na_fila' }, { responsavel: 'especialista' }]) {
    const m = montar({ tarefa: t }); assertEquals(await codigo(executarTarefa(m.deps, B, corpo)), 'tarefa_nao_reservada'); assertEquals([m.liberacoes.length, m.chamadas()], [0, 0]);
  }
  assertEquals(await codigo(executarTarefa(montar().deps, B, { tarefa_id: 'x' })), 'dados_invalidos');
  assertEquals(await codigo(executarTarefa(montar({ semRotina: true }).deps, B, corpo)), 'rotina_indisponivel');
});
Deno.test('rotina: empresa, carteira e evento vêm da tarefa, nunca do corpo; a chamada leva reserva, tarefa e lote do dia', async () => {
  const m = montar(); await executarTarefa(m.deps, B, { ...corpo, empresa_id: u(99), carteira_id: u(98), event_id: u(97), limite_ia: 0 });
  const l = m.linhas[0]; const meta = l.metadata as Record<string, unknown>;
  assertEquals([l.empresa_id, l.carteira_id, l.event_id, l.usuario_id], [EMP, CART, EV, null]);
  assertEquals([meta.origem, meta.tarefa_id, meta.agente, meta.lote_id, meta.modelo_pedido], ['automatica', TAR, 'rotina', 'AUTO_2026-12-29', 'modelo-x']);
  const r = meta.reserva as { usd: number; tokens: number }; assertEquals(r.usd > 0 && r.tokens >= 2800, true, 'reserva pessimista');
  assertEquals([m.chamadas(), m.liberacoes], [1, [[EMP, EV, 'AUTO_2026-12-29']]]);
});
Deno.test('orçamento: recusa do banco vira bloqueio registrado, com o motivo, e o provedor não é chamado', async () => {
  for (const [erro, code, alvo, limite] of [
    ['orcamento_excedido:carteira:dia_usd', 'orcamento_excedido', 'carteira', 'dia_usd'], ['orcamento_ausente:global, empresa:-', 'orcamento_ausente', 'global, empresa', null],
    ['automatica_nao_autorizada:interrompida', 'automatica_nao_autorizada', 'interrompida', null], ['chamada_identica_em_andamento', 'chamada_identica_em_andamento', null, null]] as const) {
    const m = montar({ recusa: erro }); const r = await executarTarefa(m.deps, B, corpo); const meta = m.linhas[0].metadata as Record<string, unknown>;
    assertEquals([r.status, r.body.code, r.body.chamou_provider, m.linhas[0].status, meta.alvo, meta.limite, m.chamadas()], [429, code, false, 'bloqueado_limite', alvo, limite, 0]);
  }
});
Deno.test('provedor falhou: a linha fica como erro sem custo, e a reserva continua gravada para o orçamento contar', async () => {
  const m = montar(); await executarTarefa(m.deps, B, corpo).catch(() => null);
  assertEquals([m.linhas[0].status, m.linhas[0].custo_estimado_usd ?? null, !!(m.linhas[0].metadata as Record<string, unknown>).reserva], ['erro', null, true]);
});
Deno.test('lote do dia segue o horário de Brasília', () => { assertEquals([loteDoDia(new Date('2026-12-30T02:59:00Z')), loteDoDia(new Date('2026-12-30T03:01:00Z'))], ['AUTO_2026-12-29', 'AUTO_2026-12-30']); });
