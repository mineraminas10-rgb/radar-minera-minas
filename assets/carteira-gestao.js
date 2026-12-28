/* Metas, temas e cobertura dentro da carteira, na mesma tela das regras. Só lê e mostra; o master altera metas e temas.
   As contas vêm do banco (carteira_indicadores e carteira_reabastecimento). A tela nunca dispara coleta, IA ou publicação.
   Sem a migração 20261227 o painel avisa e o resto da carteira funciona como antes. */
(function () {
'use strict';
const $ = id => document.getElementById(id), master = () => !!perfilAtual() && perfilAtual().role === 'master';
const SITUACAO = { rascunho: 'rascunho', ativo: 'ativo', suspenso: 'suspenso' };
const METAS = [['estoque_minimo', 'Estoque mínimo de matérias prontas'], ['producao_diaria', 'Matérias novas por dia'], ['janela_dias', 'Janela da cobertura (dias)'],
  ['dias_fato_novo', 'Fato conta como novo por (dias)'], ['max_participacao_tema', 'Alerta de concentração por tema (%)'], ['max_participacao_fonte', 'Alerta de concentração por fonte (%)']];
const ALERTA = { estoque_abaixo_da_meta: 'Estoque', estoque_pouco_diverso: 'Estoque pouco variado', estoque_concentrado: 'Estoque concentrado', producao_abaixo_da_meta: 'Produção', sem_temas: 'Temas', tema_sem_monitoramento: 'Sem monitoramento', fonte_indisponivel: 'Fonte fora do ar',
  tema_nao_verificado: 'Verificação atrasada', sem_fato_novo: 'Sem fato novo', cobertura_insuficiente: 'Cobertura baixa', concentracao_de_tema: 'Concentração', concentracao_de_fonte: 'Concentração' };
const COLUNAS = 'id, chave, nome, descricao, prioridade, situacao, criterios, tema_pai_id, meta_eventos_janela, participacao_desejada, intervalo_maximo_horas';
let e = null;
const quando = v => v ? new Date(v).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', dateStyle: 'short', timeStyle: 'short' }) : 'nunca';
const vigente = x => x === e && escopoVigente(x.escopo) && carteiraSelecionada === x.carteira.id && $('gestaoCorpo');
const falta = err => ['PGRST202', 'PGRST205', '42P01', '42883'].includes(err.code) || /could not find|does not exist/i.test(err.message || '');
const lista = v => String(v).split(/[\n;]/).map(s => s.trim()).filter(Boolean);
const cartao = (n, t, d) => `<div class="regraItem" style="flex:1 1 150px;margin:0"><strong style="font-size:20px">${esc(n)}</strong><div>${esc(t)}</div><div class="sub">${esc(d)}</div></div>`;
const exigir = () => { if (!master()) throw new Error(MSG_SEM_PERMISSAO); empresaParaGravar(); if (!vigente(e)) throw new Error('A empresa ou a carteira mudou. Abra de novo.'); };

async function abrir(carteira, escopo) {
  const eu = e = { carteira, escopo }, corpo = $('gestaoCorpo');
  try {
    const [ri, rt] = await Promise.all([sb.rpc('carteira_indicadores', { p_carteira: carteira.id }),
      sb.from('carteira_temas').select(COLUNAS).eq('carteira_id', carteira.id).order('prioridade').order('nome')]);
    if (!vigente(eu)) return;
    const erro = ri.error || rt.error;
    if (erro) {
      corpo.innerHTML = '<p class="sub">' + (falta(erro) ? 'Metas e temas ainda não foram instalados neste banco (migração 20261227 pendente). O resto da carteira funciona como antes.' : 'Não consegui ler as metas: ' + esc(erro.message)) + '</p>';
      return;
    }
    eu.ind = ri.data; eu.temas = rt.data || [];
    // sem a migração 20261229 (ou se ela falhar) o painel segue sem a parte de diversidade
    const rd = await sb.rpc('carteira_estoque_diversidade', { p_carteira: carteira.id });
    if (!vigente(eu)) return;
    eu.div = rd.error ? null : rd.data;
    desenhar();
  } catch (x) { if (vigente(eu)) corpo.innerHTML = '<p class="regraErro">Não consegui abrir as metas: ' + esc(x.message || String(x)) + '</p>'; }
}
function desenhar() {
  const i = e.ind, m = i.metas, p = i.producao, corpo = $('gestaoCorpo'), dono = master(), d = e.div;
  const alertas = i.alertas.concat(d ? d.alertas.filter(a => a.tipo !== 'estoque_abaixo_da_meta') : []);
  const situacaoTema = t => !t.ultima_tentativa ? (t.regras_ligadas ? 'aguarda a primeira leitura' : t.regras ? 'regra desligada' : 'sem regra') : quando(t.ultima_verificacao) + (t.ultima_situacao === 'falha' ? ' (a última tentativa falhou)' : '');
  // subtema logo abaixo do tema a que pertence
  const filhos = pai => i.temas.filter(t => (t.tema_pai_id || null) === pai), ordem = pai => filhos(pai).flatMap(t => [t, ...ordem(t.id)]), temas = ordem(null);
  corpo.innerHTML = `<div style="display:flex;flex-wrap:wrap;gap:10px">
      ${cartao(i.estoque + ' de ' + m.estoque_minimo, 'prontas em estoque', 'mínimo desejado, não é limite')}
      ${d ? cartao(d.temas_cobertos + ' de ' + d.min_temas_estoque, 'temas com matéria pronta', 'variedade desejada no estoque') : ''}
      ${cartao(p.materias_novas + ' de ' + m.producao_diaria, 'matérias novas hoje', p.pautas_novas + ' de fato novo, ' + p.entregas_do_acervo + ' do acervo')}
      ${cartao(p.atualizacoes_materiais + p.complementacoes, 'textos atualizados hoje', p.atualizacoes_materiais + ' por fato novo, ' + p.complementacoes + ' complementados')}
      ${cartao(i.novidades_detectadas, 'novidades em processos conhecidos', 'detectadas hoje')}
      ${cartao(i.ia.chamadas, 'chamadas de IA hoje', 'custo estimado US$ ' + Number(i.ia.custo_usd).toFixed(2))}</div>
    <h4>Alertas</h4>${alertas.length ? '<ul style="margin:6px 0;padding-left:18px">' + alertas.map(a => `<li><strong>${esc(ALERTA[a.tipo] || a.tipo)}:</strong> ${esc(a.texto)}</li>`).join('') + '</ul>' : '<p class="sub">Nenhum alerta.</p>'}
    <h4>Temas (${m.janela_dias} dias)</h4>
    ${temas.length ? `<div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Tema</th><th>Prioridade</th><th>Fatos</th><th>Participação</th><th>Última leitura</th><th></th></tr></thead><tbody>${temas.map(t => `<tr>
        <td>${t.tema_pai_id ? '↳ ' : ''}${esc(t.nome)}${t.situacao === 'ativo' ? '' : ' <span class="badge">' + esc(SITUACAO[t.situacao] || t.situacao) + '</span>'}</td><td>${t.prioridade}</td>
        <td>${t.eventos_janela}${t.meta_eventos_janela ? ' de ' + t.meta_eventos_janela : ''}</td><td>${t.participacao}%${t.participacao_desejada ? ' (referência ' + t.participacao_desejada + '%)' : ''}</td>
        <td>${esc(situacaoTema(t))}</td><td>${dono ? `<button class="smallBtn" type="button" data-tema="${esc(t.id)}">Editar</button>` : ''}</td></tr>`).join('')}</tbody></table></div>
      <p class="sub">${i.eventos_sem_tema} de ${i.eventos_janela} fatos da janela não se encaixam em nenhum tema.</p>` : '<p class="sub">Nenhum tema cadastrado.</p>'}
    ${e.temas.some(t => t.situacao === 'suspenso') ? '<p class="sub">Suspensos: ' + e.temas.filter(t => t.situacao === 'suspenso').map(t => dono ? `<button class="smallBtn" type="button" data-tema="${esc(t.id)}">${esc(t.nome)}</button>` : esc(t.nome)).join(' ') + '</p>' : ''}
    ${i.fontes.length ? `<h4>Fontes</h4><div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Fonte</th><th>Fatos</th><th>Participação</th><th>Última leitura</th></tr></thead><tbody>${i.fontes.map(f => `<tr><td>${esc(f.nome)}${f.ativa ? '' : ' <span class="badge">inativa</span>'}</td><td>${f.eventos_janela}</td><td>${f.participacao}%</td><td>${esc(quando(f.ultima_leitura) + (f.ultima_situacao ? ' (' + f.ultima_situacao + ')' : ''))}</td></tr>`).join('')}</tbody></table></div>` : ''}
    <div class="actions" style="margin-top:10px"><button class="smallBtn" type="button" data-g="acervo">Ver acervo que pode virar matéria</button> <button class="smallBtn" type="button" data-g="dossies">Ver enriquecimento pendente</button>
      ${dono ? '<button class="smallBtn" type="button" data-g="metas">Alterar metas</button> <button class="smallBtn" type="button" data-g="tema">+ Novo tema</button>' : ''}</div>
    <div id="gestaoArea"></div>`;
  const area = $('gestaoArea'), faz = { acervo, dossies, metas, tema: a => tema(a, null) };
  const rodar = f => Promise.resolve().then(f).catch(x => { area.innerHTML = '<div class="regraErro">' + esc(x.message || String(x)) + '</div>'; });
  corpo.querySelectorAll('[data-g]').forEach(b => { b.onclick = () => rodar(() => faz[b.dataset.g](area)); });
  corpo.querySelectorAll('[data-tema]').forEach(b => { b.onclick = () => rodar(() => tema(area, e.temas.find(t => t.id === b.dataset.tema))); });
}
async function acervo(area) {
  const eu = e; area.innerHTML = '<p class="sub">Procurando…</p>';
  const { data, error } = await sb.rpc('carteira_reabastecimento', { p_carteira: eu.carteira.id, p_limite: 30 });
  if (!vigente(eu)) return; if (error) throw error;
  const t = data.totais;
  area.innerHTML = `<div class="regraForm"><h4>Acervo que pode virar matéria</h4><p>${t.aptos} de ${t.no_acervo} fatos têm prova e ainda não viraram matéria: ${t.aguardam_revisao_do_texto} já têm texto para revisar e ${t.sem_texto} não têm texto.</p>
    ${data.itens.length ? `<div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Fato</th><th>Tema</th><th>Prioridade</th><th>Próximo passo</th></tr></thead><tbody>${data.itens.map(x => `<tr><td>${esc(x.titulo || x.id_evento)}<div class="sub">${esc(x.id_evento)}</div></td><td>${esc(x.tema || 'sem tema')}</td><td>${esc(x.prioridade || '')}</td><td>${x.acao === 'revisar_texto_pronto' ? 'revisar o texto pronto' : 'pedir texto na aba Editorial'}</td></tr>`).join('')}</tbody></table></div>` : ''}
    <p class="sub">Temas com menos fatos aparecem primeiro. Nada foi coletado nem enviado à IA.</p></div>`;
}
async function dossies(area) {
  const eu = e; area.innerHTML = '<p class="sub">Procurando…</p>';
  const { data, error } = await sb.from('dossies_enriquecimento').select('event_id, versao, created_at, titulo:conteudo->gatilho->>titulo, lacunas:conteudo->lacunas, events!inner(id_evento, carteira_id)')
    .eq('events.carteira_id', eu.carteira.id).order('created_at', { ascending: false }).limit(300);
  if (!vigente(eu)) return; if (error) throw error;
  const vistos = new Set(), atuais = (data || []).slice().sort((a, b) => b.versao - a.versao).filter(d => !vistos.has(d.event_id) && vistos.add(d.event_id));
  const abertos = atuais.filter(d => (d.lacunas || []).length);
  area.innerHTML = `<div class="regraForm"><h4>Enriquecimento pendente</h4><p>${abertos.length} de ${atuais.length} dossiês têm pergunta em aberto.</p>${abertos.slice(0, 50).map(d => `<div class="regraItem"><strong>${esc(d.titulo || d.events.id_evento)}</strong> <span class="badge">versão ${d.versao}</span>
    <ul style="margin:6px 0;padding-left:18px">${d.lacunas.map(l => `<li>${esc(l.pergunta)} <span class="sub">${esc(l.motivo || l.estado)}</span></li>`).join('')}</ul></div>`).join('')}</div>`;
}
const campo = (id, rotulo, v, dica, tipo) => `<div class="field"><label>${esc(rotulo)}</label><input type="${tipo || 'text'}" data-c="${id}" value="${esc(v === null || v === undefined ? '' : v)}">${dica ? '<div class="sub">' + esc(dica) + '</div>' : ''}</div>`;
function formulario(area, html, salvar) {
  area.innerHTML = `<div class="regraForm">${html}<div class="regraErros"></div><button class="smallBtn" type="button" data-ok>Salvar</button> <button class="smallBtn" type="button" data-nao>Cancelar</button></div>`;
  const v = k => area.querySelector(`[data-c="${k}"]`).value.trim();
  area.querySelector('[data-nao]').onclick = () => { area.innerHTML = ''; };
  area.querySelector('[data-ok]').onclick = async b => {
    b.target.disabled = true;
    try { exigir(); await salvar(v); await abrir(e.carteira, e.escopo); }
    catch (x) { b.target.disabled = false; area.querySelector('.regraErros').innerHTML = '<div class="regraErro">Não salvei: ' + esc(x.code === '23505' ? 'já existe tema com esta chave' : x.message || String(x)) + '</div>'; }
  };
}
const inteiro = (v, nome, min, max, vazio) => { if (v === '' && vazio) return null; const n = Number(v); if (!Number.isInteger(n) || v === '' || n < min || n > max) throw new Error(`${nome}: número inteiro de ${min} a ${max}`); return n; };
function metas(area) {
  // o mínimo de temas só aparece quando o banco já o aceita (migração 20261229)
  const m = { ...e.ind.metas, ...(e.div ? { min_temas_estoque: e.div.min_temas_configurado } : {}) }, METAS_BANCO = e.div ? [...METAS, ['min_temas_estoque', 'Temas diferentes no estoque']] : METAS;
  const LIM = { min_temas_estoque: [1, 50], estoque_minimo: [0, 1000], producao_diaria: [0, 1000], janela_dias: [1, 365], dias_fato_novo: [1, 90], max_participacao_tema: [1, 100], max_participacao_fonte: [1, 100] };
  formulario(area, `<h4>Metas de ${esc(e.carteira.nome)}</h4><p class="sub">Salvar cria uma versão nova; a anterior fica guardada. Meta abaixo do esperado gera alerta e nunca dispara coleta nem IA.</p>
    <div class="row3">${METAS_BANCO.map(([k, t]) => campo(k, t, m[k], '', 'number')).join('')}</div>${campo('observacao', 'Motivo da mudança', '')}`, async v => {
    const p = Object.fromEntries(METAS_BANCO.map(([k, t]) => [k, inteiro(v(k), t, ...LIM[k])]));
    const { error } = await sb.rpc('carteira_metas_salvar', { p_carteira: e.carteira.id, p_metas: { ...p, observacao: v('observacao') || null } });
    if (error) throw error;
  });
}
function tema(area, t) {
  const c = (t || {}).criterios || {}, pais = e.temas.filter(x => !x.tema_pai_id && (!t || x.id !== t.id)), sel = (id, ops, v) => `<select data-c="${id}">${ops.map(([k, n]) => `<option value="${esc(k)}" ${k === (v || '') ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select>`;
  const temFilho = t && e.temas.some(x => x.tema_pai_id === t.id);
  formulario(area, `<h4>${t ? 'Editar ' + esc(t.nome) : 'Novo tema'}</h4><p class="sub">O tema mede cobertura. Ele não filtra a coleta e não muda a carteira de nenhum fato.</p>
    <div class="row3">${campo('nome', 'Nome', t && t.nome)}${t ? `<div class="field"><label>Chave</label><input type="text" data-c="chave" value="${esc(t.chave)}" disabled></div>` : campo('chave', 'Chave', '', 'fixa, ex.: licencas-ambientais')}
      <div class="field"><label>Subtema de</label>${sel('pai', [['', 'nenhum'], ...(temFilho ? [] : pais.map(x => [x.id, x.nome]))], t && t.tema_pai_id)}</div></div>
    <div class="row3">${campo('prioridade', 'Prioridade (1 é a mais alta, até 5)', t ? t.prioridade : 3, '', 'number')}${campo('intervalo', 'Máximo sem verificar (horas)', t ? t.intervalo_maximo_horas : 72, '', 'number')}<div class="field"><label>Situação</label>${sel('situacao', Object.entries(SITUACAO), t ? t.situacao : 'rascunho')}</div></div>
    <div class="row3">${campo('meta', 'Fatos desejados na janela', t && t.meta_eventos_janela, 'opcional', 'number')}${campo('desejada', 'Participação desejada (%)', t && t.participacao_desejada, 'referência, não é cota', 'number')}</div>
    ${campo('termos', 'Termos', (c.termos || []).join('; '), 'separados por ponto e vírgula; basta um aparecer no fato')}
    <div class="row3">${campo('tipos', 'Tipos de evento', (c.tipos_evento || []).join('; '))}${campo('modulos', 'Módulos', (c.modulos || []).join('; '))}</div>${campo('descricao', 'Descrição', t && t.descricao)}`, async v => {
    if (!v('nome')) throw new Error('dê um nome ao tema');
    if (!/^[a-z0-9][a-z0-9-]{2,79}$/.test(v('chave'))) throw new Error('chave: 3 a 80 caracteres, minúsculas, números e hífen');
    const crit = Object.fromEntries([['termos', 'termos'], ['tipos_evento', 'tipos'], ['modulos', 'modulos']].map(([k, i]) => [k, lista(v(i))]).filter(x => x[1].length));
    const linha = { nome: v('nome'), descricao: v('descricao') || null, tema_pai_id: v('pai') || null, situacao: v('situacao'), prioridade: inteiro(v('prioridade'), 'Prioridade', 1, 5), criterios: crit,
      intervalo_maximo_horas: inteiro(v('intervalo'), 'Máximo sem verificar', 1, 8760), meta_eventos_janela: inteiro(v('meta'), 'Fatos desejados', 0, 100000, true), participacao_desejada: inteiro(v('desejada'), 'Participação desejada', 0, 100, true) };
    const q = t ? sb.from('carteira_temas').update(linha).eq('id', t.id) : sb.from('carteira_temas').insert({ ...linha, chave: v('chave'), carteira_id: e.carteira.id, empresa_id: clienteSelecionado });
    const { data, error } = await q.select('id');
    if (error) throw error;
    if (!data || !data.length) throw new Error(MSG_SEM_PERMISSAO);
  });
}
window.CarteiraGestao = { abrir };
})();
