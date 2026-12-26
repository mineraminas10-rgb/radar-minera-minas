/* Motor das regras genéricas no navegador: valida e simula com uma amostra colada na tela. Nunca grava nem coleta.
   É a tradução de coletores/comum/motor_regras.py e de adaptadores.erros_captura; test_regras_js.py compara os dois
   sobre os mesmos casos. Mudou lá, mude aqui. */
(function (raiz) {
'use strict';
const STATUS_INICIAIS = ['novo', 'em_apuracao', 'rascunho'], IA_ACEITA = ['nunca', 'clique_humano'];
const CAMPOS_EVENTO = ['titulo_fato', 'resumo_factual', 'empresa', 'cnpj', 'municipio', 'atividade', 'decisao', 'modalidade', 'classe',
  'processo', 'data_evento', 'data_publicacao', 'situacao_processual', 'instrumento', 'empreendimento', 'estrutura', 'palavras_chave'];
const CAMPOS_ALMG = ['chave_ato', 'proposicao', 'rotulo', 'tipo_proposicao', 'numero', 'ano', 'tipo_ato', 'data', 'pagina', 'trecho', 'vinculo', 'arquivo'];
const DIAS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sab', 'dom'], FORMAS = ['termos', 'igual', 'minimo', 'maximo', 'preenchido'];
const obj = v => v !== null && typeof v === 'object' && !Array.isArray(v), num = v => typeof v === 'number';
const extras = (o, aceitas) => Object.keys(o).filter(k => !aceitas.includes(k)).sort();
const moldes = s => [...String(s || '').matchAll(/\{([\p{L}\p{N}_]+)\}/gu)].map(m => m[1]);

function normalizar(v) {
  return String(v === null || v === undefined ? '' : v).normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();
}
function numero(v) {
  if (typeof v === 'boolean' || v === null || v === undefined) return null;
  if (num(v)) return v;
  let s = String(v).replace(/[R$\s]/g, '');
  if (/^(-?\d{1,3}(\.\d{3})*(,\d+)?|-?\d+,\d+)$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
  return /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(s) ? parseFloat(s) : null;
}
function data(v) {
  if (num(v) && v > 1e11) return new Date(v).toISOString().slice(0, 10);
  const s = String(v || '').trim();
  for (const [re, ordem] of [[/^(\d{4})-(\d{2})-(\d{2})$/, [1, 2, 3]], [/^(\d{2})\/(\d{2})\/(\d{4})$/, [3, 2, 1]]]) {
    const m = s.slice(0, 10).match(re); if (m) { const d = ordem.map(i => m[i]).join('-'); if (valida(d)) return d; }
  }
  const m = s.slice(0, 8).match(/^(\d{4})(\d{2})(\d{2})$/);
  return m && valida(m.slice(1, 4).join('-')) ? m.slice(1, 4).join('-') : null;
}
function valida(iso) { const d = new Date(iso + 'T00:00:00Z'); return !isNaN(d) && d.toISOString().slice(0, 10) === iso; }
function menosDias(iso, n) { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() - n); return d.toISOString().slice(0, 10); }

function atende(c, campos) {
  if ('termos' in c) {
    const texto = c.campos.map(k => normalizar(campos[k]));
    const tem = termo => {
      const t = normalizar(termo);
      if (!c.palavra_inteira) return texto.some(x => x.includes(t));
      const re = new RegExp('(?<![\\p{L}\\p{N}_])' + t.replace(/[.*+?^${}()|[\]\\\/-]/g, m => '\\' + m) + '(?![\\p{L}\\p{N}_])', 'u');
      return texto.some(x => re.test(x));
    };
    const achados = c.termos.map(tem);
    return c.modo === 'todos' ? achados.every(Boolean) : achados.some(Boolean);
  }
  const v = campos[c.campo];
  if ('igual' in c) return c.igual.map(normalizar).includes(normalizar(v));
  if ('preenchido' in c) return (normalizar(v) !== '') === c.preenchido;
  const n = numero(v);
  if (n === null) return false;
  return 'minimo' in c ? n >= c.minimo : n <= c.maximo;
}
function descrever(c) {
  if (c.nome) return c.nome;
  const alvo = c.campos ? c.campos.join('/') : c.campo, f = FORMAS.find(k => k in c);
  return f ? alvo + ' ' + f + ' ' + JSON.stringify(c[f]) : alvo;
}

// -- validação ------------------------------------------------------------------------------------------------
function errosCond(onde, c, campos) {
  if (!obj(c)) return [onde + ': precisa ser um objeto'];
  const formas = FORMAS.filter(f => f in c);
  if (formas.length !== 1) return [onde + ': use exatamente uma destas formas: ' + FORMAS.join(', ')];
  const f = formas[0], erros = [];
  const sobra = extras(c, ['nome', f].concat(f === 'termos' ? ['campos', 'modo', 'palavra_inteira'] : ['campo']));
  if (sobra.length) erros.push(onde + ': chaves desconhecidas ' + sobra.join(', '));
  const usados = f === 'termos' ? c.campos : [c.campo];
  if (!Array.isArray(usados) || !usados.length) return erros.concat(onde + ': campos precisa ser uma lista');
  usados.filter(k => !campos.includes(k)).forEach(k => erros.push(onde + ': campo ' + k + ' não é lido na captura'));
  if (f === 'termos' || f === 'igual') {
    if (!Array.isArray(c[f]) || !c[f].length || c[f].some(t => !['string', 'number', 'boolean'].includes(typeof t) || !String(t).trim()))
      erros.push(onde + '.' + f + ': lista sem item vazio');
    if (f === 'termos' && !['qualquer', 'todos'].includes(c.modo === undefined ? 'qualquer' : c.modo)) erros.push(onde + ".modo: 'qualquer' ou 'todos'");
  } else if ((f === 'minimo' || f === 'maximo') && !num(c[f])) erros.push(onde + '.' + f + ': precisa ser número');
  else if (f === 'preenchido' && typeof c[f] !== 'boolean') erros.push(onde + '.preenchido: true ou false');
  return erros;
}
function camposLidos(cfg) { return cfg.adaptador === 'almg-diario' ? CAMPOS_ALMG : Object.keys((cfg.captura || {}).campos || {}); }

function errosCaptura(item, nome, captura) {
  const aceitos = item.captura || {}, erros = [];
  if (!obj(captura)) return ['captura: precisa ser um objeto'];
  const ok = { texto: v => typeof v === 'string', objeto: obj, lista: Array.isArray, inteiro: v => Number.isInteger(v) && v > 0, opcao: v => typeof v === 'string' };
  Object.entries(captura).forEach(([k, v]) => {
    if (!aceitos[k]) erros.push('captura.' + k + ': ' + nome + ' não aceita');
    else if (!ok[aceitos[k].tipo](v)) erros.push('captura.' + k + ': precisa ser ' + aceitos[k].tipo);
    else if (aceitos[k].tipo === 'opcao' && !aceitos[k].opcoes.includes(v)) erros.push('captura.' + k + ': aceitos ' + aceitos[k].opcoes.join(', '));
  });
  const vazio = v => !v || (typeof v === 'object' && !Object.keys(v).length);
  Object.entries(aceitos).forEach(([k, d]) => { if (d.obrigatorio && vazio(captura[k])) erros.push('captura.' + k + ': obrigatório para ' + nome); });
  if (obj(captura.campos) && Object.values(captura.campos).some(c => typeof c !== 'string' || !c)) erros.push('captura.campos: cada campo precisa do caminho na resposta (texto)');
  const p = captura.pagina;
  if (obj(p)) {
    const d = extras(p, ['onde', 'campo', 'inicio', 'passo', 'max_paginas', 'total_paginas', 'total_registros']);
    if (d.length) erros.push('captura.pagina: chaves desconhecidas ' + d.join(', '));
    if (!p.campo) erros.push('captura.pagina.campo: obrigatório');
    if (!['parametros', 'corpo'].includes(p.onde === undefined ? 'parametros' : p.onde)) erros.push("captura.pagina.onde: use 'parametros' ou 'corpo'");
  }
  return erros;
}
function errosRegraGenerica(cfg) {
  const erros = [], campos = camposLidos(cfg);
  const secao = (nome, aceitas) => {
    const s = cfg[nome];
    if (!obj(s)) { erros.push(nome + ': ausente ou não é um objeto'); return null; }
    const d = extras(s, aceitas); if (d.length) erros.push(nome + ': chaves desconhecidas ' + d.join(', '));
    return Object.keys(s).length ? s : null;
  };
  const conhecidos = (onde, l) => {
    if (!Array.isArray(l) || !l.length) { erros.push(onde + ': lista com pelo menos um campo'); return; }
    l.filter(c => !campos.includes(c)).forEach(c => erros.push(onde + ': campo ' + c + ' não é lido na captura'));
  };
  const ident = secao('identidade', ['prefixo', 'campos']);
  if (ident) {
    if (typeof ident.prefixo !== 'string' || !/^[a-z0-9][a-z0-9-]{2,40}-$/.test(ident.prefixo)) erros.push('identidade.prefixo: minúsculas, números e hífen, terminando em hífen');
    conhecidos('identidade.campos', ident.campos);
  }
  const fil = secao('filtros', ['incluir', 'excluir', 'janela']) || {};
  ['incluir', 'excluir'].forEach(lado => {
    const l = fil[lado] === undefined ? [] : fil[lado];
    if (!Array.isArray(l)) { erros.push('filtros.' + lado + ': precisa ser uma lista'); return; }
    l.forEach((c, i) => erros.push(...errosCond('filtros.' + lado + '[' + i + ']', c, campos)));
  });
  const j = fil.janela;
  if (j !== undefined && j !== null) {
    if (!obj(j) || !campos.includes(j.campo)) erros.push('filtros.janela.campo: precisa ser um campo lido na captura');
    else if (!Number.isInteger(j.dias_atras) || j.dias_atras < 0 || !['pendencia', 'descartar', 'aceitar'].includes(j.sem_data === undefined ? 'pendencia' : j.sem_data)
      || typeof (j.incluir_futuro === undefined ? true : j.incluir_futuro) !== 'boolean' || extras(j, ['campo', 'dias_atras', 'incluir_futuro', 'sem_data']).length)
      erros.push('filtros.janela: dias_atras inteiro, incluir_futuro true/false, sem_data pendencia|descartar|aceitar');
  }
  const nov = secao('novidade', ['vigiar']); if (nov) conhecidos('novidade.vigiar', nov.vigiar);
  const ev = secao('evento', ['tipo_evento', 'titulo', 'mapa', 'fixos', 'url']);
  if (ev) {
    if (typeof ev.tipo_evento !== 'string' || !/^[a-z0-9_]{3,60}$/.test(ev.tipo_evento)) erros.push('evento.tipo_evento: minúsculas, números e sublinhado');
    if (typeof ev.titulo !== 'string' || !ev.titulo.trim()) erros.push('evento.titulo: ausente');
    if (ev.url !== null && ev.url !== undefined && !/^https?:\/\//.test(String(ev.url))) erros.push('evento.url: endereço começando com https://');
    ['titulo', 'url'].forEach(n => moldes(ev[n]).filter(c => !campos.includes(c)).forEach(c => erros.push('evento.' + n + ': campo ' + c + ' não é lido na captura')));
    ['mapa', 'fixos'].forEach(n => {
      const b = ev[n] === null || ev[n] === undefined ? {} : ev[n];
      if (!obj(b)) { erros.push('evento.' + n + ': precisa ser um objeto'); return; }
      Object.keys(b).filter(k => !CAMPOS_EVENTO.includes(k)).forEach(k => erros.push('evento.' + n + '.' + k + ': não é campo de evento'));
    });
    if (obj(ev.mapa)) Object.entries(ev.mapa).filter(([, c]) => !campos.includes(c)).forEach(([k, c]) => erros.push('evento.mapa.' + k + ': campo ' + c + ' não é lido na captura'));
  }
  const pon = secao('pontuacao', ['base', 'gatilhos', 'redutores', 'tetos', 'pisos']);
  const lista = (s, bloco) => {
    if (s[bloco] === undefined || Array.isArray(s[bloco])) return s[bloco] || [];
    erros.push('pontuacao.' + bloco + ': precisa ser uma lista'); return [];
  };
  if (pon) {
    const b = pon.base === undefined ? 0 : pon.base;
    if (!num(b) || b < 0 || b > 100) erros.push('pontuacao.base: entre 0 e 100');
    [['gatilhos', 'pontos', 1], ['redutores', 'pontos', -1], ['tetos', 'maximo', 0], ['pisos', 'minimo', 0]].forEach(([bloco, valor, sinal]) => lista(pon, bloco).forEach((g, i) => {
      const onde = 'pontuacao.' + bloco + '[' + i + ']';
      if (!obj(g) || Object.keys(g).sort().join() !== ['nome', 'quando', valor].sort().join()) { erros.push(onde + ': precisa de nome, quando e ' + valor); return; }
      const n = g[valor];
      if (!num(n) || (sinal && n * sinal <= 0) || n < -100 || n > 100) erros.push(onde + '.' + valor + ': ' + (sinal === 1 ? 'positivo' : sinal ? 'negativo' : 'entre 0 e 100'));
      erros.push(...errosCond(onde + '.quando', g.quando, campos));
    }));
  }
  const enc = secao('encaminhamento', ['status_inicial', 'revisao_inicial', 'prioridades_fila', 'ia']);
  if (enc) {
    if (!STATUS_INICIAIS.includes(enc.status_inicial)) erros.push('encaminhamento.status_inicial: aceitos ' + STATUS_INICIAIS.join(', '));
    if (enc.revisao_inicial !== 'Pendente') erros.push("encaminhamento.revisao_inicial: a coleta sempre entra como 'Pendente'");
    if (!IA_ACEITA.includes(enc.ia)) erros.push('encaminhamento.ia: aceitos ' + IA_ACEITA.join(', ') + '; IA automática não é permitida');
    if (!Array.isArray(enc.prioridades_fila) || enc.prioridades_fila.some(p => !['A', 'B', 'C', 'D'].includes(p))) erros.push('encaminhamento.prioridades_fila: lista com A, B, C, D');
  }
  return erros;
}
function secoes(d, prefixo, saida) {
  saida = saida || {};
  Object.entries(d).forEach(([k, v]) => { saida[(prefixo || '') + k] = v; if (obj(v)) secoes(v, (prefixo || '') + k + '.', saida); });
  return saida;
}
const LIVRES = ['tipo_marco_por_ato', 'portas_texto', 'portas_estruturadas'];
const livre = c => c.split('.').slice(0, -1).some(p => LIVRES.includes(p));

/* Erros da regra. `base` é a carta-base do módulo (cartas/base/<tema>.json); sem ela, o formato do módulo não é conferido aqui. */
function errosConfig(cfg, catalogo, base) {
  if (!obj(cfg)) return ['a configuração precisa ser um objeto'];
  const erros = [];
  if (cfg.schema !== 'radar-regra/1') erros.push("schema: precisa ser 'radar-regra/1'");
  if (typeof cfg.chave !== 'string' || !/^[a-z0-9][a-z0-9-]{2,79}$/.test(cfg.chave)) erros.push('chave: 3 a 80 caracteres, minúsculas, números e hífen');
  const item = catalogo[cfg.adaptador];
  if (!item) return erros.concat('adaptador ' + cfg.adaptador + ' não existe');
  const porTipo = { modulo: ['modulos', 'herda', 'usa_filtro'], filtro: ['filtro'],
    generico: ['captura', 'identidade', 'filtros', 'novidade', 'evento', 'pontuacao', 'encaminhamento'] }[item.tipo];
  const d = extras(cfg, ['schema', 'chave', 'adaptador', 'descricao', 'execucao'].concat(porTipo));
  if (d.length) erros.push('seções que não valem para ' + cfg.adaptador + ': ' + d.join(', '));
  if (item.tipo !== 'filtro') {
    const ex = cfg.execucao;
    if (!obj(ex)) erros.push('execucao: ausente');
    const e = obj(ex) ? ex : {}, dias = e.dias_semana;
    if (!Array.isArray(dias) || !dias.length || dias.some(x => !DIAS.includes(x)) || new Set(dias).size !== dias.length) erros.push('execucao.dias_semana: escolha pelo menos um dia');
    if (!Number.isInteger(e.timeout_minutos) || e.timeout_minutos < 5 || e.timeout_minutos > 360) erros.push('execucao.timeout_minutos: inteiro entre 5 e 360');
    const ordem = e.ordem === undefined ? 100 : e.ordem;
    if (!Number.isInteger(ordem) || ordem < 0) erros.push('execucao.ordem: inteiro a partir de 0');
    if (item.tipo === 'modulo' && e.parametros !== undefined && e.parametros !== null) {
      if (!obj(e.parametros) && !(Array.isArray(e.parametros) && !e.parametros.length)) erros.push('execucao.parametros: precisa ser um objeto');
      else extras(e.parametros, item.parametros || []).forEach(k => erros.push('execucao.parametros.' + k + ': ' + cfg.adaptador + ' não aceita (aceitos: ' + (item.parametros || []).join(', ') + ')'));
    }
    if (item.tipo === 'generico' && e.parametros && Object.keys(e.parametros).length) erros.push('execucao.parametros: só existe em regra de módulo; use captura');
  }
  const formato = (secao, corpo, herda) => {
    if (!base) return;
    const b = secoes(base[secao]), c = secoes(corpo);
    Object.keys(c).filter(k => !(k in b) && !livre(k)).forEach(k => erros.push(secao + '.' + k + ': chave desconhecida para ' + item.tema));
    Object.keys(c).filter(k => k in b && b[k] !== null).forEach(k => {
      if (obj(c[k]) !== obj(b[k]) || (Array.isArray(c[k]) && !Array.isArray(b[k]))) erros.push(secao + '.' + k + ': formato diferente do esperado');
      else if (Array.isArray(b[k]) && b[k].length && !(Array.isArray(c[k]) && c[k].length)) erros.push(secao + '.' + k + ': precisa ser uma lista com pelo menos um item');
    });
    if (!herda) {
      const faltam = Object.keys(b).filter(k => !(k in c) && !livre(k));
      faltam.filter(k => !faltam.some(f => k.startsWith(f + '.'))).forEach(k => erros.push(secao + '.' + k + ': ausente (inclua ou use herda: carta-base)'));
    }
  };
  if (item.tipo === 'modulo') {
    if (!obj(cfg.modulos) || Object.keys(cfg.modulos).join() !== cfg.adaptador) return erros.concat('modulos: precisa ter exatamente o bloco ' + cfg.adaptador);
    if (![undefined, null, 'carta-base'].includes(cfg.herda)) erros.push("herda: aceito 'carta-base'");
    formato('modulos', cfg.modulos, cfg.herda === 'carta-base');
    if (item.filtro && !cfg.usa_filtro) erros.push('usa_filtro: ' + cfg.adaptador + ' aplica o filtro de descoberta; diga a chave da regra de filtro');
  } else if (item.tipo === 'generico') erros.push(...errosCaptura(item, cfg.adaptador, cfg.captura || {}), ...errosRegraGenerica(cfg));
  else if (!obj(cfg.filtro)) erros.push('filtro: ausente');
  else formato('filtro', cfg.filtro, false);
  return erros;
}

// -- leitura da amostra e avaliação -----------------------------------------------------------------------------
function noCaminho(dado, caminho) {
  if (caminho === '' || caminho === '.') return dado;
  for (const p of caminho.split('.')) {
    if (obj(dado)) dado = dado[p];
    else if (Array.isArray(dado) && /^\d+$/.test(p) && +p < dado.length) dado = dado[+p];
    else return null;
  }
  return dado === undefined ? null : dado;
}
function lerAmostra(cfg, texto) {
  const c = cfg.captura || {};
  if (cfg.adaptador === 'csv-tabela') {
    const sep = c.separador || ';', linhas = texto.replace(/^\uFEFF/, '').split(/\r?\n/).filter(l => l.trim());
    const partir = l => { const s = []; let a = '', q = false; for (let i = 0; i < l.length; i++) { const x = l[i];
      if (x === '"') { if (q && l[i + 1] === '"') { a += '"'; i++; } else q = !q; } else if (x === sep && !q) { s.push(a); a = ''; } else a += x; } s.push(a); return s; };
    const cab = partir(linhas[0] || '');
    return linhas.slice(1).map(l => { const v = partir(l); return Object.fromEntries(Object.entries(c.campos).map(([n, col]) => [n, cab.includes(col) ? v[cab.indexOf(col)] ?? null : null])); });
  }
  const bruto = JSON.parse(texto), caminho = cfg.adaptador === 'ckan-datastore' ? 'result.records' : (c.lista || '.');
  if (cfg.adaptador === 'almg-diario') { if (!Array.isArray(bruto)) throw new Error('cole uma lista de atos já lidos'); return bruto; }
  let lista = Array.isArray(bruto) && caminho !== '.' ? bruto : noCaminho(bruto, caminho);
  if (obj(lista)) lista = [lista];
  if (!Array.isArray(lista)) throw new Error('não há lista em "' + caminho + '" nesta amostra');
  return lista.map(i => Object.fromEntries(Object.entries(c.campos).map(([n, cam]) => [n, noCaminho(i, cam)])));
}
async function idEvento(cfg, campos) {
  const partes = [];
  for (const c of cfg.identidade.campos) {
    const v = campos[c];
    if (v === null || v === undefined || !String(v).trim()) return null;
    partes.push(normalizar(v).replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''));
  }
  let chave = partes.join('-');
  if (chave.length > 80) {
    const h = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(chave));
    chave = [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('').slice(0, 24);
  }
  return cfg.identidade.prefixo + chave;
}
function preencher(molde, campos) {
  return molde.replace(/\{([\p{L}\p{N}_]+)\}/gu, (_, c) => campos[c] === null || campos[c] === undefined ? 'não informado' : String(campos[c])).replace(/\s+/g, ' ').trim();
}
function pontuar(cfg, campos) {
  const p = cfg.pontuacao, bloco = (n, v) => Object.fromEntries((p[n] || []).filter(g => atende(g.quando, campos)).map(g => [g.nome, g[v]]));
  const gatilhos = bloco('gatilhos', 'pontos'), redutores = bloco('redutores', 'pontos'), tetos = bloco('tetos', 'maximo'), pisos = bloco('pisos', 'minimo');
  let n = (p.base || 0) + [...Object.values(gatilhos), ...Object.values(redutores)].reduce((a, b) => a + b, 0);
  if (Object.keys(tetos).length) n = Math.min(n, ...Object.values(tetos));
  if (Object.keys(pisos).length) n = Math.max(n, ...Object.values(pisos));  // o piso prevalece sobre o teto
  return { pontos: Math.max(0, Math.min(100, n)), gatilhos, redutores, tetos, pisos };
}
async function avaliar(cfg, campos, bandas, hoje) {
  const id = await idEvento(cfg, campos), fora = (situacao, motivo) => ({ situacao, motivo, id_evento: id });
  if (id === null) return fora('pendencia', 'sem_identidade:' + cfg.identidade.campos.join(','));
  const f = cfg.filtros;
  for (const c of f.excluir || []) if (atende(c, campos)) return fora('descartado', 'exclusao:' + descrever(c));
  for (const c of f.incluir || []) if (!atende(c, campos)) return fora('descartado', 'fora_do_criterio:' + descrever(c));
  const j = f.janela;
  if (j) {
    const d = data(campos[j.campo]), falta = j.sem_data || 'pendencia';
    if (d === null) { if (falta !== 'aceitar') return fora(falta === 'pendencia' ? 'pendencia' : 'descartado', 'sem_data:' + j.campo); }
    else if (d < menosDias(hoje, j.dias_atras)) return fora('descartado', 'fora_da_janela:' + d);
    else if (d > hoje && j.incluir_futuro === false) return fora('descartado', 'data_futura:' + d);
  }
  const s = pontuar(cfg, campos), prioridade = ['A', 'B', 'C'].find(l => s.pontos >= bandas[l]) || 'D';
  return { situacao: 'selecionado', motivo: 'selecionado_pela_regra', id_evento: id, titulo: preencher(cfg.evento.titulo, campos), pontos: s.pontos, prioridade,
    na_fila: cfg.encaminhamento.prioridades_fila.includes(prioridade), memoria: s };
}
async function simular(cfg, texto, bandas, hoje) {
  const vistos = new Set(), saida = [];
  for (const campos of lerAmostra(cfg, texto)) {
    let a = await avaliar(cfg, campos, bandas, hoje);
    if (a.situacao === 'selecionado') { if (vistos.has(a.id_evento)) a = { situacao: 'duplicata', motivo: 'repetido_na_mesma_leitura', id_evento: a.id_evento }; else vistos.add(a.id_evento); }
    saida.push(a);
  }
  return saida;
}
const api = { errosConfig, simular, avaliar, camposLidos, numero, data, DIAS, FORMAS };
if (typeof module !== 'undefined' && module.exports) module.exports = api; else raiz.RegrasMotor = api;
})(typeof window === 'undefined' ? globalThis : window);
