/* Motor das regras genéricas no navegador: valida e simula com uma amostra colada na tela. Nunca grava nem coleta.
   É a tradução de coletores/comum/motor_regras.py e de adaptadores.erros_captura; test_regras_js.py compara os dois
   sobre os mesmos casos. Mudou lá, mude aqui. */
(function (raiz) {
'use strict';
const STATUS_INICIAIS = ['novo', 'em_apuracao', 'rascunho'], IA_ACEITA = ['nunca', 'clique_humano'];
const CAMPOS_EVENTO = ['titulo_fato', 'resumo_factual', 'empresa', 'cnpj', 'municipio', 'atividade', 'decisao', 'modalidade', 'classe',
  'processo', 'data_evento', 'data_publicacao', 'situacao_processual', 'instrumento', 'empreendimento', 'estrutura', 'palavras_chave'];
const CAMPOS_DIARIO_MG = ['chave_norma', 'tipo', 'numero', 'ano', 'titulo', 'ementa', 'orgao', 'data_ato', 'data_publicacao', 'edicao', 'extra', 'pagina',
  'contexto', 'causas', 'consequencias', 'contexto_termos', 'causas_termos', 'consequencias_termos'];
const CAMPOS_ALMG = ['chave_ato', 'proposicao', 'rotulo', 'tipo_proposicao', 'numero', 'ano', 'tipo_ato', 'data', 'pagina', 'trecho', 'vinculo', 'arquivo', 'errata', 'url_pdf'];
const DIAS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sab', 'dom'], FORMAS = ['termos', 'igual', 'minimo', 'maximo', 'preenchido'];
const QUANTIDADE = 'quantidade';   // criado pelo agrupamento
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
      const re = new RegExp('(?<![\\p{L}\\p{N}_])' + t.replace(/[.*+?^${}()|[\]\\]/g, m => '\\' + m) + '(?![\\p{L}\\p{N}_])', 'u');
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
function camposLidos(cfg) {
  if (cfg.adaptador === 'almg-diario') return CAMPOS_ALMG;
  if (cfg.adaptador === 'diario-executivo-mg') return CAMPOS_DIARIO_MG;
  const c = cfg.captura || {}, d = obj(c.expandir) && obj(c.expandir.campos) ? c.expandir.campos : {};
  return Object.keys(obj(c.campos) ? c.campos : {}).concat(Object.keys(d));
}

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
  if (Array.isArray(captura.mais_urls) && captura.mais_urls.some(u => typeof u !== 'string' || !u.startsWith('https://'))) erros.push('captura.mais_urls: endereços começando com https://');
  (item.captura_um_de || []).forEach(g => { if (g.filter(k => !vazio(captura[k])).length !== 1) erros.push('captura: informe exatamente um entre ' + g.join(', ')); });
  if (obj(captura.campos) && Object.values(captura.campos).some(c => typeof c !== 'string' || !c)) erros.push('captura.campos: cada campo precisa do caminho na resposta (texto)');
  const x = captura.expandir, texto = v => typeof v === 'string' && v !== '';
  if (obj(x)) {
    const base = obj(captura.campos) ? Object.keys(captura.campos) : [], usados = moldes(x.url), novos = x.campos, d = extras(x, ['url', 'lista', 'campos', 'max_itens', 'vazio']);
    if (d.length) erros.push('captura.expandir: chaves desconhecidas ' + d.join(', '));
    if (!texto(x.url) || !x.url.startsWith('https://')) erros.push('captura.expandir.url: endereço começando com https://');
    else if (!usados.length || usados.some(c => !base.includes(c))) erros.push('captura.expandir.url: use {campo} com um campo lido na lista');
    if (!texto(x.lista)) erros.push('captura.expandir.lista: obrigatório');
    if (!obj(novos) || !Object.keys(novos).length || Object.values(novos).some(c => !texto(c))) erros.push('captura.expandir.campos: cada campo precisa do caminho na resposta (texto)');
    else if (Object.keys(novos).some(c => base.includes(c))) erros.push('captura.expandir.campos: há nome repetido da lista');
    if (x.max_itens !== undefined && !(Number.isInteger(x.max_itens) && x.max_itens >= 1)) erros.push('captura.expandir.max_itens: inteiro a partir de 1');
    if (x.vazio !== undefined && !['manter', 'descartar'].includes(x.vazio)) erros.push('captura.expandir.vazio: manter ou descartar');
  }
  Object.entries(obj(captura.recortes) ? captura.recortes : {}).forEach(([n, r]) => {
    if (!obj(captura.campos) || !(n in captura.campos)) erros.push('captura.recortes.' + n + ': não é um campo lido');
    try {
      if (typeof r !== 'string') throw new Error();
      if (new RegExp(r + '|').exec('').length !== 2) erros.push('captura.recortes.' + n + ': a expressão precisa de um grupo');
    } catch (e) { erros.push('captura.recortes.' + n + ': expressão inválida'); }
  });
  const p = captura.pagina;
  if (obj(p)) {
    const html = nome === 'html-lista', parar = p.parar_antes_de;
    const d = extras(p, ['onde', 'campo', 'inicio', 'passo', 'max_paginas'].concat(html ? ['parar_antes_de'] : ['total_paginas', 'total_registros']));
    if (html && parar !== undefined && parar !== null && !(obj(parar) && Object.keys(parar).sort().join() === 'campo,dias' && obj(captura.campos)
      && parar.campo in captura.campos && Number.isInteger(parar.dias) && parar.dias > 0)) erros.push('captura.pagina.parar_antes_de: campo (data lida) e dias (inteiro a partir de 1)');
    if (d.length) erros.push('captura.pagina: chaves desconhecidas ' + d.join(', '));
    if (!p.campo) erros.push('captura.pagina.campo: obrigatório');
    if (!['parametros', 'corpo'].includes(p.onde === undefined ? 'parametros' : p.onde)) erros.push("captura.pagina.onde: use 'parametros' ou 'corpo'");
  }
  return erros;
}
function errosRegraGenerica(cfg) {
  const erros = []; let campos = camposLidos(cfg);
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
  const agr = cfg.agrupar === undefined || cfg.agrupar === null ? {} : secao('agrupar', ['somar', 'juntar']) || {};
  const listas = ['somar', 'juntar'].filter(k => k in agr), usados = listas.flatMap(k => Array.isArray(agr[k]) ? agr[k] : []);
  listas.forEach(k => conhecidos('agrupar.' + k, agr[k]));
  const daIdentidade = ident && Array.isArray(ident.campos) ? ident.campos : [];
  if (new Set(usados.map(String)).size !== usados.length || usados.some(c => daIdentidade.includes(c))) erros.push('agrupar: cada campo em uma lista só, e nenhum da identidade');
  if ('agrupar' in cfg && campos.includes(QUANTIDADE)) erros.push('agrupar: ' + QUANTIDADE + ' é criado pelo agrupamento; dê outro nome ao campo da captura');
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
  if (obj(cfg.agrupar)) campos = campos.concat(QUANTIDADE);   // existe só depois dos filtros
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
  if ('recuperacao' in cfg) {
    const r = secao('recuperacao', ['conferir', 'minimo_registros']) || {}, l = r.conferir === undefined ? [] : r.conferir;
    if (!Array.isArray(l)) erros.push('recuperacao.conferir: precisa ser uma lista');
    else l.forEach((c, i) => erros.push(...errosCond('recuperacao.conferir[' + i + ']', c, campos)));
    if (r.minimo_registros !== undefined && !(Number.isInteger(r.minimo_registros) && r.minimo_registros >= 1)) erros.push('recuperacao.minimo_registros: inteiro a partir de 1');
  }
  const pon = secao('pontuacao', ['base', 'gatilhos', 'redutores', 'tetos', 'pisos', 'impacto']);
  const lista = (s, bloco) => {
    if (s[bloco] === undefined || Array.isArray(s[bloco])) return s[bloco] || [];
    erros.push('pontuacao.' + bloco + ': precisa ser uma lista'); return [];
  };
  if (pon) {
    if ('impacto' in pon) erros.push(...errosImpacto(pon.impacto, pon, campos));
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

/* Mesma conferência de coletores/comum/agenda.py. */
// Critérios de falas, respostas, posições coletivas e atos: mesmo contrato de coletores/comum/manifestacoes.py.
function errosManifestacoes(c) {
  const onde = 'enriquecimento.manifestacoes', cheio = x => typeof x === 'string' && !!x.trim(), sim = x => x === undefined || typeof x === 'boolean';
  if (!obj(c)) return [onde + ': precisa ser um objeto'];
  const textos = (x, vazia) => Array.isArray(x) && (vazia || x.length > 0) && x.every(cheio), opc = x => x === undefined || textos(x, true);
  const unicos = l => new Set(l).size === l.length, erros = [], CLASSES = ['desdobramento', 'coletiva', 'resposta_direta', 'independente'];
  if (extras(c, ['territorio', 'papeis', 'consequencias', 'tratamentos', 'exige_cobertura']).length) erros.push(onde + ': chaves desconhecidas');
  const t = c.territorio, p = c.papeis, fs = obj(t) ? t.faixas : null, ts = c.tratamentos;
  if (!obj(t) || extras(t, ['ufs', 'faixas']).length || !textos(t.ufs)) erros.push(onde + '.territorio: informe ufs e faixas');
  if (!Array.isArray(fs) || !fs.length || fs.some(f => !obj(f) || extras(f, ['minimo', 'rotulo', 'exige_efeito_local']).length || !Number.isInteger(f.minimo) || f.minimo < 0 || !cheio(f.rotulo) || !sim(f.exige_efeito_local)) || !unicos(fs.map(f => f.minimo))) erros.push(onde + '.territorio.faixas: cada uma com minimo inteiro sem repetir, rotulo e exige_efeito_local opcional');
  if (!obj(p) || extras(p, ['contam', 'coletivos']).length || !textos(p.contam) || !opc(p.coletivos)) erros.push(onde + '.papeis: contam e coletivos são listas de textos');
  if (!opc(c.consequencias)) erros.push(onde + '.consequencias: lista de textos');
  if (!sim(c.exige_cobertura)) erros.push(onde + '.exige_cobertura: verdadeiro ou falso');
  if (!Array.isArray(ts) || !ts.length || ts.some(x => !obj(x) || extras(x, ['chave', 'rotulo', 'classes', 'papeis', 'exige_acrescimo']).length || !cheio(x.chave) || !cheio(x.rotulo) || !opc(x.classes) || (x.classes || []).some(k => !CLASSES.includes(k)) || !opc(x.papeis) || !sim(x.exige_acrescimo)) || !unicos(ts.map(x => x.chave))) erros.push(onde + '.tratamentos: cada um com chave sem repetir, rotulo e, se quiser, classes, papeis e exige_acrescimo');
  return erros;
}

function errosEnriquecimento(c) {
  if (!obj(c)) return ['enriquecimento: precisa ser um objeto'];
  const erros = [], cheio = x => typeof x === 'string' && !!x.trim(), ETAPAS = ['reanalise', 'fontes_complementares'];
  const d = extras(c, ['familias', 'trilhas', 'manifestacoes']); if (d.length) erros.push('enriquecimento: chaves desconhecidas ' + d.join(', '));
  if ('manifestacoes' in c) erros.push(...errosManifestacoes(c.manifestacoes));
  const f = c.familias === undefined ? [] : c.familias, ts = c.trilhas === undefined ? [] : c.trilhas, vistas = new Set();
  if (!Array.isArray(f) || !f.every(cheio)) erros.push('enriquecimento.familias: lista de textos');
  if (!Array.isArray(ts)) return erros.concat('enriquecimento.trilhas: precisa ser uma lista');
  ts.forEach((t, i) => {
    const onde = 'enriquecimento.trilhas[' + i + ']';
    if (!obj(t) || extras(t, ['chave', 'pergunta', 'etapa', 'operacao', 'regras', 'por', 'fonte']).length) return erros.push(onde + ': aceita chave, pergunta, etapa e operacao, regras/por ou fonte');
    if (!cheio(t.chave) || !cheio(t.pergunta)) erros.push(onde + ': chave e pergunta são obrigatórias');
    else if (vistas.has(t.chave)) erros.push(onde + ': chave repetida'); else vistas.add(t.chave);
    if (!ETAPAS.includes(t.etapa)) erros.push(onde + '.etapa: reanalise ou fontes_complementares');
    if (['operacao', 'regras', 'fonte'].filter(k => k in t).length !== 1) erros.push(onde + ': informe operacao, regras ou fonte, só uma');
    if ('operacao' in t && !['cronologia', 'mudancas', 'recorrencia'].includes(t.operacao)) erros.push(onde + '.operacao: cronologia, mudancas ou recorrencia');
    if ('regras' in t && (!Array.isArray(t.regras) || !t.regras.length || t.regras.some(r => typeof r !== 'string' || !r))) erros.push(onde + '.regras: lista de chaves de regra');
    if (('regras' in t) !== ('por' in t) || ('por' in t && !['cnpj', 'processo', 'municipio'].includes(t.por))) erros.push(onde + '.por: cnpj, processo ou municipio, junto com regras');
    if ('fonte' in t && !cheio(t.fonte)) erros.push(onde + '.fonte: diga onde procurar');
  });
  return erros;
}
function errosSessao(s, campos) {
  if (!obj(s)) return ['sessao: precisa ser um objeto'];
  const erros = [], texto = v => typeof v === 'string' && v.trim() !== '', nomes = ['prevista', 'cancelada', 'realizada'];
  const d = extras(s, ['chave', 'casa', 'casa_fixa', 'inicio', 'situacao', 'resultado', 'situacoes']); if (d.length) erros.push('sessao: chaves desconhecidas ' + d.join(', '));
  if (!Array.isArray(s.chave) || !s.chave.length || s.chave.some(c => !texto(c) || !campos.includes(c))) erros.push('sessao.chave: lista com campos lidos na captura');
  if (texto(s.casa) === texto(s.casa_fixa)) erros.push('sessao: informe casa (campo) ou casa_fixa, uma das duas');
  ['casa', 'inicio', 'situacao', 'resultado'].forEach(k => { if (k === 'situacao' && Array.isArray(s[k]) && s[k].length && s[k].every(c => texto(c) && campos.includes(c))) return; if ((k === 'inicio' || k === 'situacao' || k in s) && (!texto(s[k]) || !campos.includes(s[k]))) erros.push('sessao.' + k + ': precisa ser um campo lido na captura'); });
  const t = s.situacoes;
  const outras = obj(t) && 'nao_realizada' in t ? nomes.concat('nao_realizada') : nomes;
  if (!obj(t) || Object.keys(t).sort().join() !== outras.slice().sort().join() || outras.some(n => !Array.isArray(t[n]) || !t[n].length || !t[n].every(texto))) erros.push('sessao.situacoes: prevista, cancelada e realizada, cada uma com a lista de textos da fonte');
  return erros;
}
function errosAgenda(e) {
  const erros = [], hora = v => typeof v === 'string' && /^([01]\d|2[0-3]):[0-5]\d$/.test(v), entre = (v, a, b) => Number.isInteger(v) && v >= a && v <= b;
  ['horarios', 'horarios_reforco'].forEach(k => { if (!(k in e)) return; const h = e[k]; if (!Array.isArray(h) || !h.length || !h.every(hora) || h.some((x, i) => i && x <= h[i - 1])) erros.push('execucao.' + k + ': lista de HH:MM em ordem crescente e sem repetição'); });
  if ('janela' in e) { const j = e.janela; if (!obj(j) || Object.keys(j).sort().join() !== 'fim,inicio' || !hora(j.inicio) || !hora(j.fim) || j.inicio >= j.fim) erros.push('execucao.janela: inicio e fim em HH:MM, com inicio antes do fim'); }
  ['intervalo_minimo_horas', 'intervalo_maximo_horas'].forEach(k => { if (k in e && !entre(e[k], 1, 8760)) erros.push('execucao.' + k + ': inteiro entre 1 e 8760'); });
  if (!erros.length && (e.intervalo_minimo_horas || 0) > (e.intervalo_maximo_horas || 8760)) erros.push('execucao.intervalo_minimo_horas: maior que o intervalo máximo');
  if ('prioridade' in e && !entre(e.prioridade, 1, 5)) erros.push('execucao.prioridade: inteiro de 1 (primeiro) a 5');
  return erros;
}

const semChave = (p, [k, ...resto]) => !obj(p) || !(k in p) ? p
  : resto.length ? { ...p, [k]: semChave(p[k], resto) } : Object.fromEntries(Object.entries(p).filter(([x]) => x !== k));
const trazRegua = bloco => obj(bloco) && obj(bloco.criticidade) && 'parametros' in bloco.criticidade;
function errosRegua(adaptador, crit) {
  const p = crit.parametros;
  if (!obj(p)) return ['criticidade.parametros: precisa ser um objeto'];
  return ['versao_regra', 'versao_parametros'].some(k => crit[k] !== p[k]) ? ['modulos.' + adaptador + '.criticidade: versão diferente da que está em parametros'] : [];
}

/* Erros da regra. `base` é a carta-base do módulo (cartas/base/<tema>.json); sem ela, o formato do módulo não é conferido aqui. */
function errosConfig(cfg, catalogo, base) {
  if (!obj(cfg)) return ['a configuração precisa ser um objeto'];
  const erros = [];
  if (cfg.schema !== 'radar-regra/1') erros.push("schema: precisa ser 'radar-regra/1'");
  if (typeof cfg.chave !== 'string' || !/^[a-z0-9][a-z0-9-]{2,79}$/.test(cfg.chave)) erros.push('chave: 3 a 80 caracteres, minúsculas, números e hífen');
  const item = catalogo[cfg.adaptador];
  if (!item) return erros.concat('adaptador ' + cfg.adaptador + ' não existe');
  const porTipo = { modulo: ['modulos', 'herda', 'usa_filtro'], filtro: ['filtro'],
    generico: ['captura', 'identidade', 'filtros', 'novidade', 'evento', 'pontuacao', 'encaminhamento', 'agrupar', 'sessao', 'recuperacao'] }[item.tipo];
  const d = extras(cfg, ['schema', 'chave', 'adaptador', 'descricao', 'execucao', 'temas', 'enriquecimento'].concat(porTipo));
  if (d.length) erros.push('seções que não valem para ' + cfg.adaptador + ': ' + d.join(', '));
  const temas = cfg.temas === undefined ? [] : cfg.temas;
  if (!Array.isArray(temas) || temas.some(t => typeof t !== 'string' || !/^[a-z0-9][a-z0-9-]{2,79}$/.test(t)) || new Set(temas).size !== temas.length) erros.push('temas: lista de chaves de tema da carteira, sem repetição');
  if ('enriquecimento' in cfg) erros.push(...errosEnriquecimento(cfg.enriquecimento));
  if (item.tipo !== 'filtro') {
    const ex = cfg.execucao;
    if (!obj(ex)) erros.push('execucao: ausente');
    const e = obj(ex) ? ex : {}, dias = e.dias_semana;
    if (!Array.isArray(dias) || !dias.length || dias.some(x => !DIAS.includes(x)) || new Set(dias).size !== dias.length) erros.push('execucao.dias_semana: escolha pelo menos um dia');
    if (!Number.isInteger(e.timeout_minutos) || e.timeout_minutos < 5 || e.timeout_minutos > 360) erros.push('execucao.timeout_minutos: inteiro entre 5 e 360');
    erros.push(...errosAgenda(e));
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
    // Régua inteira dentro da regra (criticidade.parametros): não tem par na carta-base; a coleta confere campo a campo.
    const semRegua = (parte, ref) => Object.fromEntries(Object.entries(parte).map(([k, v]) => [k, trazRegua(ref[k]) ? { ...v, criticidade: {} } : v]));
    // Blocos que só algumas carteiras usam (impacto afirmado x possível, nome da empresa, lista a apurar, cessão pequena): também conferidos na coleta.
    const semOpcional = p => [['M8', 'gravidade', 'impacto'], ['M8', 'identidade_empresas'], ['M9A', 'identidade_empresas'], ['M9A', 'encaminhamento', 'lista_a_apurar'],
      ['M9A', 'encaminhamento', 'cessao_pequena']]
      .reduce((atual, caminho) => semChave(atual, caminho), p);
    const b = secoes(semRegua(base[secao], corpo)), c = secoes(semOpcional(semRegua(corpo, corpo)));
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
    if (trazRegua(cfg.modulos[cfg.adaptador])) erros.push(...errosRegua(cfg.adaptador, cfg.modulos[cfg.adaptador].criticidade));
    if (item.filtro && !cfg.usa_filtro) erros.push('usa_filtro: ' + cfg.adaptador + ' aplica o filtro de descoberta; diga a chave da regra de filtro');
  } else if (item.tipo === 'generico') erros.push(...errosCaptura(item, cfg.adaptador, cfg.captura || {}), ...('sessao' in cfg ? errosSessao(cfg.sessao, camposLidos(cfg)) : []), ...errosRegraGenerica(cfg));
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
  if (['almg-diario', 'html-lista', 'diario-executivo-mg'].includes(cfg.adaptador)) { if (!Array.isArray(bruto)) throw new Error('cole uma lista de registros já lidos, em JSON'); return bruto; }
  let lista = Array.isArray(bruto) && caminho !== '.' ? bruto : noCaminho(bruto, caminho);
  if (obj(lista)) lista = [lista];
  if (!Array.isArray(lista)) throw new Error('não há lista em "' + caminho + '" nesta amostra');
  return lista.map(i => Object.fromEntries(Object.entries(c.campos).map(([n, cam]) => {
    const v = noCaminho(i, cam), r = (c.recortes || {})[n];
    if (!r) return [n, v];
    const a = v === null || v === '' ? null : new RegExp(r).exec(String(v));
    return [n, a && a[1] ? a[1].trim() : null];
  })));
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
// Nota pelo impacto comprovado: a mesma conta de coletores/comum/impacto.py. Ato, porte e valor sozinhos valem zero.
const VAZIAS = ['de', 'da', 'do', 'das', 'dos', 'e', 'em'];
const palavras = t => String(t || '').normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase().replace(/[^\w\s]/g, ' ').split(/\s+/).filter(x => x && !VAZIAS.includes(x));
function casa(tokens, termo) {
  const pecas = termo.split(/\s+/).map(x => [palavras(x.replace(/\*/g, '')).join(' '), x.endsWith('*')]).filter(x => x[0]);
  if (!pecas.length) return false;
  for (let i = 0; i + pecas.length <= tokens.length; i++) if (pecas.every(([t, prefixo], j) => prefixo ? tokens[i + j].startsWith(t) : tokens[i + j] === t)) return true;
  return false;
}
function avaliarImpacto(cfg, campos) {
  const textos = cfg.campos.map(c => ({ origem: c, tokens: palavras(String(campos[c] || '').replace(/_/g, ' ')) })), w = cfg.janela_negacao;
  const procurar = (tipo, termos, ressalvas) => {
    const sim = [], talvez = [];
    textos.forEach(({ origem, tokens }) => termos.forEach(termo => {
      const n = palavras(termo.replace(/\*/g, '')).length; let indicio = null;
      for (let i = 0; i < tokens.length; i++) {
        const antes = tokens.slice(Math.max(0, i - w), i), depois = tokens.slice(i + n, i + n + w);
        if (!casa(tokens.slice(i, i + n), termo) || cfg.negacoes.some(x => casa(antes, x))) continue;
        const achado = { tipo, termo, origem, trecho: tokens.slice(Math.max(0, i - 8), i + n + 8).join(' ') };
        if (!ressalvas.some(x => casa(antes, x) || casa(depois, x))) { sim.push(achado); indicio = null; break; }
        indicio = indicio || achado;
      }
      if (indicio) talvez.push(indicio);
    }));
    return [sim, talvez];
  };
  const comprovados = [], indicios = [];
  Object.entries(cfg.impactos).forEach(([tipo, faixas]) => faixas.forEach(f => {
    const [sim, talvez] = procurar(tipo, f.termos, cfg.ressalvas);
    sim.forEach(a => comprovados.push({ ...a, grau: f.grau })); talvez.forEach(a => indicios.push({ ...a, motivo: 'impacto_com_ressalva' }));
  }));
  Object.entries(cfg.causas).forEach(([tipo, termos]) => procurar(tipo, termos, [])[0].forEach(a => indicios.push({ ...a, motivo: 'causa' })));
  const maior = comprovados.reduce((m, a) => !m || cfg.graus[a.grau] > cfg.graus[m.grau] ? a : m, null);
  return { resultado: maior ? 'comprovado' : indicios.length ? 'a_apurar' : 'indeterminado', grau: maior && maior.grau, pontos: maior ? Number(cfg.graus[maior.grau]) : 0,
    [maior ? 'provas' : 'indicios']: (maior ? comprovados : indicios).slice(0, 10) };
}
function errosImpacto(cfg, pon, campos) {
  const onde = 'pontuacao.impacto', chaves = ['ajuste_maximo', 'campos', 'causas', 'graus', 'impactos', 'janela_negacao', 'negacoes', 'ressalvas'];
  if (!obj(cfg) || Object.keys(cfg).sort().join() !== chaves.join()) return [onde + ': precisa ter exatamente ' + chaves.join(', ')];
  const erros = [], textos = (v, cam) => { if (!Array.isArray(v) || !v.length || v.some(x => typeof x !== 'string' || !x.trim())) erros.push(onde + '.' + cam + ': lista de textos'); };
  if (pon.base || (Array.isArray(pon.pisos) && pon.pisos.length)) erros.push(onde + ': com ele, base é zero e não há pisos, porque só o impacto comprovado pontua');
  textos(cfg.campos, 'campos'); textos(cfg.negacoes, 'negacoes'); textos(cfg.ressalvas, 'ressalvas');
  (Array.isArray(cfg.campos) ? cfg.campos : []).filter(c => !campos.includes(c)).forEach(c => erros.push(onde + '.campos: campo ' + c + ' não é lido na captura'));
  [['janela_negacao', 20], ['ajuste_maximo', 100]].forEach(([n, topo]) => { if (!Number.isInteger(cfg[n]) || cfg[n] < 0 || cfg[n] > topo) erros.push(onde + '.' + n + ': inteiro de 0 a ' + topo); });
  if (!obj(cfg.graus) || !Object.keys(cfg.graus).length || Object.values(cfg.graus).some(v => !num(v) || v < 1 || v > 100)) return erros.concat(onde + '.graus: nome do grau e pontos de 1 a 100');
  const tipos = ['ambiental', 'social', 'economico'];
  if (!obj(cfg.impactos) || !Object.keys(cfg.impactos).length || Object.keys(cfg.impactos).some(t => !tipos.includes(t))) return erros.concat(onde + '.impactos: um ou mais de ' + tipos.join(', '));
  Object.entries(cfg.impactos).forEach(([t, faixas]) => faixas.forEach((f, i) => {
    textos(f.termos, 'impactos.' + t + '[' + i + '].termos'); if (!(f.grau in cfg.graus)) erros.push(onde + '.impactos.' + t + '[' + i + '].grau: um de ' + Object.keys(cfg.graus).join(', '));
  }));
  if (!obj(cfg.causas)) return erros.concat(onde + '.causas: nome da causa e termos');
  Object.entries(cfg.causas).forEach(([k, v]) => textos(v, 'causas.' + k));
  return erros;
}
function pontuar(cfg, campos) {
  const p = cfg.pontuacao, bloco = (n, v) => Object.fromEntries((p[n] || []).filter(g => atende(g.quando, campos)).map(g => [g.nome, g[v]]));
  const gatilhos = bloco('gatilhos', 'pontos'), redutores = bloco('redutores', 'pontos'), tetos = bloco('tetos', 'maximo'), pisos = bloco('pisos', 'minimo');
  let n = (p.base || 0) + [...Object.values(gatilhos), ...Object.values(redutores)].reduce((a, b) => a + b, 0);
  const impacto = p.impacto ? avaliarImpacto(p.impacto, campos) : null;
  if (impacto) n = impacto.resultado === 'comprovado' ? impacto.pontos + Math.min(Number(p.impacto.ajuste_maximo), n) : 0;
  if (Object.keys(tetos).length) n = Math.min(n, ...Object.values(tetos));
  if (Object.keys(pisos).length) n = Math.max(n, ...Object.values(pisos));  // o piso prevalece sobre o teto
  return { pontos: Math.max(0, Math.min(100, n)), gatilhos, redutores, tetos, pisos, ...(impacto ? { impacto } : {}) };
}
function reais(n) {
  const c = Math.floor((n + 50) / 100), v = Math.abs(c);
  return (c < 0 ? '-' : '') + String(Math.floor(v / 100)).replace(/\B(?=(\d{3})+$)/g, '.') + ',' + String(v % 100).padStart(2, '0');
}
function combinar(cfg, registros) {
  const { somar = [], juntar = [] } = cfg.agrupar, saida = {};
  for (const c of camposLidos(cfg).slice().sort()) {
    const valores = [...new Set(registros.map(r => r[c]).filter(v => v !== null && v !== undefined && String(v).trim()).map(v => String(v).trim()))].sort();
    if (somar.includes(c)) {
      const n = registros.map(r => numero(r[c]));
      if (n.some(x => x === null || !Number.isFinite(x))) return { ilegivel: c };
      saida[c] = reais(n.reduce((a, x) => a + Math.floor(x * 10000 + 0.5), 0));
    } else saida[c] = juntar.includes(c) ? valores.join('; ') : valores.length === 1 ? valores[0] : null;
  }
  saida[QUANTIDADE] = registros.length;
  return { campos: saida };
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
  for (const c of (cfg.recuperacao || {}).conferir || []) if (!atende(c, campos)) return fora('pendencia', 'conferencia:' + descrever(c));
  return montar(cfg, id, campos, bandas);
}
function montar(cfg, id, campos, bandas) {
  const s = pontuar(cfg, campos), prioridade = ['A', 'B', 'C'].find(l => s.pontos >= bandas[l]) || 'D';
  return { situacao: 'selecionado', motivo: 'selecionado_pela_regra', id_evento: id, titulo: preencher(cfg.evento.titulo, campos), pontos: s.pontos, prioridade,
    na_fila: cfg.encaminhamento.prioridades_fila.includes(prioridade), memoria: s };
}
/* Um evento por identidade, como execucao_generica._avaliar_grupos. */
async function avaliarGrupos(cfg, registros, bandas, hoje) {
  const saida = [], grupos = new Map();
  for (const campos of registros) saida.push(await avaliar(cfg, campos, bandas, hoje));
  saida.forEach((a, i) => { if (a.situacao === 'selecionado') grupos.set(a.id_evento, (grupos.get(a.id_evento) || []).concat(i)); });
  grupos.forEach((dentro, id) => {
    const { campos, ilegivel } = combinar(cfg, dentro.map(i => registros[i]));
    dentro.forEach(i => { saida[i] = { situacao: 'agrupado', motivo: 'somado_ao_grupo', id_evento: id }; });
    saida[dentro[0]] = ilegivel ? { situacao: 'pendencia', motivo: 'soma_ilegivel:' + ilegivel, id_evento: id } : montar(cfg, id, campos, bandas);
  });
  return saida;
}
const simular = (cfg, texto, bandas, hoje) => avaliarTodos(cfg, lerAmostra(cfg, texto), bandas, hoje);
async function avaliarTodos(cfg, registros, bandas, hoje) {
  if (cfg.agrupar) return avaliarGrupos(cfg, registros, bandas, hoje);
  const vistos = new Set(), saida = [];
  for (const campos of registros) {
    let a = await avaliar(cfg, campos, bandas, hoje);
    if (a.situacao === 'selecionado') { if (vistos.has(a.id_evento)) a = { situacao: 'duplicata', motivo: 'repetido_na_mesma_leitura', id_evento: a.id_evento }; else vistos.add(a.id_evento); }
    saida.push(a);
  }
  return saida;
}
const api = { errosEnriquecimento, errosConfig, simular, avaliar, avaliarTodos, camposLidos, numero, data, DIAS, FORMAS };
if (typeof module !== 'undefined' && module.exports) module.exports = api; else raiz.RegrasMotor = api;
})(typeof window === 'undefined' ? globalThis : window);
