// Handler HTTP da função executar-ai, isolado de propósito: é a única função que toca a chave da API,
// então o pacote publicado dela leva o MENOR código possível (sem criação de usuários, senhas, etc.).
import { autenticar } from './autorizacao.ts';
import { HttpError } from './errors.ts';
import { corsHeaders, json, lerJson, respostaDeErro } from './http.ts';
import { executarIA } from './executar.ts';
import { consultarElegibilidade } from './analise.ts';
import type { ExecDeps } from './executar.ts';
import { executarTarefa } from './automatica.ts';
import type { GetUser } from './types.ts';
import { admin } from './prod_repo.ts';
import { LOTE_PILOTO_ID } from './analise.ts';

// executar-ai (somente master nas operações assistidas; admin nas demais, só na própria empresa)
export function criarHandlerExecutarAi(deps: ExecDeps, getUser: GetUser) {
  return async (req: Request): Promise<Response> => {
    const cors = corsHeaders(deps.getEnv);
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
    try {
      if (req.method !== 'POST') throw new HttpError(405, 'metodo_invalido', 'Use POST.');
      // rotina diária: não há usuário. Vale a chave de serviço e uma tarefa reservada; o resto do corpo é ignorado
      if (req.headers.get('x-radar-rotina') === '1') {
        const r = await executarTarefa(deps, req.headers.get('authorization'), await lerJson(req));
        return json(r.status, r.body, cors);
      }
      const ch = await autenticar(deps.repo, getUser, req);
      const body = await lerJson(req);
      if (body.acao === 'elegibilidade') return json(200, await consultarElegibilidade(deps.repo, ch, body), cors);

      // Liberação manual da IA: o painel só envia a operação real depois da confirmação humana.
      // Persistimos essa decisão ANTES da chamada; o trigger do banco exige a linha de liberação.
      if (body.operacao === 'analise_editorial' && body.usar_api_real === true && ch.perfil.role === 'master'
          && typeof body.empresa_id === 'string' && typeof body.event_id === 'string') {
        const db = admin();
        const { error } = await db.from('operacao_liberacoes').upsert({
          empresa_id: body.empresa_id.toLowerCase(),
          event_id: body.event_id.toLowerCase(),
          lote_id: LOTE_PILOTO_ID,
          etapa: 'ia',
          liberado: true,
          liberado_por: ch.userId,
          liberado_em: new Date().toISOString(),
          revogado_por: null,
          revogado_em: null,
        }, { onConflict: 'empresa_id,event_id,lote_id,etapa' });
        if (error) throw new HttpError(409, 'falha_liberacao_manual', 'Não foi possível registrar a liberação manual da IA.');
      }

      const r = await executarIA(deps, ch, body);
      return json(r.status, r.body, cors);
    } catch (e) {
      return respostaDeErro(e, cors);
    }
  };
}
