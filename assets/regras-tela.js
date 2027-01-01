/* Regras de coleta dentro da carteira: listar, cadastrar, versionar, homologar, ligar, desligar, simular e auditar.
   Usa o que index.html já define (sb, esc, clienteSelecionado, escopoAtual...). Quem autoriza é o banco (RLS, triggers e
   regra_ativar); aqui só se esconde o que o perfil não pode fazer. A tela nunca dispara coleta nem IA. */
(function () {
'use strict';
const M = window.RegrasMotor;
const STATUS = { rascunho: 'Rascunho', em_homologacao: 'Em homologação', homologada: 'Homologada', suspensa: 'Suspensa', obsoleta: 'Obsoleta' };
const NOME_DIA = { seg: 'Seg', ter: 'Ter', qua: 'Qua', qui: 'Qui', sex: 'Sex', sab: 'Sáb', dom: 'Dom' };
const COND = [['termos', 'contém algum destes termos'], ['todos', 'contém todos estes termos'], ['igual', 'é igual a um destes'], ['minimo', 'valor a partir de'],
  ['maximo', 'valor até'], ['preenchido', 'está preenchido'], ['vazio', 'está vazio']];
const LISTAS = [['incluir', 'Só entra se (todas)', null], ['excluir', 'Fica de fora se (qualquer uma)', null], ['gatilhos', 'Somam pontos', 'pontos'],
  ['redutores', 'Tiram pontos (valor negativo)', 'pontos'], ['tetos', 'Limitam a nota ao máximo de', 'maximo'], ['pisos', 'Garantem nota mínima de', 'minimo']];
const COLUNAS = 'id, nome, chave, versao, ativo, status_homologacao, fonte_id, carteira_id, tipo_evento, config_json, observacoes, homologada_em, updated_at';
let catalogo = null, estado = null;
const bases = {}, $ = id => document.getElementById(id);
const master = () => !!perfilAtual() && perfilAtual().role === 'master';
const clonar = o => JSON.parse(JSON.stringify(o)), bonito = o => JSON.stringify(o, null, 2);
const linhas = v => String(v).split(/[\n;]/).map(s => s.trim()).filter(Boolean);
const dataHora = v => v ? new Date(v).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' }) : 'nunca';
const vigente = () => escopoVigente(estado.escopo) && carteiraSelecionada === estado.carteira.id && $('regrasCorpo');

async function arquivo(caminho) {
  const r = await fetch(caminho, { cache: 'no-cache' });
  if (!r.ok) throw new Error('não consegui ler ' + caminho + ' (' + r.status + ')');
  return r.json();
}
async function baseDo(adaptador) {
  const tema = catalogo[adaptador] && catalogo[adaptador].tipo !== 'generico' ? catalogo[adaptador].tema : null;
  if (!tema) return null;
  return bases[tema] || (bases[tema] = await arquivo('cartas/base/' + tema + '.json'));
}

// -- lista ------------------------------------------------------------------------------------------------------
async function abrir(carteira, escopo) {
  estado = { carteira, escopo };
  const corpo = $('regrasCorpo');
  try {
    if (!M) throw new Error('arquivo assets/regras-motor.js não carregou');
    catalogo = catalogo || (await arquivo('coletores/comum/adaptadores.json')).adaptadores;
    const emp = clienteSelecionado;
    const [rr, rf, rc, re] = await Promise.all([
      sb.from('regras_evento').select(COLUNAS).in('carteira_id', carteirasCache.map(c => c.id)).order('nome').order('versao', { ascending: false }),
      sb.from('carteira_fontes').select('source_id, finalidade, sources(id, id_fonte, nome, url_base, ativa)').eq('carteira_id', carteira.id).eq('empresa_id', emp),
      Promise.all(Object.keys(catalogo).map(a => baseDo(a))),
      sb.from('execucoes').select('id, inicio, status_final, totais').eq('empresa_id', emp).eq('carteira_id', carteira.id).not('totais->regra', 'is', null).order('inicio', { ascending: false }).limit(200),
    ]);
    if (!vigente()) return;
    if (rr.error) {
      const falta = rr.error.code === '42703' || /does not exist/i.test(rr.error.message || '');
      corpo.innerHTML = '<p class="sub">' + (falta ? 'As regras por carteira ainda não foram instaladas neste banco (migração 20261226 pendente). A coleta continua pelas cartas, como hoje.'
        : 'Não consegui ler as regras: ' + esc(rr.error.message)) + '</p>';
      return;
    }
    if (rf.error) throw rf.error;
    const doTodo = rr.data || [];
    estado.regras = doTodo.filter(r => r.carteira_id === carteira.id);
    estado.filtros = doTodo.filter(r => (catalogo[r.config_json.adaptador] || {}).tipo === 'filtro');
    estado.fontes = (rf.data || []).filter(f => f.sources).map(f => ({ ...f.sources, finalidade: f.finalidade }));
    estado.execucoes = re.error ? [] : (re.data || []);
    await listar();
  } catch (e) { if (vigente()) corpo.innerHTML = '<p class="sub" style="color:#b42318">Não consegui abrir as regras: ' + esc(e.message || String(e)) + '</p>'; }
}
async function errosDaRegra(r) {
  const erros = M.errosConfig(r.config_json, catalogo, await baseDo(r.config_json.adaptador));
  const f = estado.fontes.find(x => x.id === r.fonte_id), item = catalogo[r.config_json.adaptador];
  if (!f) erros.push('a fonte da regra não está autorizada nesta carteira');
  else {
    if (!['coleta', 'ambos'].includes(f.finalidade)) erros.push('a fonte está na carteira só para validação; não pode iniciar coleta');
    if (f.ativa !== true) erros.push('a fonte está inativa no cadastro');
    if (item && item.url_fonte && item.url_fonte !== f.url_base) erros.push('este adaptador lê ' + item.url_fonte + ', outra fonte');
    const cap = (item && item.tipo === 'generico' && r.config_json.captura) || {}, urls = [cap.url, (cap.expandir || {}).url, ...(Array.isArray(cap.mais_urls) ? cap.mais_urls : [])].filter(Boolean);
    for (const url of urls) { try { if (new URL(url).hostname !== new URL(f.url_base).hostname) erros.push('o endereço da captura não é do site da fonte'); } catch (e) { erros.push('endereço da captura inválido'); } }
  }
  if (r.config_json.usa_filtro && !estado.filtros.some(x => x.chave === r.config_json.usa_filtro)) erros.push('não há regra de filtro com a chave ' + r.config_json.usa_filtro + ' nesta empresa');
  return erros;
}
async function listar() {
  const corpo = $('regrasCorpo'), porChave = {};
  estado.regras.forEach(r => (porChave[r.chave] = porChave[r.chave] || []).push(r));
  const blocos = [];
  for (const versoes of Object.values(porChave)) {
    const r = versoes.find(v => v.ativo) || versoes[0], erros = await errosDaRegra(r), ex = estado.execucoes.find(e => e.totais.regra.id === r.id);
    const f = estado.fontes.find(x => x.id === r.fonte_id), item = catalogo[r.config_json.adaptador] || {};
    blocos.push(`<div class="regraItem" data-chave="${esc(r.chave)}">
      <div><strong>${esc(r.nome)}</strong> <span class="badge">versão ${r.versao}</span>
        <span class="badge">${esc(STATUS[r.status_homologacao] || r.status_homologacao)}</span>
        <span class="badge ${r.ativo ? 'regraLigada' : ''}">${r.ativo ? 'ligada' : 'desligada'}</span></div>
      <div class="sub">${esc(item.rotulo || r.config_json.adaptador)} · fonte: ${esc(f ? f.nome : 'não autorizada')}</div>
      <div class="sub">${((r.config_json.execucao || {}).dias_semana || []).map(d => NOME_DIA[d] || esc(d)).join(', ') || 'não coleta sozinha'} · última execução: ${ex ? esc(dataHora(ex.inicio) + ' (' + ex.status_final + ')') : 'nunca'}</div>
      ${erros.length ? '<div class="regraErro">Não pode rodar: ' + erros.slice(0, 4).map(esc).join('; ') + (erros.length > 4 ? '; e mais ' + (erros.length - 4) : '') + '</div>' : ''}
      <div class="actions">${(master() ? [['editar', versaoPresa(r) ? 'Nova versão' : 'Editar'], ['status', 'Mudar situação'], r.ativo ? ['desligar', 'Desligar'] : ['ligar', 'Ligar'], ['copiar', 'Usar em outra carteira']] : [])
        .concat([['simular', 'Simular'], ['historico', 'Histórico']]).map(([a, t]) => `<button type="button" data-regra="${r.id}" data-acao="${a}">${t}</button>`).join('')}</div>
      <div class="regraArea"></div></div>`);
  }
  if (!vigente()) return;
  corpo.innerHTML = (blocos.join('') || '<p class="sub">Nenhuma regra nesta carteira. Sem regra ligada, o Radar não coleta nada para ela pelo novo fluxo.</p>')
    + (master() ? '<button class="smallBtn" type="button" id="btnNovaRegra">+ Nova regra</button><div id="novaRegraArea"></div>' : '');
  corpo.querySelectorAll('[data-acao]').forEach(b => b.addEventListener('click', () => agir(b)));
  if ($('btnNovaRegra')) $('btnNovaRegra').addEventListener('click', () => formulario($('novaRegraArea'), null));
}
const versaoPresa = r => r.ativo || !!r.homologada_em;
function agir(b) {
  const r = estado.regras.find(x => x.id === b.dataset.regra), area = b.closest('.regraItem').querySelector('.regraArea');
  if (!r) return;
  const faz = { editar: () => formulario(area, r), status: () => situacao(area, r), ligar: () => ligar(area, r), desligar: () => desligar(area, r),
    copiar: () => copiar(area, r), simular: () => simulacao(area, r), historico: () => historico(area, r) }[b.dataset.acao];
  Promise.resolve(faz()).catch(e => aviso(area, e.message || String(e), true));
}
function aviso(area, texto, erro) {
  let p = area.querySelector('.regraAviso');
  if (!p) { p = document.createElement('p'); p.className = 'regraAviso'; area.prepend(p); }
  p.style.color = erro ? '#b42318' : '#157a3d'; p.textContent = texto;
}
const recarregar = () => abrir(estado.carteira, estado.escopo);
function exigirGravacao() { if (!master()) throw new Error(MSG_SEM_PERMISSAO); empresaParaGravar(); if (!vigente()) throw new Error('A empresa ou a carteira mudou. Abra de novo.'); }
async function atualizar(id, campos) {
  exigirGravacao();
  const { data, error } = await sb.from('regras_evento').update(campos).eq('id', id).select('id');
  if (error) throw error;
  if (!data || !data.length) throw new Error(MSG_SEM_PERMISSAO);
}
/* Confirmação na própria tela: diz o que muda e como voltar atrás. */
function confirmar(area, texto, rotulo, faz) {
  area.innerHTML = `<div class="regraForm"><p>${esc(texto)}</p><button class="smallBtn" type="button" data-sim>${esc(rotulo)}</button> <button class="smallBtn" type="button" data-nao>Cancelar</button></div>`;
  area.querySelector('[data-nao]').onclick = () => { area.innerHTML = ''; };
  area.querySelector('[data-sim]').onclick = async ev => { ev.target.disabled = true; try { await faz(); await recarregar(); } catch (e) { ev.target.disabled = false; aviso(area, e.message || String(e), true); } };
}
async function ligar(area, r) {
  const erros = await errosDaRegra(r);
  if (erros.length) throw new Error('Corrija antes de ligar: ' + erros.join('; '));
  if (r.status_homologacao !== 'homologada') throw new Error('Só regra homologada pode ser ligada. Use "Mudar situação" depois da conferência.');
  confirmar(area, 'A regra passa a coletar nos dias marcados, quando o fluxo novo estiver ligado. Se houver outra versão ligada, ela é desligada na mesma operação. Para voltar atrás, use "Desligar" ou ligue a versão anterior no histórico.',
    'Ligar versão ' + r.versao, () => ativarNoBanco(r.id));
}
async function ativarNoBanco(id) { exigirGravacao(); const { error } = await sb.rpc('regra_ativar', { p_regra_id: id }); if (error) throw error; }
function desligar(area, r) { confirmar(area, 'A regra para de coletar. Eventos, provas e execuções ficam como estão. Para voltar, use "Ligar".', 'Desligar', () => atualizar(r.id, { ativo: false })); }
async function situacao(area, r) {
  if (r.ativo) throw new Error('Desligue a regra antes de mudar a situação.');
  const erros = await errosDaRegra(r);
  area.innerHTML = `<div class="regraForm"><label class="sub">Situação da versão ${r.versao}</label>
    <select data-st>${Object.entries(STATUS).map(([k, v]) => `<option value="${k}" ${k === r.status_homologacao ? 'selected' : ''}>${v}</option>`).join('')}</select>
    <p class="sub">"Homologada" registra quem aprovou e quando, e trava a configuração desta versão: depois disso, mudança só em versão nova.</p>
    <button class="smallBtn" type="button" data-ok>Salvar situação</button> <button class="smallBtn" type="button" data-nao>Cancelar</button></div>`;
  area.querySelector('[data-nao]').onclick = () => { area.innerHTML = ''; };
  area.querySelector('[data-ok]').onclick = async () => {
    try {
      const s = area.querySelector('[data-st]').value;
      if (s === 'homologada' && erros.length) throw new Error('Não dá para homologar com erro: ' + erros.join('; '));
      await atualizar(r.id, { status_homologacao: s }); await recarregar();
    } catch (e) { aviso(area, e.message || String(e), true); }
  };
}
async function copiar(area, r) {
  const { data, error } = await sb.from('carteira_fontes').select('carteira_id, finalidade').eq('source_id', r.fonte_id).eq('empresa_id', clienteSelecionado);
  if (error) throw error;
  const pode = carteirasCache.filter(c => c.id !== r.carteira_id && (data || []).some(v => v.carteira_id === c.id && v.finalidade !== 'validacao'));
  if (!pode.length) throw new Error('Nenhuma outra carteira desta empresa tem esta fonte autorizada para coleta. Marque a fonte na outra carteira antes.');
  area.innerHTML = `<div class="regraForm"><label class="sub">Carteira que também vai usar a regra</label><select data-c>${pode.map(c => `<option value="${c.id}">${esc(c.nome)}</option>`).join('')}</select>
    <p class="sub">A fonte continua sendo lida uma vez só. A cópia entra desligada, como rascunho, e pode ter filtros e pesos próprios.</p>
    <button class="smallBtn" type="button" data-ok>Criar na outra carteira</button> <button class="smallBtn" type="button" data-nao>Cancelar</button></div>`;
  area.querySelector('[data-nao]').onclick = () => { area.innerHTML = ''; };
  area.querySelector('[data-ok]').onclick = async () => {
    try {
      exigirGravacao();
      const { error: e } = await sb.from('regras_evento').insert({ nome: r.nome, fonte_id: r.fonte_id, carteira_id: area.querySelector('[data-c]').value, tipo_evento: r.tipo_evento,
        versao: 1, ativo: false, status_homologacao: 'rascunho', config_json: r.config_json, observacoes: 'Copiada da carteira ' + estado.carteira.nome });
      if (e) throw e;
      aviso(area, 'Regra criada na outra carteira, desligada.');
    } catch (e) { aviso(area, e.code === '23505' ? 'Essa carteira já tem uma regra com esta chave.' : e.message || String(e), true); }
  };
}

// -- formulário -------------------------------------------------------------------------------------------------
function modelo(adaptador) {
  const tipo = catalogo[adaptador].tipo, c = { schema: 'radar-regra/1', chave: '', adaptador, descricao: '' };
  if (tipo !== 'filtro') c.execucao = { dias_semana: ['seg', 'ter', 'qua', 'qui', 'sex'], timeout_minutos: 15, ordem: 100 };
  if (tipo === 'modulo') { c.herda = 'carta-base'; c.modulos = { [adaptador]: {} }; if (catalogo[adaptador].filtro) c.usa_filtro = (estado.filtros[0] || {}).chave || ''; }
  if (tipo === 'filtro') c.filtro = clonar(bases[catalogo[adaptador].tema].filtro);
  if (tipo === 'generico') Object.assign(c, {
    captura: adaptador === 'json-listagem' ? { lista: '.', campos: {} } : adaptador === 'almg-diario' ? { janela_dias: 5, atos: {} } : adaptador === 'diario-executivo-mg' ? { janela_dias: 4, tipos: [], contexto: [], causas: [], consequencias: [] } : adaptador === 'html-lista' ? { item: '', sem_resultado: '', campos: {} } : { campos: {} },
    identidade: { prefixo: '', campos: [] }, filtros: { incluir: [], excluir: [] }, novidade: { vigiar: [] }, evento: { tipo_evento: '', titulo: '', mapa: {}, fixos: {} },
    pontuacao: { base: 0, gatilhos: [], redutores: [], tetos: [], pisos: [] },
    encaminhamento: { status_inicial: 'em_apuracao', revisao_inicial: 'Pendente', prioridades_fila: ['A', 'B'], ia: 'clique_humano' } });
  return c;
}
const campoTxt = (id, rotulo, v, dica) => `<div class="field"><label>${rotulo}</label><input type="text" data-c="${id}" value="${esc(v === undefined || v === null ? '' : v)}">${dica ? '<div class="sub">' + dica + '</div>' : ''}</div>`;
const area = (id, rotulo, v, dica, alto) => `<div class="field"><label>${rotulo}</label><textarea data-c="${id}" style="min-height:${alto || 60}px;font-family:ui-monospace,monospace;font-size:12px">${esc(v)}</textarea>${dica ? '<div class="sub">' + dica + '</div>' : ''}</div>`;
const pares = o => Object.entries(o || {}).map(([k, v]) => k + ' = ' + v).join('\n');
function linhaCond(lista, item, valor) {
  const c = valor ? item.quando || {} : item, f = M.FORMAS.find(k => k in c) || 'termos';
  const forma = f === 'termos' && c.modo === 'todos' ? 'todos' : f === 'preenchido' && c.preenchido === false ? 'vazio' : f;
  const v = Array.isArray(c[f]) ? c[f].join('; ') : f === 'preenchido' ? '' : c[f];
  return `<div class="rowInline condLinha" data-lista="${lista}">
    <input type="text" class="cNome" placeholder="nome do critério" value="${esc(item.nome || '')}">
    <input type="text" class="cCampos" placeholder="campo(s), separados por ;" value="${esc((c.campos || (c.campo ? [c.campo] : [])).join('; '))}">
    <select class="cForma">${COND.map(([k, t]) => `<option value="${k}" ${k === forma ? 'selected' : ''}>${t}</option>`).join('')}</select>
    <input type="text" class="cValor" placeholder="termos ou valor, separados por ;" value="${esc(v === undefined ? '' : v)}">
    ${f === 'termos' ? `<label class="sub"><input type="checkbox" class="cInteira" ${c.palavra_inteira ? 'checked' : ''}> palavra inteira</label>` : ''}
    ${valor ? `<input type="number" class="cPontos" placeholder="pontos" value="${item[valor] === undefined ? '' : esc(item[valor])}">` : ''}
    <button class="smallBtn" type="button" data-tirar title="Remover">✕</button></div>`;
}
function lerCond(l, valor) {
  const q = s => l.querySelector(s), campos = linhas(q('.cCampos').value), forma = q('.cForma').value, bruto = q('.cValor').value.trim(), nome = q('.cNome').value.trim();
  const n = bruto === '' ? null : M.numero(bruto);
  const c = forma === 'termos' || forma === 'todos' ? { campos, termos: linhas(bruto), ...(forma === 'todos' ? { modo: 'todos' } : {}), ...((q('.cInteira') || {}).checked ? { palavra_inteira: true } : {}) }
    : forma === 'igual' ? { campo: campos[0], igual: linhas(bruto) } : forma === 'preenchido' || forma === 'vazio' ? { campo: campos[0], preenchido: forma === 'preenchido' }
    : { campo: campos[0], [forma]: n === null ? bruto : n };
  if (!valor) return nome ? { nome, ...c } : c;
  const p = q('.cPontos').value;
  return { nome, quando: c, [valor]: p === '' ? null : Number(p) };
}
async function formulario(onde, r) {
  const nova = !r, presa = r && versaoPresa(r);
  const adaptador = r ? r.config_json.adaptador : (onde.dataset.adaptador || 'json-listagem');
  await baseDo(adaptador);
  const cfg = r ? clonar(r.config_json) : modelo(adaptador), item = catalogo[adaptador], g = item.tipo === 'generico';
  const fontes = estado.fontes.filter(f => f.finalidade !== 'validacao' && (!item.url_fonte || f.url_base === item.url_fonte));
  const ex = cfg.execucao || {}, ev = cfg.evento || {}, j = (cfg.filtros || {}).janela, resto = clonar(cfg.captura || {});
  if (g) delete resto.campos;
  onde.innerHTML = `<div class="regraForm">
    <h4>${nova ? 'Nova regra' : presa ? 'Nova versão de ' + esc(r.nome) : 'Editar ' + esc(r.nome)}</h4>
    ${presa ? '<p class="sub">A versão ' + r.versao + ' já foi homologada ou ligada e não muda. Salvar cria outra versão, desligada, como rascunho.</p>' : ''}
    <div class="row3">${campoTxt('nome', 'Nome', r ? r.nome : '')}
      ${r ? `<div class="field"><label>Chave</label><input type="text" value="${esc(r.chave)}" data-c="chave" disabled></div>` : campoTxt('chave', 'Chave', '', 'Identidade fixa, ex.: contratos-nova-lima')}
      <div class="field"><label>Componente técnico (adaptador)</label><select data-c="adaptador" ${r ? 'disabled' : ''}>${Object.entries(catalogo).map(([k, v]) => `<option value="${k}" ${k === adaptador ? 'selected' : ''}>${esc(v.rotulo)}</option>`).join('')}</select></div></div>
    <div class="field"><label>Fonte (só as autorizadas nesta carteira e compatíveis com o componente)</label><select data-c="fonte">${fontes.map(f => `<option value="${f.id}" ${r && r.fonte_id === f.id ? 'selected' : ''}>${esc((f.id_fonte ? f.id_fonte + ' · ' : '') + f.nome + (f.ativa ? '' : ' (inativa)'))}</option>`).join('') || '<option value="">nenhuma fonte compatível: autorize em Fontes de consulta</option>'}</select></div>
    ${area('descricao', 'Para que serve', cfg.descricao || '')}
    ${item.tipo === 'filtro' ? '' : `<div class="field"><label>Dias da coleta</label>${M.DIAS.map(d => `<label style="display:inline-flex;gap:4px;margin-right:10px"><input type="checkbox" data-dia="${d}" ${(ex.dias_semana || []).includes(d) ? 'checked' : ''}>${NOME_DIA[d]}</label>`).join('')}</div>
    <div class="row3">${campoTxt('timeout', 'Tempo máximo (minutos)', ex.timeout_minutos)}${campoTxt('ordem', 'Ordem na rodada', ex.ordem === undefined ? 100 : ex.ordem)}${campoTxt('prioridade', 'Prioridade (1 a 5)', ex.prioridade, 'vazio = 3')}</div>
    <div class="row3">${campoTxt('horarios', 'Rondas (HH:MM; HH:MM)', (ex.horarios || []).join('; '), 'horário de Brasília; vazio = uma vez no dia')}${campoTxt('int_min', 'Intervalo mínimo (horas)', ex.intervalo_minimo_horas)}${campoTxt('int_max', 'Alertar se passar de (horas)', ex.intervalo_maximo_horas)}</div>
    ${campoTxt('reforco', 'Rondas a mais quando o tema tem pouca cobertura (HH:MM; HH:MM)', (ex.horarios_reforco || []).join('; '), 'vazio = não reforça. Lê a fonte mais vezes, com os mesmos critérios')}
    ${campoTxt('temas', 'Temas que a regra monitora (chaves, separadas por ;)', (cfg.temas || []).join('; '), 'mede cobertura; não filtra nada')}`}
    ${g ? area('sessao', 'Acompanhar sessões até o resultado (JSON, opcional)', cfg.sessao ? bonito(cfg.sessao) : '', 'Confere no fechamento, em D+1 e em D+3.')
      + area('recuperacao', 'Conferência da recuperação (JSON, opcional)', cfg.recuperacao ? bonito(cfg.recuperacao) : '', 'conferir = critérios que provam que o ato é o procurado; minimo_registros = menos que isso é busca vazia, não zero.') : ''}
    ${g ? `<div class="row3">${campoTxt('somar', 'Um evento por identidade: campos somados', ((cfg.agrupar || {}).somar || []).join('; '), 'vazio aqui e ao lado = um evento por registro')}${campoTxt('juntar', 'Um evento por identidade: campos em lista', ((cfg.agrupar || {}).juntar || []).join('; '), 'ex.: municipio. {quantidade} conta os registros')}</div>` : ''}
    ${item.tipo === 'filtro' ? '' : area('enriquecimento', 'Perguntas do enriquecimento (JSON, opcional)', cfg.enriquecimento ? bonito(cfg.enriquecimento) : '', 'Vazio = cronologia, mudanças e recorrência.')}
    ${item.tipo === 'modulo' ? (item.filtro ? campoTxt('usa_filtro', 'Regra de filtro usada (chave)', cfg.usa_filtro) : '')
      + area('parametros', 'Parâmetros da coleta (JSON). Aceitos: ' + esc((item.parametros || []).join(', ')), bonito(ex.parametros || {}))
      + `<label class="sub"><input type="checkbox" data-c="herda" ${cfg.herda ? 'checked' : ''}> Completar com a carta-base o que não estiver escrito abaixo</label>`
      + area('modulos', 'Termos, gatilhos, tetos e pontos do módulo (JSON)', bonito(cfg.modulos), 'Com a opção acima marcada, escreva só o que muda nesta carteira.', 160) : ''}
    ${item.tipo === 'filtro' ? area('filtro', 'Filtro compartilhado (JSON)', bonito(cfg.filtro), '', 220) : ''}
    ${g ? `${['almg-diario', 'diario-executivo-mg'].includes(adaptador) ? '' : area('campos', 'Campos lidos da fonte (um por linha: nome no Radar = caminho na resposta)', pares((cfg.captura || {}).campos), 'Só campo listado aqui pode ser usado nos filtros, nos pontos e no evento.', 110)}
      ${area('captura', 'Como ler a fonte (JSON): ' + esc(Object.keys(item.captura || {}).filter(k => k !== 'campos').join(', ')), bonito(resto), 'Datas relativas: {hoje} e {hoje-30}.', 110)}
      <div class="row3">${campoTxt('prefixo', 'Prefixo do código do evento', cfg.identidade.prefixo, 'ex.: pncp-contrato-')}${campoTxt('identidade', 'Campos que identificam o registro', cfg.identidade.campos.join('; '))}${campoTxt('vigiar', 'Campos que indicam novidade', cfg.novidade.vigiar.join('; '))}</div>
      <div class="row3">${campoTxt('janela_campo', 'Janela: campo de data', j ? j.campo : '', 'Vazio = sem janela')}${campoTxt('janela_dias', 'Janela: dias para trás', j ? j.dias_atras : '')}
        <div class="field"><label>Registro sem data</label><select data-c="janela_sem">${['pendencia', 'descartar', 'aceitar'].map(o => `<option ${j && j.sem_data === o ? 'selected' : ''}>${o}</option>`).join('')}</select></div></div>
      <div class="row3">${campoTxt('tipo_evento', 'Tipo de evento', ev.tipo_evento, 'minúsculas e _')}${campoTxt('titulo', 'Título do evento', ev.titulo, 'use {campo}')}${campoTxt('url', 'Endereço oficial do evento', ev.url)}</div>
      ${area('mapa', 'Preenchimento do evento (campo do evento = campo lido)', pares(ev.mapa))}${area('fixos', 'Valores fixos do evento (campo do evento = texto)', pares(ev.fixos))}
      ${campoTxt('base', 'Pontos de partida (0 a 100)', cfg.pontuacao.base || 0)}
      ${area('impacto', 'Nota pelo impacto comprovado (JSON, opcional)', cfg.pontuacao.impacto ? bonito(cfg.pontuacao.impacto) : '', 'Preenchido, só pontua o fato cuja consequência o texto da fonte comprova; os demais pontos viram ajuste e o ponto de partida fica em zero.', 120)}
      ${LISTAS.map(([k, t, v]) => `<fieldset><legend>${t}</legend><div data-cond="${k}">${(((k === 'incluir' || k === 'excluir') ? cfg.filtros[k] : cfg.pontuacao[k]) || []).map(i => linhaCond(k, i, v)).join('')}</div><button class="smallBtn" type="button" data-mais="${k}">+ critério</button></fieldset>`).join('')}
      <div class="row3"><div class="field"><label>Entra na fila com status</label><select data-c="status">${['em_apuracao', 'novo', 'rascunho'].map(s => `<option ${cfg.encaminhamento.status_inicial === s ? 'selected' : ''}>${s}</option>`).join('')}</select></div>
        <div class="field"><label>Prioridades que vão para a fila</label>${['A', 'B', 'C', 'D'].map(p => `<label style="display:inline-flex;gap:4px;margin-right:10px"><input type="checkbox" data-prio="${p}" ${cfg.encaminhamento.prioridades_fila.includes(p) ? 'checked' : ''}>${p}</label>`).join('')}</div>
        <div class="field"><label>IA</label><select data-c="ia"><option value="clique_humano" ${cfg.encaminhamento.ia === 'clique_humano' ? 'selected' : ''}>só por clique de uma pessoa</option><option value="nunca" ${cfg.encaminhamento.ia === 'nunca' ? 'selected' : ''}>nunca</option></select></div></div>` : ''}
    <div class="regraErros"></div>
    <button class="smallBtn" type="button" data-conferir>Conferir</button> <button class="smallBtn" type="button" data-simular ${g ? '' : 'hidden'}>Simular com amostra</button>
    <button class="smallBtn" type="button" data-salvar>${presa ? 'Salvar como nova versão' : 'Salvar rascunho'}</button> <button class="smallBtn" type="button" data-nao>Cancelar</button><div class="regraSim"></div></div>`;
  const form = onde.firstElementChild, c = k => form.querySelector(`[data-c="${k}"]`);
  const jsonDe = (k, nome) => { try { return JSON.parse(c(k).value || '{}'); } catch (e) { throw new Error(nome + ': o JSON tem erro de escrita (' + e.message + ')'); } };
  const paresDe = (k, nome) => Object.fromEntries(c(k).value.split('\n').filter(l => l.trim()).map(l => { const i = l.indexOf('='); if (i < 1) throw new Error(nome + ': escreva "nome = valor" em cada linha'); return [l.slice(0, i).trim(), l.slice(i + 1).trim()]; }));
  const inteiro = v => /^\d+$/.test(v.trim()) ? Number(v) : v;
  const montar = () => {
    const n = { ...cfg, chave: c('chave').value.trim(), descricao: c('descricao').value.trim() };
    if (item.tipo !== 'filtro') n.execucao = { ...ex, dias_semana: M.DIAS.filter(d => form.querySelector(`[data-dia="${d}"]`).checked), timeout_minutos: inteiro(c('timeout').value), ordem: inteiro(c('ordem').value) };
    if (item.tipo !== 'filtro') {
      [['prioridade', 'prioridade'], ['int_min', 'intervalo_minimo_horas'], ['int_max', 'intervalo_maximo_horas']].forEach(([k, d]) => { if (c(k).value.trim()) n.execucao[d] = inteiro(c(k).value); else delete n.execucao[d]; });
      const h = linhas(c('horarios').value), t = linhas(c('temas').value);
      if (h.length) n.execucao.horarios = h; else delete n.execucao.horarios;
      const hr = linhas(c('reforco').value); if (hr.length) n.execucao.horarios_reforco = hr; else delete n.execucao.horarios_reforco;
      if (t.length) n.temas = t; else delete n.temas;
      [['sessao', 'Sessões'], ['recuperacao', 'Conferência da recuperação'], ['enriquecimento', 'Enriquecimento']].forEach(([k, d]) => { if (!c(k)) return; if (c(k).value.trim()) n[k] = jsonDe(k, d); else delete n[k]; });
    }
    if (item.tipo === 'modulo') {
      n.modulos = jsonDe('modulos', 'Configuração do módulo'); n.execucao.parametros = jsonDe('parametros', 'Parâmetros');
      if (c('herda').checked) n.herda = 'carta-base'; else delete n.herda;
      if (item.filtro) n.usa_filtro = c('usa_filtro').value.trim();
    }
    if (item.tipo === 'filtro') n.filtro = jsonDe('filtro', 'Filtro');
    if (g) {
      n.captura = { ...jsonDe('captura', 'Como ler a fonte'), ...(c('campos') ? { campos: paresDe('campos', 'Campos lidos') } : {}) };
      n.identidade = { prefixo: c('prefixo').value.trim(), campos: linhas(c('identidade').value) }; n.novidade = { vigiar: linhas(c('vigiar').value) };
      const agrupar = Object.fromEntries([['somar', linhas(c('somar').value)], ['juntar', linhas(c('juntar').value)]].filter(([, l]) => l.length));
      if (Object.keys(agrupar).length) n.agrupar = agrupar; else delete n.agrupar;
      const lista = k => [...form.querySelectorAll(`[data-lista="${k}"]`)].map(l => lerCond(l, LISTAS.find(x => x[0] === k)[2]));
      n.filtros = { incluir: lista('incluir'), excluir: lista('excluir') };
      if (c('janela_campo').value.trim()) n.filtros.janela = { incluir_futuro: true, ...(j || {}), campo: c('janela_campo').value.trim(), dias_atras: inteiro(c('janela_dias').value), sem_data: c('janela_sem').value };
      n.evento = { tipo_evento: c('tipo_evento').value.trim(), titulo: c('titulo').value.trim(), mapa: paresDe('mapa', 'Preenchimento do evento'), fixos: paresDe('fixos', 'Valores fixos'), ...(c('url').value.trim() ? { url: c('url').value.trim() } : {}) };
      n.pontuacao = { base: Number(c('base').value), ...Object.fromEntries(['gatilhos', 'redutores', 'tetos', 'pisos'].map(k => [k, lista(k)])) };
      if (c('impacto').value.trim()) n.pontuacao.impacto = jsonDe('impacto', 'Nota pelo impacto comprovado');
      n.encaminhamento = { status_inicial: c('status').value, revisao_inicial: 'Pendente', prioridades_fila: ['A', 'B', 'C', 'D'].filter(p => form.querySelector(`[data-prio="${p}"]`).checked), ia: c('ia').value };
    }
    return n;
  };
  const linha = config => ({ config_json: config, fonte_id: c('fonte').value });
  const conferir = async () => {
    const e = form.querySelector('.regraErros');
    try { const n = montar(), erros = await errosDaRegra(linha(n));
      e.innerHTML = erros.length ? '<div class="regraErro">' + erros.map(esc).join('<br>') + '</div>' : '<div class="regraOk">Configuração sem erros.</div>'; return { n, erros };
    } catch (x) { e.innerHTML = '<div class="regraErro">' + esc(x.message) + '</div>'; return null; }
  };
  form.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.mais) form.querySelector(`[data-cond="${b.dataset.mais}"]`).insertAdjacentHTML('beforeend', linhaCond(b.dataset.mais, {}, LISTAS.find(x => x[0] === b.dataset.mais)[2]));
    else if ('tirar' in b.dataset) b.closest('.condLinha').remove();
    else if ('nao' in b.dataset) onde.innerHTML = '';
    else if ('conferir' in b.dataset) await conferir();
    else if ('simular' in b.dataset) { const x = await conferir(); if (x && !x.erros.length) painelSimulacao(form.querySelector('.regraSim'), x.n); }
    else if ('salvar' in b.dataset) {
      const x = await conferir(); if (!x) return;
      b.disabled = true;
      try { await salvar(r, presa, c('nome').value.trim(), x.n, c('fonte').value); await recarregar(); }
      catch (err) { b.disabled = false; form.querySelector('.regraErros').innerHTML = '<div class="regraErro">Não salvei: ' + esc(err.code === '23505' ? 'já existe regra com esta chave e versão nesta carteira' : err.message || String(err)) + '</div>'; }
    }
  });
  if (nova) c('adaptador').addEventListener('change', e => { onde.dataset.adaptador = e.target.value; formulario(onde, null).catch(x => aviso(onde, x.message, true)); });
}
async function salvar(r, presa, nome, cfg, fonte) {
  if (!nome) throw new Error('dê um nome à regra');
  if (!fonte) throw new Error('escolha uma fonte');
  const item = catalogo[cfg.adaptador], tipo = (cfg.evento || {}).tipo_evento || (r ? r.tipo_evento : String(item.evento_modulo || 'filtro').toLowerCase());
  const campos = { nome, fonte_id: fonte, tipo_evento: tipo, config_json: cfg };
  if (r && !presa) return atualizar(r.id, campos);
  exigirGravacao();
  const versao = r ? Math.max(...estado.regras.filter(x => x.chave === r.chave).map(x => x.versao)) + 1 : 1;
  const { error } = await sb.from('regras_evento').insert({ ...campos, carteira_id: estado.carteira.id, versao, ativo: false, status_homologacao: 'rascunho' });
  if (error) throw error;
}

// -- simulação e histórico --------------------------------------------------------------------------------------
async function simulacao(onde, r) {
  if (catalogo[r.config_json.adaptador].tipo === 'generico') return painelSimulacao(onde, r.config_json);
  onde.innerHTML = `<div class="regraForm"><p>Este componente lê PDF, planilha ou arquivo grande, então a simulação roda no coletor. Ela lê a fonte e não grava nada:</p>
    <code>python coletores/coletor.py rodar-regras --simular --incluir-em-homologacao --regra ${esc(r.chave)}</code></div>`;
}
function painelSimulacao(onde, cfg) {
  onde.innerHTML = `<div class="regraForm"><h4>Simular ${esc(cfg.chave)}</h4><p class="sub">Cole a resposta da fonte ou escolha um arquivo baixado dela. Nada é gravado, coletado ou enviado à IA.</p>
    <input type="file" data-arq accept=".json,.csv,.txt"><textarea data-am style="width:100%;min-height:110px;font-family:ui-monospace,monospace;font-size:12px" placeholder="resposta da fonte"></textarea>
    <button class="smallBtn" type="button" data-ir>Simular</button> <button class="smallBtn" type="button" data-nao>Fechar</button><div data-res></div></div>`;
  const q = s => onde.querySelector(s);
  q('[data-nao]').onclick = () => { onde.innerHTML = ''; };
  q('[data-arq]').onchange = async e => { if (e.target.files[0]) q('[data-am]').value = await e.target.files[0].text(); };
  q('[data-ir]').onclick = async () => {
    const res = q('[data-res]'), k = estado.carteira;
    try {
      const hoje = new Date().toLocaleDateString('sv-SE', { timeZone: 'America/Sao_Paulo' });
      const s = await M.simular(cfg, q('[data-am]').value, { A: +k.banda_a_min, B: +k.banda_b_min, C: +k.banda_c_min }, hoje);
      const n = t => s.filter(x => x.situacao === t).length, ord = { selecionado: 0, pendencia: 1, agrupado: 2, duplicata: 2, descartado: 3 };
      const ids = s.filter(x => x.situacao === 'selecionado').map(x => x.id_evento), ja = new Set();
      for (let i = 0; i < ids.length; i += 100) {
        const r = await sb.from('events').select('id_evento').eq('empresa_id', clienteSelecionado).in('id_evento', ids.slice(i, i + 100));
        if (r.error) throw r.error; r.data.forEach(e => ja.add(e.id_evento));
      }
      res.innerHTML = `<p><strong>${s.length}</strong> lidos · <strong>${n('selecionado')}</strong> selecionados (${ids.length - ja.size} ainda não estão no Radar, ${s.filter(x => x.na_fila).length} iriam para a fila) · ${n('descartado')} descartados · ${n('agrupado') ? n('agrupado') + ' somados a outro da mesma identidade · ' : ''}${n('duplicata')} repetidos · ${n('pendencia')} pendências</p>
        <div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Decisão</th><th>Evento</th><th>Nota</th><th>Prioridade</th><th>Por quê</th></tr></thead><tbody>${s.slice().sort((a, b) => ord[a.situacao] - ord[b.situacao] || (b.pontos || 0) - (a.pontos || 0)).slice(0, 200).map(x => `<tr><td>${esc(x.situacao)}${ja.has(x.id_evento) ? ' (já no Radar)' : ''}</td><td title="${esc(x.titulo || '')}">${esc(String(x.titulo || x.id_evento || '').slice(0, 160))}</td><td>${x.pontos === undefined ? '' : x.pontos}</td><td>${esc(x.prioridade || '')}</td><td>${esc(x.memoria ? Object.keys({ ...x.memoria.gatilhos, ...x.memoria.redutores, ...x.memoria.tetos, ...x.memoria.pisos }).join(', ') || 'só a base' : x.motivo)}</td></tr>`).join('')}</tbody></table></div>${s.length > 200 ? '<p class="sub">Mostrando 200 de ' + s.length + '.</p>' : ''}`;
    } catch (e) { res.innerHTML = '<div class="regraErro">' + esc(e.message || String(e)) + '</div>'; }
  };
}
async function historico(onde, r) {
  onde.innerHTML = '<div class="regraForm"><p class="sub">Carregando…</p></div>';
  const versoes = estado.regras.filter(x => x.chave === r.chave), ids = versoes.map(v => v.id);
  const aud = master() ? await sb.from('admin_auditoria').select('acao, entidade_id, valor_anterior, valor_novo, usuario_id, created_at').eq('entidade', 'regras_evento').in('entidade_id', ids).order('created_at', { ascending: false }).limit(100) : { data: [] };
  if (aud.error) throw aud.error;
  const usuarios = [...new Set((aud.data || []).map(a => a.usuario_id).filter(Boolean))], nomes = {};
  if (usuarios.length) ((await sb.from('usuarios_perfil').select('id, nome').in('id', usuarios)).data || []).forEach(u => { nomes[u.id] = u.nome; });
  const mudou = a => !a.valor_anterior ? 'criada' : !a.valor_novo ? 'apagada' : Object.keys(a.valor_novo).filter(k => !['updated_at', 'chave'].includes(k) && JSON.stringify(a.valor_novo[k]) !== JSON.stringify(a.valor_anterior[k]))
    .map(k => k === 'config_json' ? 'configuração (' + Object.keys({ ...a.valor_novo[k], ...a.valor_anterior[k] }).filter(s => JSON.stringify(a.valor_novo[k][s]) !== JSON.stringify(a.valor_anterior[k][s])).join(', ') + ')' : k + ': ' + a.valor_anterior[k] + ' para ' + a.valor_novo[k]).join('; ');
  const versaoDe = id => (versoes.find(v => v.id === id) || {}).versao, exs = estado.execucoes.filter(e => ids.includes(e.totais.regra.id)).slice(0, 30);
  onde.innerHTML = `<div class="regraForm"><h4>Versões</h4><table class="miniTable"><tbody>${versoes.map(v => `<tr><td>versão ${v.versao}</td><td>${esc(STATUS[v.status_homologacao])}${v.ativo ? ' · ligada' : ''}</td><td>${v.homologada_em ? 'homologada em ' + esc(dataHora(v.homologada_em)) : ''}</td>
      <td>${master() && !v.ativo && v.status_homologacao === 'homologada' ? `<button class="smallBtn" type="button" data-voltar="${v.id}">Ligar esta versão</button>` : ''}</td></tr>`).join('')}</tbody></table>
    <h4>Execuções</h4>${exs.length ? `<table class="miniTable"><thead><tr><th>Início</th><th>Versão</th><th>Resultado</th><th>Lidos</th><th>Novos</th><th>Descartados</th><th>IA</th><th>Falha</th></tr></thead><tbody>${exs.map(e => `<tr><td>${esc(dataHora(e.inicio))}</td><td>${versaoDe(e.totais.regra.id)}</td><td>${esc(e.status_final)}</td><td>${esc(e.totais.brutos)}</td><td>${esc(e.totais.novos)}</td><td>${esc(e.totais.descartados)}</td><td>${esc(e.totais.chamadas_ia)}</td><td>${esc(e.totais.falha || '')}</td></tr>`).join('')}</tbody></table>` : '<p class="sub">Nenhuma execução.</p>'}
    ${master() ? `<h4>Alterações</h4><table class="miniTable"><tbody>${(aud.data || []).map(a => `<tr><td>${esc(dataHora(a.created_at))}</td><td>${esc(nomes[a.usuario_id] || (a.usuario_id ? 'usuário' : 'migração'))}</td><td>versão ${versaoDe(a.entidade_id)}</td><td>${esc(mudou(a))}</td></tr>`).join('') || '<tr><td class="sub">Nenhuma alteração.</td></tr>'}</tbody></table>` : ''}
    <button class="smallBtn" type="button" data-nao>Fechar</button></div>`;
  onde.querySelector('[data-nao]').onclick = () => { onde.innerHTML = ''; };
  onde.querySelectorAll('[data-voltar]').forEach(b => { b.onclick = () => ligar(onde, versoes.find(v => v.id === b.dataset.voltar)).catch(e => aviso(onde, e.message, true)); });
}
window.RegrasTela = { abrir };
})();
