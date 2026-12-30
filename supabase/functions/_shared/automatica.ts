// Chamada de IA feita pela rotina diária, sem pessoa na tela. O corpo diz só QUAL tarefa: empresa, carteira, evento e
// módulo vêm do banco. A autorização de verdade é do banco (trava em api_execucoes): carteira em piloto, tarefa reservada,
// uma chamada por tarefa e orçamento global, da empresa e da carteira.
import type { Chamador } from './autorizacao.ts';
import { HttpError, isUuid } from './errors.ts';
import { executarIA } from './executar.ts';
import type { ExecDeps, ExecResultado } from './executar.ts';
import { LIMITE_MAX_LOTE, moduloCurto } from './analise.ts';

// comparação que não revela, pelo tempo, onde as chaves começam a diferir
function mesmaChave(a: string, b: string): boolean {
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let d = x.length ^ y.length;
  for (let i = 0; i < x.length; i++) d |= x[i] ^ (y[i % (y.length || 1)] ?? 0);
  return d === 0;
}

export const loteDoDia = (agora: Date) =>
  `AUTO_${new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit' }).format(agora)}`;

export async function executarTarefa(deps: ExecDeps, authorization: string | null, body: Record<string, unknown>): Promise<ExecResultado> {
  const chave = deps.getEnv('SUPABASE_SERVICE_ROLE_KEY') ?? '';
  const veio = /^Bearer\s+(.+)$/i.exec(authorization ?? '')?.[1]?.trim() ?? '';
  if (chave.length < 20 || !mesmaChave(veio, chave)) throw new HttpError(401, 'nao_autenticado', 'Rotina não reconhecida.');
  if (!isUuid(body.tarefa_id)) throw new HttpError(400, 'dados_invalidos', 'tarefa_id inválido.');
  if (!deps.repo.getTarefa || !deps.repo.liberarAutomatica) throw new HttpError(501, 'rotina_indisponivel', 'Rotina automática não instalada.');
  const t = await deps.repo.getTarefa(body.tarefa_id);
  if (!t || t.responsavel !== 'ia' || t.modo !== 'piloto' || t.situacao !== 'em_execucao') throw new HttpError(409, 'tarefa_nao_reservada', 'A tarefa não está reservada para a IA.');
  const lote = loteDoDia(deps.now());
  await deps.repo.liberarAutomatica(t.empresa_id, t.event_id, lote);
  // papel de master só para passar pelas travas da operação assistida; não há usuário e nada é gravado em nome de alguém
  const ch: Chamador = { userId: '', email: null, perfil: { id: '', role: 'master', nome: 'Rotina diária', ativo: true }, deveTrocarSenha: false, empresas: [] };
  return await executarIA(deps, ch, {
    empresa_id: t.empresa_id, carteira_id: t.carteira_id, event_id: t.event_id, execucao_id: t.execucao_criacao_id, modulo: moduloCurto(t.modulo),
    operacao: 'analise_editorial', prompt: body.prompt, motivo_chamada: 'producao automatica', usar_api_real: true, limite_ia: LIMITE_MAX_LOTE,
  }, { automatica: { tarefa_id: t.id, agente: 'rotina', lote_id: lote } });
}
