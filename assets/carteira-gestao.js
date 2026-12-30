/* Metas, temas e cobertura dentro da carteira, na mesma tela das regras. Só lê e mostra; o master altera metas e temas.
   As contas vêm do banco (carteira_indicadores e carteira_reabastecimento). A tela nunca dispara coleta, IA ou publicação.
   Sem a migração 20261227 o painel avisa e o resto da carteira funciona como antes. */
(function () {
'use strict';
const $ = id => document.getElementById(id), master = () => !!perfilAtual() && perfilAtual().role === 'master';
const SITUACAO = { rascunho: 'rascunho', ativo: 'ativo', suspenso: 'suspenso' };
const METAS = [['estoque_minimo', 'Estoque mínimo de matérias prontas'], ['producao_diaria', 'Matérias novas por dia'], ['janela_dias', 'Janela da cobertura (dias)'],
  ['dias_fato_novo', 'Fato conta como novo por (dias)'], ['max_participacao_tema', 'Alerta de concentração por tema (%)'], ['max_participacao_fonte', 'Alerta de concentração por fonte (%)']];
const ALERTA = { estoque_abaixo_da_meta: 'Estoque', estoque_pouco_diverso: 'Estoque pouco variado', estoque_concentrado: 'Estoque concentrado', estoque_sem_configuracao: 'Temas do estoque', deficit_de_tema: 'Falta matéria', producao_abaixo_da_meta: 'Produção', sem_temas: 'Temas', tema_sem_monitoramento: 'Sem monitoramento', fonte_indisponivel: 'Fonte fora do ar',
  tema_nao_verificado: 'Verificação atrasada', sem_fato_novo: 'Sem fato novo', cobertura_insuficiente: 'Cobertura baixa', concentracao_de_tema: 'Concentração', concentracao_de_fonte: 'Concentração' };
const CAUSA = { repor_do_acervo: 'há no acervo o que repor', sem_monitoramento: 'nenhuma regra ligada', fonte_indisponivel: 'a última leitura falhou', leitura_atrasada: 'fonte não lida no prazo', sem_fato_novo: 'fonte lida, sem fato novo relevante', fatos_sem_condicao: 'há fatos, mas nenhum pronto para virar matéria' };
const SITUACAO_ESTOQUE = { abaixo_da_quantidade: 'abaixo da quantidade', sem_configuracao: 'temas não definidos', com_lacunas: 'há tema sem leitura da fonte', concentrada: 'concentrada em um tema', abastecida: 'abastecida' };
const ABAIXO = { abastecida: 'meta atingida', abaixo_com_falha_de_coleta: 'há fonte sem leitura: a falta pode ser de coleta', abaixo_com_fatos_a_revisar: 'há fatos que servem à espera de revisão', abaixo_sem_fato_relevante: 'fontes lidas, sem fato relevante para completar', abaixo_sem_temas: 'temas não definidos' };
const GRUPO = { falha_de_coleta: 'falha de coleta', falta_de_cobertura: 'nenhuma regra ligada', ausencia_de_fato_relevante: 'fonte lida, sem fato relevante', fato_sem_condicao_de_materia: 'há fatos, mas nenhum serve hoje' };
const ACAO = { ligar_regra: 'ligar uma regra', recuperar_fonte: 'recuperar a fonte', ler_a_fonte: 'ler a fonte', procurar_mais: 'procurar mais fatos' };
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
    if (eu.div) {
      const rc = await sb.from('carteira_temas').select('id, estoque_minimo, participacao_maxima').eq('carteira_id', carteira.id);
      if (!vigente(eu)) return;
      if (rc.error) eu.div = null; else { const por = new Map(rc.data.map(t => [t.id, t])); eu.temas = eu.temas.map(t => ({ ...t, ...por.get(t.id) })); }
    }
    const re = await sb.rpc('carteira_estoque_elegivel', { p_carteira: carteira.id });
    if (!vigente(eu)) return;
    eu.ele = re.error ? null : re.data;
    desenhar();
  } catch (x) { if (vigente(eu)) corpo.innerHTML = '<p class="regraErro">Não consegui abrir as metas: ' + esc(x.message || String(x)) + '</p>'; }
}
function desenhar() {
  const i = e.ind, m = i.metas, p = i.producao, corpo = $('gestaoCorpo'), dono = master(), d = e.div, el = e.ele, buscar = (el && el.buscar_mais) || [];
  const alertas = i.alertas.concat(d ? d.alertas.filter(a => !['estoque_abaixo_da_meta', 'deficit_de_tema', ...(el && el.concentracao ? ['estoque_concentrado'] : [])].includes(a.tipo)) : [],
    ((el && el.concentracao) || []).map(x => ({ tipo: 'estoque_concentrado', texto: `${x.tema} responde por ${x.participacao}% das matérias que servem. É só um aviso: nenhuma sai do estoque.` })));
  const situacaoTema = t => !t.ultima_tentativa ? (t.regras_ligadas ? 'aguarda a primeira leitura' : t.regras ? 'regra desligada' : 'sem regra') : quando(t.ultima_verificacao) + (t.ultima_situacao === 'falha' ? ' (a última tentativa falhou)' : '');
  // subtema logo abaixo do tema a que pertence
  const filhos = pai => i.temas.filter(t => (t.tema_pai_id || null) === pai), ordem = pai => filhos(pai).flatMap(t => [t, ...ordem(t.id)]), temas = ordem(null);
  corpo.innerHTML = `<div style="display:flex;flex-wrap:wrap;gap:10px">
      ${cartao(i.estoque + ' de ' + m.estoque_minimo, 'prontas em estoque', 'o mínimo é meta, não obrigação')}
      ${el ? cartao(el.elegivel + ' de ' + el.estoque_minimo, 'servem para publicar hoje', ABAIXO[el.situacao] || 'com fonte, data e dentro da janela') : ''}
      ${d ? cartao(d.temas_cobertos + (d.min_temas_estoque ? ' de ' + d.min_temas_estoque : ''), 'temas com matéria pronta', 'estoque: ' + (SITUACAO_ESTOQUE[d.situacao] || d.situacao)) : ''}
      ${cartao(p.materias_novas + ' de ' + m.producao_diaria, 'matérias novas hoje', p.pautas_novas + ' de fato novo, ' + p.entregas_do_acervo + ' do acervo')}
      ${cartao(p.atualizacoes_materiais + p.complementacoes, 'textos atualizados hoje', p.atualizacoes_materiais + ' por fato novo, ' + p.complementacoes + ' complementados')}
      ${cartao(i.novidades_detectadas, 'novidades em processos conhecidos', 'detectadas hoje')}
      ${cartao(i.ia.chamadas, 'chamadas de IA hoje', 'custo estimado US$ ' + Number(i.ia.custo_usd).toFixed(2))}</div>
    <h4>Alertas</h4>${alertas.length ? '<ul style="margin:6px 0;padding-left:18px">' + alertas.map(a => `<li><strong>${esc(ALERTA[a.tipo] || a.tipo)}:</strong> ${esc(a.texto)}</li>`).join('') + '</ul>' : `<p class="sub">${d && d.deficits.length ? 'Só os temas a acompanhar, abaixo.' : 'Nenhum alerta.'}</p>`}
    ${d && d.deficits.length ? `<h4>Temas a acompanhar</h4><div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Tema</th><th>Prioridade</th><th>Prontas</th><th>Falta</th><th>Situação</th></tr></thead><tbody>${d.deficits.map(x => `<tr>
        <td>${esc(x.nome)}</td><td>${x.prioridade}</td><td>${x.prontas}</td><td>${x.faltam}</td><td>${esc(CAUSA[x.causa] || x.causa)}${x.sugestoes.length ? '<ul style="margin:4px 0;padding-left:18px">' + x.sugestoes.map(g => `<li>${esc(g.titulo || g.id_evento)} <span class="sub">${g.acao === 'revisar_texto_pronto' ? 'revisar o texto pronto' : 'pedir texto na aba Editorial'}</span></li>`).join('') + '</ul>' : ''}</td></tr>`).join('')}</tbody></table></div>
      <div class="actions"><button class="smallBtn" type="button" data-g="registrar">Registrar a situação de hoje</button> <button class="smallBtn" type="button" data-g="registros">Ver registros</button></div>` : ''}
    ${buscar.length ? `<h4>Onde procurar mais</h4><div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Tema</th><th>Prioridade</th><th>Fatos que servem</th><th>Por que falta</th><th>Próximo passo</th></tr></thead><tbody>${buscar.map(x => `<tr>
        <td>${esc(x.nome)}</td><td>${x.prioridade}</td><td>${x.elegiveis + x.candidatas_elegiveis}</td><td>${esc(GRUPO[x.causa] || x.causa)}</td><td>${esc(ACAO[x.acao] || x.acao)}</td></tr>`).join('')}</tbody></table></div>
      <p class="sub">Procurar mais não baixa o critério. Se nada relevante aparecer, o tema fica vazio.</p>` : ''}
    <h4>Temas (${m.janela_dias} dias)</h4>
    ${temas.length ? `<div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Tema</th><th>Prioridade</th><th>Fatos</th><th>Participação</th><th>Última leitura</th><th></th></tr></thead><tbody>${temas.map(t => `<tr>
        <td>${t.tema_pai_id ? '↳ ' : ''}${esc(t.nome)}${t.situacao === 'ativo' ? '' : ' <span class="badge">' + esc(SITUACAO[t.situacao] || t.situacao) + '</span>'}</td><td>${t.prioridade}</td>
        <td>${t.eventos_janela}${t.meta_eventos_janela ? ' de ' + t.meta_eventos_janela : ''}</td><td>${t.participacao}%${t.participacao_desejada ? ' (referência ' + t.participacao_desejada + '%)' : ''}</td>
        <td>${esc(situacaoTema(t))}</td><td>${dono ? `<button class="smallBtn" type="button" data-tema="${esc(t.id)}">Editar</button>` : ''}</td></tr>`).join('')}</tbody></table></div>
      <p class="sub">${i.eventos_sem_tema} de ${i.eventos_janela} fatos da janela não se encaixam em nenhum tema.</p>` : '<p class="sub">Nenhum tema cadastrado.</p>'}
    ${e.temas.some(t => t.situacao === 'suspenso') ? '<p class="sub">Suspensos: ' + e.temas.filter(t => t.situacao === 'suspenso').map(t => dono ? `<button class="smallBtn" type="button" data-tema="${esc(t.id)}">${esc(t.nome)}</button>` : esc(t.nome)).join(' ') + '</p>' : ''}
    ${i.fontes.length ? `<h4>Fontes</h4><div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Fonte</th><th>Fatos</th><th>Participação</th><th>Última leitura</th></tr></thead><tbody>${i.fontes.map(f => `<tr><td>${esc(f.nome)}${f.ativa ? '' : ' <span class="badge">inativa</span>'}</td><td>${f.eventos_janela}</td><td>${f.participacao}%</td><td>${esc(quando(f.ultima_leitura) + (f.ultima_situacao ? ' (' + f.ultima_situacao + ')' : ''))}</td></tr>`).join('')}</tbody></table></div>` : ''}
    <div class="actions" style="margin-top:10px"><button class="smallBtn" type="button" data-g="acervo">Ver acervo que pode virar matéria</button> <button class="smallBtn" type="button" data-g="dossies">Ver enriquecimento pendente</button> <button class="smallBtn" type="button" data-g="ia">IA da carteira</button> <button class="smallBtn" type="button" data-g="operacao">Operação automática</button>
      ${dono ? '<button class="smallBtn" type="button" data-g="metas">Alterar metas</button> <button class="smallBtn" type="button" data-g="tema">+ Novo tema</button>' : ''}</div>
    <div id="gestaoArea"></div>`;
  const area = $('gestaoArea'), faz = { acervo, dossies, metas, registrar, registros, ia: a => ia(a), operacao, tema: a => tema(a, null) };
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
    <p class="sub">Os mais relevantes aparecem primeiro; o tema só desempata. Nada foi coletado nem enviado à IA.</p></div>`;
}
async function registrar(area) {
  const eu = e; empresaParaGravar(); area.innerHTML = '<p class="sub">Registrando…</p>';
  const { data, error } = await sb.rpc('carteira_estoque_registrar', { p_carteira: eu.carteira.id });
  if (!vigente(eu)) return; if (error) throw error;
  area.innerHTML = `<p class="sub">${data.registrados} tema(s) registrados hoje; em ${data.sem_fato_novo} a fonte foi lida e não havia fato novo relevante.</p>`;
}
async function registros(area) {
  const eu = e; area.innerHTML = '<p class="sub">Procurando…</p>';
  const { data, error } = await sb.from('carteira_estoque_registros').select('dia, causa, prontas, faltam, ultima_verificacao, tema_id').eq('carteira_id', eu.carteira.id).order('dia', { ascending: false }).limit(100);
  if (!vigente(eu)) return; if (error) throw error;
  const nome = new Map(eu.temas.map(t => [t.id, t.nome]));
  area.innerHTML = `<div class="regraForm"><h4>Registros de temas em falta</h4>${data.length ? `<div style="overflow-x:auto"><table class="miniTable"><thead><tr><th>Dia</th><th>Tema</th><th>Prontas</th><th>Falta</th><th>Situação</th><th>Última leitura</th></tr></thead><tbody>${data.map(x => `<tr><td>${esc(x.dia.split('-').reverse().join('/'))}</td><td>${esc(nome.get(x.tema_id) || '')}</td><td>${x.prontas}</td><td>${x.faltam}</td><td>${esc(CAUSA[x.causa] || x.causa)}</td><td>${esc(quando(x.ultima_verificacao))}</td></tr>`).join('')}</tbody></table></div>` : '<p class="sub">Nenhum registro.</p>'}</div>`;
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
  // variedade e prioridade só aparecem quando o banco já as aceita (migração 20261229); vazio quer dizer que a carteira não exige
  const m = { ...e.ind.metas, ...(e.div ? { min_temas_estoque: e.div.min_temas_configurado, prioridade_obrigatoria: e.div.prioridade_obrigatoria } : {}) };
  const VAZIO = ['min_temas_estoque', 'prioridade_obrigatoria'], METAS_BANCO = e.div ? [...METAS, ['min_temas_estoque', 'Temas diferentes no estoque'], ['prioridade_obrigatoria', 'Acompanhar de perto temas até a prioridade']] : METAS;
  const LIM = { min_temas_estoque: [1, 50], prioridade_obrigatoria: [1, 5], estoque_minimo: [0, 1000], producao_diaria: [0, 1000], janela_dias: [1, 365], dias_fato_novo: [1, 90], max_participacao_tema: [1, 100], max_participacao_fonte: [1, 100] };
  formulario(area, `<h4>Metas de ${esc(e.carteira.nome)}</h4><p class="sub">Salvar cria uma versão nova; a anterior fica guardada. Meta abaixo do esperado gera alerta e nunca dispara coleta nem IA.</p>
    <div class="row3">${METAS_BANCO.map(([k, t]) => campo(k, t, m[k], VAZIO.includes(k) ? 'vazio: não exige' : '', 'number')).join('')}</div>${campo('observacao', 'Motivo da mudança', '')}`, async v => {
    const p = Object.fromEntries(METAS_BANCO.map(([k, t]) => [k, inteiro(v(k), t, ...LIM[k], VAZIO.includes(k))]));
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
    ${e.div && !(t && t.tema_pai_id) ? `<div class="row3">${campo('estoque', 'Matérias prontas desejadas no tema', t && t.estoque_minimo, 'vazio: vale a regra de prioridade da carteira', 'number')}${campo('teto', 'Avisar concentração acima de (%)', t && t.participacao_maxima, 'só avisa, não tira matéria; vazio: vale o da carteira', 'number')}</div>` : ''}
    ${campo('termos', 'Termos', (c.termos || []).join('; '), 'separados por ponto e vírgula; basta um aparecer no fato')}
    <div class="row3">${campo('tipos', 'Tipos de evento', (c.tipos_evento || []).join('; '))}${campo('modulos', 'Módulos', (c.modulos || []).join('; '))}</div>${campo('descricao', 'Descrição', t && t.descricao)}`, async v => {
    if (!v('nome')) throw new Error('dê um nome ao tema');
    if (!/^[a-z0-9][a-z0-9-]{2,79}$/.test(v('chave'))) throw new Error('chave: 3 a 80 caracteres, minúsculas, números e hífen');
    const crit = Object.fromEntries([['termos', 'termos'], ['tipos_evento', 'tipos'], ['modulos', 'modulos']].map(([k, i]) => [k, lista(v(i))]).filter(x => x[1].length));
    const linha = { nome: v('nome'), descricao: v('descricao') || null, tema_pai_id: v('pai') || null, situacao: v('situacao'), prioridade: inteiro(v('prioridade'), 'Prioridade', 1, 5), criterios: crit,
      intervalo_maximo_horas: inteiro(v('intervalo'), 'Máximo sem verificar', 1, 8760), meta_eventos_janela: inteiro(v('meta'), 'Fatos desejados', 0, 100000, true), participacao_desejada: inteiro(v('desejada'), 'Participação desejada', 0, 100, true) };
    if (e.div && !(t && t.tema_pai_id)) Object.assign(linha, { estoque_minimo: inteiro(v('estoque'), 'Matérias prontas do tema', 0, 1000, true), participacao_maxima: inteiro(v('teto'), 'Avisar concentração', 1, 100, true) });
    const q = t ? sb.from('carteira_temas').update(linha).eq('id', t.id) : sb.from('carteira_temas').insert({ ...linha, chave: v('chave'), carteira_id: e.carteira.id, empresa_id: clienteSelecionado });
    const { data, error } = await q.select('id');
    if (error) throw error;
    if (!data || !data.length) throw new Error(MSG_SEM_PERMISSAO);
  });
}
// IA da carteira: janelas de atualidade e texto do prompt, um registro por módulo, versionado. Nada aqui chama IA.
const CLASSE = [['fato_novo', 'Fato novo'], ['desdobramento', 'Desdobramento'], ['historico', 'Histórico']];
const PARTE = [['orientacao', 'Orientação do módulo'], ['abordagem', 'Como escrever título, subtítulo e pré-release'], ['criterios', 'Critérios de relevância e de gatilho']];
// Operação automática: a chave da carteira, o que falta para ligar, a simulação e os números. Só o master altera.
const MODO = { desligado: 'desligada', simulacao: 'em simulação: mostra o que faria, sem escrever nem chamar IA', piloto: 'em piloto: gera pré-release para o editor' };
const QUEM = { texto_simples: 'texto com os dados oficiais, sem IA', ia: 'IA', especialista: 'especialista', pessoa: 'decisão de uma pessoa' };
const FORA = { anterior_a_ativacao: 'gravado antes da ativação', ja_decidido: 'o editor já decidiu', dispensado_pela_revisao: 'dispensado na revisão', ja_tem_tarefa: 'já está na fila', fora_da_carteira: 'de outra carteira', sem_prova: 'sem prova', sem_fonte: 'sem endereço oficial',
  com_ressalva: 'com ressalva do editor', sem_data: 'sem data', ato_antigo: 'ato antigo', duplicado: 'repetido', sem_nota: 'sem nota', fato_incompleto: 'sem titular ou ato identificado', sem_vinculo_minerario: 'acidente sem vínculo minerário', faixa_d_so_com_pessoa: 'faixa D: só uma pessoa pede', abaixo_da_prioridade: 'abaixo da prioridade', ja_tem_texto: 'já tem texto', ia_em_andamento: 'IA em andamento', ja_analisado_pela_ia: 'já analisado pela IA', limite_do_dia: 'passou do limite do dia' };
const LIMITES = [['max_tarefas_dia', 'Tarefas por dia', 0, 200, 10], ['max_ia_dia', 'Chamadas de IA por dia', 0, 100, 5], ['max_falhas_seguidas', 'Parar depois de falhas seguidas', 1, 50, 3], ['max_rejeicao_pct', 'Parar se o editor recusar (%)', 1, 100, 50], ['min_avaliadas', 'Contar a recusa a partir de (matérias)', 1, 200, 10]];
const contagem = (d, nomes) => Object.entries(d || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => `<li>${n}: ${esc(nomes[k] || k)}</li>`).join('');
async function operacao(area) {
  const eu = e; area.innerHTML = '<p class="sub">Procurando…</p>';
  const [rp, rc, ri] = await Promise.all([sb.rpc('producao_prontidao', { p_carteira: eu.carteira.id }),
    sb.from('carteira_autonomia').select('*').eq('carteira_id', eu.carteira.id).eq('vigente', true).limit(1), sb.rpc('operacao_indicadores', { p_empresa: clienteSelecionado, p_dias: 7 })]);
  if (!vigente(eu)) return;
  if (rp.error) { if (!falta(rp.error)) throw rp.error; area.innerHTML = '<p class="sub">A operação automática ainda não foi instalada neste banco (migração 20270102 pendente).</p>'; return; }
  const pr = rp.data, c = (rc.data || [])[0] || {}, n = ((ri.data && ri.data.carteiras) || []).find(x => x.carteira_id === eu.carteira.id), casos = (ri.data && ri.data.incidentes_abertos) || [], dono = master();
  area.innerHTML = `<div class="regraForm"><h4>Operação automática de ${esc(eu.carteira.nome)}</h4><p>Agora: <strong>${esc(MODO[pr.modo_atual] || pr.modo_atual)}</strong>. Nada é publicado sozinho.</p>
    <h4>O que falta</h4><ul style="margin:6px 0;padding-left:18px">${pr.itens.map(x => `<li>${x.ok ? '✓' : '○'} ${esc(x.item)}${x.detalhe ? ' <span class="sub">' + esc(x.detalhe) + '</span>' : ''}${x.ok || x.para !== 'piloto' ? '' : ' <span class="sub">(só para o piloto)</span>'}</li>`).join('')}</ul>
    ${n ? `<h4>Últimos 7 dias</h4><div style="display:flex;flex-wrap:wrap;gap:10px">${cartao(n.producao.entregues_ao_editor, 'entregues ao editor', n.producao.sem_ia + ' sem IA, ' + n.producao.com_ia + ' com IA')}
      ${cartao(n.aproveitamento.aceitas, 'aceitas', n.aproveitamento.descartadas + ' descartadas, ' + n.aproveitamento.sem_decisao + ' sem decisão')}${cartao(n.producao.esperando_pessoa, 'esperam uma pessoa', n.especialistas.pedidos + ' pedidos a especialista')}
      ${cartao(n.ia.chamadas, 'chamadas de IA', n.ia.tokens + ' tokens' + (n.ia.custo_usd === undefined ? '' : ', US$ ' + Number(n.ia.custo_usd).toFixed(4)))}${cartao(n.coleta.duplicatas_evitadas, 'repetidos evitados', n.coleta.com_falha + ' leituras com falha')}</div>` : ''}
    ${casos.length ? `<h4>Problemas abertos na empresa</h4><ul style="margin:6px 0;padding-left:18px">${casos.map(x => `<li>${esc(x.resumo)} <span class="sub">desde ${esc(quando(x.desde))}${x.vezes > 1 ? ', visto ' + x.vezes + ' vezes' : ''}</span></li>`).join('')}</ul>` : ''}
    <div class="actions"><button class="smallBtn" type="button" data-o="simular">Simular com os últimos 7 dias</button>${dono ? ' <button class="smallBtn" type="button" data-o="alterar">Alterar</button>' : ''}</div><div data-o-area></div></div>`;
  const dentro = area.querySelector('[data-o-area]'), liga = (k, f) => { const b = area.querySelector(`[data-o="${k}"]`); if (b) b.onclick = () => Promise.resolve().then(f).catch(x => { dentro.innerHTML = '<div class="regraErro">' + esc(x.message || String(x)) + '</div>'; }); };
  liga('simular', async () => {
    dentro.innerHTML = '<p class="sub">Simulando…</p>';
    const { data, error } = await sb.rpc('producao_simular', { p_carteira: eu.carteira.id }); if (!vigente(eu)) return; if (error) throw error;
    dentro.innerHTML = `<p>${data.fatos} fatos novos na semana; ${data.virariam_tarefa} virariam tarefa.</p>${data.virariam_tarefa ? '<ul style="margin:6px 0;padding-left:18px">' + contagem(data.por_responsavel, QUEM) + '</ul>' : ''}
      ${Object.keys(data.ficaram_fora).length ? '<p>Ficariam de fora:</p><ul style="margin:6px 0;padding-left:18px">' + contagem(data.ficaram_fora, FORA) + '</ul>' : ''}<p class="sub">Só simulação: nada foi gravado, nenhuma IA e nenhum agente foi chamado.</p>`;
  });
  liga('alterar', () => formulario(area, `<h4>Operação automática de ${esc(eu.carteira.nome)}</h4><p class="sub">Salvar cria uma versão nova. Trocar de modo recomeça a contagem: o que já está no acervo não entra. Desligar esvazia a fila e não mexe no que existe.</p>
    <div class="field"><label>Modo</label><select data-c="modo">${Object.entries(MODO).map(([k, t]) => `<option value="${k}"${pr.modo_atual === k ? ' selected' : ''}${k === 'piloto' && !pr.pode_ir_ao_piloto && pr.modo_atual !== 'piloto' ? ' disabled' : ''}>${esc(t)}</option>`).join('')}</select></div>
    <div class="field"><label>Uso de IA</label><select data-c="politica_ia"><option value="quando_necessario"${c.politica_ia === 'nunca' ? '' : ' selected'}>só quando os dados não bastam</option><option value="nunca"${c.politica_ia === 'nunca' ? ' selected' : ''}>nunca</option></select></div>
    <div class="field"><label>Fato sem nota</label><select data-c="aceita_sem_nota"><option value="false"${c.aceita_sem_nota ? '' : ' selected'}>não entra</option><option value="true"${c.aceita_sem_nota ? ' selected' : ''}>entra no fim da fila</option></select><div class="sub">Outorga não recebe nota na coleta.</div></div>
    <div class="row3">${LIMITES.map(([k, t, , , pad]) => campo(k, t, c[k] === undefined ? pad : c[k], '', 'number')).join('')}</div>${campo('observacao', 'Motivo da mudança', '')}`, async v => {
    const p = { modo: v('modo'), politica_ia: v('politica_ia'), aceita_sem_nota: v('aceita_sem_nota') === 'true', observacao: v('observacao') || null, ...Object.fromEntries(LIMITES.map(([k, t, a, b]) => [k, inteiro(v(k), t, a, b)])) };
    const { error } = await sb.rpc('carteira_autonomia_salvar', { p_carteira: eu.carteira.id, p }); if (error) throw error;
  }));
}
async function ia(area, modulo) {
  const eu = e, dono = master(); area.innerHTML = '<p class="sub">Procurando…</p>';
  const { data, error } = await sb.from('carteira_ia').select('modulo, versao, atualidade, prompt, observacao, created_at').eq('carteira_id', eu.carteira.id).eq('vigente', true).order('modulo');
  if (!vigente(eu)) return;
  if (error) { if (!falta(error)) throw error; area.innerHTML = '<p class="sub">A configuração de IA por carteira ainda não foi instalada neste banco (migração 20261231 pendente).</p>'; return; }
  if (!data.length) { area.innerHTML = '<p class="sub">Esta carteira não tem configuração de IA. Sem ela, nenhum fato desta carteira vai para a IA.</p>'; return; }
  const c = data.find(x => x.modulo === modulo) || data[0], a = c.atualidade, ler = dono ? '' : ' disabled';
  area.innerHTML = `<div class="regraForm"><h4>IA de ${esc(eu.carteira.nome)}</h4>
    ${data.length > 1 ? '<div class="actions">' + data.map(x => `<button class="smallBtn" type="button" data-mod="${esc(x.modulo)}"${x === c ? ' disabled' : ''}>${esc(x.modulo.toUpperCase())}</button>`).join(' ') + '</div>' : ''}
    <p class="sub">Módulo ${esc(c.modulo.toUpperCase())}, versão ${c.versao}, de ${esc(quando(c.created_at))}. Salvar cria uma versão nova e não refaz nenhuma análise já feita.</p>
    <h4>Atualidade</h4><div class="row3">${campo('dias_fato_novo', 'Fato novo: ato de até (dias)', a.dias_fato_novo, 'sem história anterior no Radar', 'number')}${campo('dias_desdobramento', 'Desdobramento: ato de até (dias)', a.dias_desdobramento, 'em caso que já tinha história', 'number')}${campo('dias_mesmo_fato', 'Mesmo fato: atos com até (dias) de diferença', a.dias_mesmo_fato, 'decisão e publicação contam uma vez', 'number')}</div>
    <div class="field"><label>O que pode ir para a IA</label>${CLASSE.map(([k, n]) => `<label style="display:inline-block;margin-right:14px"><input type="checkbox" data-classe="${k}"${a.classes.includes(k) ? ' checked' : ''}> ${n}</label>`).join('')}</div>
    ${campo('marcos', 'Marcos do processo que renovam o caso', a.marcos.join('; '), 'separados por ponto e vírgula; vazio: só a data do evento e novidade comprovada')}
    <div class="actions"><button class="smallBtn" type="button" data-simular>Ver quantos fatos cada classe tem</button></div><div class="sub" data-conta></div>
    <h4>Texto do prompt</h4><p class="sub">As travas ficam no sistema e não mudam aqui: só usar o dossiê, citar a evidência, não inventar, não dar nota e não liberar publicação.</p>
    ${PARTE.map(([k, n]) => `<div class="field"><label>${esc(n)}</label><textarea style="width:100%" rows="${k === 'orientacao' ? 3 : 8}" data-c="${k}">${esc(c.prompt[k])}</textarea></div>`).join('')}
    ${dono ? campo('observacao', 'Motivo da mudança', '') : ''}<div class="regraErros"></div>
    ${dono ? '<button class="smallBtn" type="button" data-ok>Salvar</button> ' : ''}<button class="smallBtn" type="button" data-nao>Fechar</button></div>`;
  if (ler) area.querySelectorAll('textarea, input').forEach(x => { x.disabled = true; });
  const v = k => area.querySelector(`[data-c="${k}"]`).value.trim(), erro = x => { area.querySelector('.regraErros').innerHTML = x ? '<div class="regraErro">' + esc(x.message || String(x)) + '</div>' : ''; };
  const atualidade = () => {
    const classes = [...area.querySelectorAll('[data-classe]')].filter(x => x.checked).map(x => x.dataset.classe);
    if (!classes.length) throw new Error('Escolha ao menos uma classe.');
    return { dias_fato_novo: inteiro(v('dias_fato_novo'), 'Fato novo', 1, 365), dias_desdobramento: inteiro(v('dias_desdobramento'), 'Desdobramento', 1, 730), dias_mesmo_fato: inteiro(v('dias_mesmo_fato'), 'Mesmo fato', 0, 90), marcos: lista(v('marcos')), classes };
  };
  area.querySelectorAll('[data-mod]').forEach(b => { b.onclick = () => ia(area, b.dataset.mod).catch(x => { area.innerHTML = '<div class="regraErro">' + esc(x.message || String(x)) + '</div>'; }); });
  area.querySelector('[data-nao]').onclick = () => { area.innerHTML = ''; };
  area.querySelector('[data-simular]').onclick = async b => {
    b.target.disabled = true; erro(null);
    try {
      const r = await sb.rpc('carteira_ia_simular', { p_carteira: eu.carteira.id, p_modulo: c.modulo, p_atualidade: atualidade() });
      if (!vigente(eu)) return; if (r.error) throw r.error;
      const n = r.data.classes;
      area.querySelector('[data-conta]').textContent = `${r.data.total} fatos em apuração: ${n.fato_novo} fato(s) novo(s), ${n.desdobramento} desdobramento(s), ${n.historico} histórico(s) e ${n.sem_data} sem data. Ainda sem análise e nas classes marcadas: ${r.data.sem_ia_nas_classes}.`;
    } catch (x) { erro(x); } finally { b.target.disabled = false; }
  };
  if (dono) area.querySelector('[data-ok]').onclick = async b => {
    b.target.disabled = true; erro(null);
    try {
      exigir();
      const r = await sb.rpc('carteira_ia_salvar', { p_carteira: eu.carteira.id, p_modulo: c.modulo, p_atualidade: atualidade(), p_prompt: Object.fromEntries(PARTE.map(([k]) => [k, v(k)])), p_observacao: v('observacao') || null });
      if (r.error) throw r.error;
      if (vigente(eu)) await ia(area, c.modulo);
    } catch (x) { b.target.disabled = false; erro(x); }
  };
}
window.CarteiraGestao = { abrir };
})();
