// Ligação do executar-ai com o mundo real (Deno + Supabase): repositório, usuário e dependências.
// SUPABASE_URL, SUPABASE_ANON_KEY e SUPABASE_SERVICE_ROLE_KEY são injetadas automaticamente
// pelo Supabase nas Edge Functions — a service role NUNCA sai do servidor.
import { createClient } from 'npm:@supabase/supabase-js@2';
import type { ExecDeps } from './executar.ts';
import type {
  ApiConfig, AuditoriaNova, ConsumoLimites, Dossie, Elegibilidade, Empresa, ExecucaoNova, ExecucaoPatch, GetUser, Perfil, Preco, Repo, TarefaIA,
} from './types.ts';

export const getEnv = (n: string) => Deno.env.get(n);

export function admin() {
  const url = getEnv('SUPABASE_URL');
  const key = getEnv('SUPABASE_SERVICE_ROLE_KEY');
  if (!url || !key) throw new Error('Ambiente do Supabase incompleto.');
  return createClient(url, key, { auth: { persistSession: false, autoRefreshToken: false } });
}

export const falha = (ctx: string, e: { message?: string } | null) => { if (e) throw new Error(`${ctx}: ${e.message}`); };
export const n = (v: unknown) => (v === null || v === undefined ? null : Number(v));

export function criarRepo(db = admin()): Repo & { getElegibilidades(eventIds: string[]): Promise<Elegibilidade[]> } {
  return {
    async getPerfil(userId) {
      const { data, error } = await db.from('usuarios_perfil').select('id, role, nome, ativo').eq('id', userId).maybeSingle();
      falha('perfil', error); return (data as Perfil | null) ?? null;
    },
    async getEmpresasDoUsuario(userId) {
      const { data, error } = await db.from('usuario_empresas').select('empresa_id').eq('usuario_id', userId).eq('ativo', true);
      falha('vinculos', error); return (data ?? []).map((r) => String(r.empresa_id).toLowerCase());
    },
    async getEmpresa(id) {
      const { data, error } = await db.from('empresas').select('id, nome, slug, ativa').eq('id', id).maybeSingle();
      falha('empresa', error); return (data as Empresa | null) ?? null;
    },
    async getCarteira(id) {
      const { data, error } = await db.from('carteiras').select('id, empresa_id, ativa').eq('id', id).maybeSingle();
      falha('carteira', error);
      return data ? { id: String(data.id), empresa_id: String(data.empresa_id), ativa: data.ativa !== false } : null;
    },
    async getEvento(id) {
      const { data, error } = await db.from('events').select('id, empresa_id, carteira_id').eq('id', id).maybeSingle();
      falha('evento', error);
      return data ? { id: String(data.id), empresa_id: String(data.empresa_id), carteira_id: data.carteira_id ? String(data.carteira_id) : null } : null;
    },
    async getConsulta(id) {
      const { data, error } = await db.from('execucoes').select('id, empresa_id, carteira_id').eq('id', id).maybeSingle();
      falha('execucao', error);
      return data ? { id: String(data.id), empresa_id: String(data.empresa_id), carteira_id: data.carteira_id ? String(data.carteira_id) : null } : null;
    },
    async getConfig(empresaId, provider) {
      const { data, error } = await db.from('empresa_api_config').select('*').eq('empresa_id', empresaId).eq('provider', provider).maybeSingle();
      falha('config', error);
      if (!data) return null;
      return { ...data, limite_mensal_usd: n(data.limite_mensal_usd), limite_mensal_tokens: n(data.limite_mensal_tokens), limite_diario_usd: n(data.limite_diario_usd) } as ApiConfig;
    },
    async getPreco(provider, modelo, em) {
      const { data, error } = await db.from('api_model_pricing').select('*').eq('provider', provider).eq('modelo', modelo).eq('ativo', true)
        .lte('vigente_desde', em.toISOString()).order('vigente_desde', { ascending: false }).limit(1);
      falha('preco', error);
      const p = data?.[0];
      return p ? ({ ...p, input_usd_por_milhao: Number(p.input_usd_por_milhao), output_usd_por_milhao: Number(p.output_usd_por_milhao), cached_input_usd_por_milhao: n(p.cached_input_usd_por_milhao) } as Preco) : null;
    },
    async getConsumoLimites(empresaId): Promise<ConsumoLimites> {
      const { data, error } = await db.rpc('consumo_limites_empresa', { p_empresa_id: empresaId });
      falha('consumo', error);
      const r = Array.isArray(data) ? data[0] : data;
      return { dia_usd: Number(r?.dia_usd ?? 0), mes_usd: Number(r?.mes_usd ?? 0), mes_tokens: Number(r?.mes_tokens ?? 0) };
    },
    async insertExecucao(row: ExecucaoNova) {
      const { data, error } = await db.from('api_execucoes').insert(row).select('id').single();
      falha('execucao', error); return { id: data!.id as string };
    },
    async updateExecucao(id: string, patch: ExecucaoPatch) {
      const { error } = await db.from('api_execucoes').update(patch).eq('id', id);
      falha('execucao', error);
    },
    async buscarSucessoPorHash(empresaId: string, hashChamada: string) {
      const { data, error } = await db.from('api_execucoes')
        .select('id, modelo, resposta_texto, input_tokens, cached_input_tokens, output_tokens, reasoning_tokens, total_tokens, custo_estimado_usd')
        .eq('empresa_id', empresaId).eq('hash_chamada', hashChamada).eq('status', 'sucesso')
        .order('created_at', { ascending: false }).limit(1);
      falha('execucao', error);
      const r = (data ?? [])[0];
      if (!r) return null;
      return {
        id: r.id as string, modelo: (r.modelo as string) ?? null, resposta_texto: (r.resposta_texto as string) ?? null,
        input_tokens: Number(r.input_tokens), cached_input_tokens: Number(r.cached_input_tokens), output_tokens: Number(r.output_tokens),
        reasoning_tokens: Number(r.reasoning_tokens), total_tokens: Number(r.total_tokens),
        custo_estimado_usd: r.custo_estimado_usd == null ? null : Number(r.custo_estimado_usd),
      };
    },
    async getElegibilidade(eventId) {
      const { data, error } = await db.rpc('ia_elegibilidade_evento_para_ia', { p_event_id: eventId });
      falha('elegibilidade', error);
      const r = (data ?? {}) as Record<string, unknown>;
      return { ...r, encontrado: r.encontrado === true, elegivel: r.elegivel === true, flags: (r.flags ?? {}) as Record<string, boolean> } as Elegibilidade;
    },
    async getElegibilidades(eventIds: string[]) {
      const { data, error } = await db.rpc('ia_elegibilidade_eventos_para_ia', { p_event_ids: eventIds });
      falha('elegibilidade_lote', error);
      const rows = (Array.isArray(data) ? data : []) as Elegibilidade[];
      const candidatos = rows.filter(x => x.encontrado && x.elegivel && x.ia_sucesso_previo === true && Number(x.evidencias || 0) > 0);
      if (!candidatos.length) return rows;
      const ids = candidatos.map(x => x.event_id).filter((x): x is string => !!x);
      const [hist, evs, tentativas] = await Promise.all([
        db.from('api_execucoes').select('event_id, versao_prompt, resposta_texto, data_inicio')
          .in('event_id', ids).eq('operacao', 'analise_editorial').eq('status', 'sucesso').order('data_inicio', { ascending: false }),
        db.from('events').select('id, status_editorial, pre_release').in('id', ids),
        db.from('api_execucoes').select('event_id').in('event_id', ids).eq('operacao', 'analise_editorial')
          .eq('metadata->>reanalisar_v3_sem_rascunho', 'true'),
      ]);
      falha('historico_ia_v3', hist.error); falha('eventos_reanalise_v3', evs.error); falha('tentativas_reanalise', tentativas.error);
      const tentados = new Set((tentativas.data ?? []).map(x => String(x.event_id)));
      const latest = new Map<string, Record<string, unknown>>();
      for (const x of hist.data ?? []) if (!latest.has(String(x.event_id))) latest.set(String(x.event_id), x as Record<string, unknown>);
      const events = new Map((evs.data ?? []).map(x => [String(x.id), x]));
      return rows.map(x => {
        const id = String(x.event_id || ''); const prev = latest.get(id); const ev = events.get(id);
        let j: Record<string, unknown> | null = null;
        try { j = JSON.parse(String(prev?.resposta_texto || '')) as Record<string, unknown>; } catch { /* resposta inválida não pode ser migrada */ }
        const pa = j?.proposta_abordagem as Record<string, unknown> | undefined;
        const promptMigravel = /_V[34]$/.test(String(prev?.versao_prompt || ''));
        const semRascunho = !String(pa?.rascunho_pre_release || '').trim();
        const statusAberto = ['novo', 'em_apuracao'].includes(String(ev?.status_editorial || ''));
        return { ...x, reanalisar_v3_sem_rascunho: Boolean(x.elegivel && promptMigravel && semRascunho && statusAberto && !String(ev?.pre_release || '').trim() && !tentados.has(id)) };
      });
    },
    async podeReanalisarV3SemRascunho(eventId) {
      const [h, e, tentativas] = await Promise.all([
        db.from('api_execucoes').select('versao_prompt, resposta_texto').eq('event_id', eventId).eq('operacao', 'analise_editorial').eq('status', 'sucesso').order('data_inicio', { ascending: false }).limit(1),
        db.from('events').select('status_editorial, pre_release').eq('id', eventId).maybeSingle(),
        db.from('api_execucoes').select('id').eq('event_id', eventId).eq('operacao', 'analise_editorial')
          .eq('metadata->>reanalisar_v3_sem_rascunho', 'true').limit(1),
      ]);
      falha('historico_ia_v3', h.error); falha('eventos_reanalise_v3', e.error); falha('tentativas_reanalise', tentativas.error);
      if ((tentativas.data ?? []).length) return false;
      const prev = h.data?.[0]; let j: Record<string, unknown> | null = null;
      try { j = JSON.parse(String(prev?.resposta_texto || '')) as Record<string, unknown>; } catch { return false; }
      const pa = j?.proposta_abordagem as Record<string, unknown> | undefined;
      return /_V[34]$/.test(String(prev?.versao_prompt || '')) && !String(pa?.rascunho_pre_release || '').trim()
        && ['novo', 'em_apuracao'].includes(String(e.data?.status_editorial || '')) && !String(e.data?.pre_release || '').trim();
    },
    async getDossie(eventId) {
      const { data, error } = await db.rpc('ia_dossie_evento', { p_event_id: eventId, p_max_evidencias: 12 });
      falha('dossie', error);
      return (data as Dossie | null) ?? null;
    },
    async getConfigIaCarteira(empresaId, carteiraId, modulo) {
      const { data, error } = await db.from('carteira_ia').select('versao, prompt')
        .eq('empresa_id', empresaId).eq('carteira_id', carteiraId).eq('modulo', modulo).eq('vigente', true).maybeSingle();
      falha('carteira_ia', error);
      return data ? { versao: Number(data.versao), prompt: data.prompt } : null;
    },
    async estadoLote(empresaId, loteId, eventId) {
      const base = () => db.from('api_execucoes').select('id', { count: 'exact', head: true })
        .eq('empresa_id', empresaId).eq('metadata->>lote_id', loteId).in('status', ['pendente', 'sucesso', 'erro']);
      const t = await base(); falha('lote', t.error);
      let jaChamado = false;
      if (eventId) { const e = await base().eq('event_id', eventId); falha('lote', e.error); jaChamado = (e.count ?? 0) > 0; }
      return { total: t.count ?? 0, evento_ja_chamado: jaChamado };
    },
    async getTarefa(id) {
      const { data, error } = await db.from('producao_tarefas').select('id, empresa_id, carteira_id, event_id, responsavel, modo, situacao, events(execucao_criacao_id, modulo)').eq('id', id).maybeSingle();
      falha('tarefa', error);
      if (!data) return null;
      const { events, ...t } = data as unknown as TarefaIA & { events: { execucao_criacao_id: string | null; modulo: string | null } | null };
      return { ...t, execucao_criacao_id: events?.execucao_criacao_id ?? null, modulo: events?.modulo ?? null };
    },
    async liberarAutomatica(empresaId, eventId, loteId) {
      const { error } = await db.from('operacao_liberacoes').upsert({
        empresa_id: empresaId, event_id: eventId, lote_id: loteId, etapa: 'ia', liberado: true, liberado_por: null,
        liberado_em: new Date().toISOString(), revogado_por: null, revogado_em: null,
      }, { onConflict: 'empresa_id,event_id,lote_id,etapa' });
      falha('liberacao', error);
    },
    async atualizarTotais(execucaoId) {
      const { error } = await db.rpc('ia_totais_atualizar', { p_execucao_id: execucaoId });
      falha('totais', error);
    },
    async lerChave(nome) {
      const { data, error } = await db.rpc('api_chave_ler', { p_nome: nome });
      falha('cofre', error); return typeof data === 'string' && data ? data : null;
    },
    async insertAuditoria(row: AuditoriaNova) {
      const { error } = await db.from('admin_auditoria').insert(row);
      falha('auditoria', error);
    },
  };
}

export function criarGetUser(db = admin()): GetUser {
  return async (jwt) => {
    const { data, error } = await db.auth.getUser(jwt);
    if (error || !data?.user) return null;
    const am = (data.user.app_metadata ?? {}) as Record<string, unknown>;
    return { id: data.user.id, email: data.user.email ?? null, deve_trocar_senha: am.must_change_password === true };
  };
}

export function depsProducao(repo: Repo = criarRepo()): ExecDeps {
  return { repo, getEnv, fetchFn: fetch, now: () => new Date() };
}
