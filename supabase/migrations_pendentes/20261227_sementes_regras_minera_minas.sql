-- Gerado por coletores/comum/gerar_sementes_regras.py a partir de cartas/regras/minera-minas-20261227.json. Não editar à mão.
-- Cadastra 3 regra(s) de minera-minas, todas desabilitadas (rascunho). Exige 20261226_regras_por_carteira.sql.
begin;
do $semente$
declare v_emp uuid; v_cart uuid; v_fonte uuid;
begin
  select id into strict v_emp from public.empresas where slug = 'minera-minas';
  insert into public.sources (id, nome, url_base, metodo_captura, categoria, escopo, ativa, empresa_id, observacoes)
  values ('2810ad6d-0bda-5671-a3e1-0e5e3e8545fe', 'ANM: SIGBM, cadastro de barragens (arquivo aberto diário)', 'https://dadosabertos.anm.gov.br/SIGBM/Barragens.csv', 'GET · CSV', 'Barragens · dados abertos',
          'Nível de emergência, declarações de estabilidade e conformidade de cada barragem', false, v_emp, 'Fonte de regra em rascunho: ativar só na homologação.')
  on conflict (id) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  insert into public.carteira_fontes (carteira_id, source_id, finalidade, empresa_id, usar_varredura_inicial)
  values (v_cart, '2810ad6d-0bda-5671-a3e1-0e5e3e8545fe', 'coleta', v_emp, false) on conflict do nothing;
  insert into public.sources (id, nome, url_base, metodo_captura, categoria, escopo, ativa, empresa_id, observacoes)
  values ('3bba0d5b-b3f6-5190-83b3-4a7788681f65', 'ANM: autuações da CFEM (arquivo aberto diário)', 'https://dadosabertos.anm.gov.br/CFEM/CFEM_Autuacao.csv', 'GET · CSV', 'CFEM · dados abertos',
          'Cobranças de CFEM publicadas, por titular, processo e município', false, v_emp, 'Fonte de regra em rascunho: ativar só na homologação.')
  on conflict (id) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '6 · Mercado e arrecadação';
  insert into public.carteira_fontes (carteira_id, source_id, finalidade, empresa_id, usar_varredura_inicial)
  values (v_cart, '3bba0d5b-b3f6-5190-83b3-4a7788681f65', 'coleta', v_emp, false) on conflict do nothing;
  -- 2 · Emergências e geotecnia: Barragens em alerta ou emergência
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  select id into strict v_fonte from public.sources where empresa_id = v_emp and id = '2810ad6d-0bda-5671-a3e1-0e5e3e8545fe';
  insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, versao, ativo, status_homologacao, config_json, observacoes)
  values ('d0132736-327c-57bc-ad83-942791d580d5', 'Barragens em alerta ou emergência', v_fonte, v_cart, 'barragem_nivel_emergencia', 1, false, 'rascunho',
          '{"adaptador": "csv-tabela", "captura": {"campos": {"cnpj": "CPF_CNPJ", "dano": "Dano Potencial Associado - DPA", "dce_estabilidade": "Status DCE RISR", "dce_revisao": "Status DCE RPSB", "dco": "Status da DCO Atual", "descaracterizacao": "Fase Atual do projeto de Descaracterização", "empreendedor": "Empreendedor", "id": "ID", "mina": "Nome da mina", "municipio": "Município", "nivel": "Nível de Emergência", "nome": "Nome", "populacao": "Existência de população a jusante", "risco": "Categoria de Risco - CRI", "situacao": "Situação Operacional", "uf": "UF"}, "codificacao": "cp1252", "separador": ","}, "chave": "barragens-sigbm", "descricao": "Barragem de Minas em nível de alerta ou emergência, e qualquer mudança de nível ou de declaração, inclusive a volta ao normal.", "encaminhamento": {"ia": "clique_humano", "prioridades_fila": ["A", "B"], "revisao_inicial": "Pendente", "status_inicial": "em_apuracao"}, "enriquecimento": {"trilhas": [{"chave": "cronologia", "etapa": "reanalise", "operacao": "cronologia", "pergunta": "Quanto tempo separa os atos registrados?"}, {"chave": "mudancas", "etapa": "reanalise", "operacao": "mudancas", "pergunta": "O que mudou entre as leituras da fonte?"}, {"chave": "recorrencia", "etapa": "reanalise", "operacao": "recorrencia", "pergunta": "Quem aparece aqui já apareceu em outros eventos do Radar?"}, {"chave": "acidentes-da-empresa", "etapa": "fontes_complementares", "pergunta": "A empresa teve acidente ambiental registrado?", "por": "cnpj", "regras": ["acidentes-semad"]}, {"chave": "cobranca-de-cfem", "etapa": "fontes_complementares", "pergunta": "A empresa tem cobrança de CFEM publicada?", "por": "cnpj", "regras": ["cfem-autuacoes-mg"]}, {"chave": "direitos-da-empresa", "etapa": "fontes_complementares", "pergunta": "Que atos da ANM envolvem a mesma empresa?", "por": "cnpj", "regras": ["movimentacoes-anm"]}, {"chave": "entorno", "etapa": "fontes_complementares", "pergunta": "O que mais o Radar tem sobre o município?", "por": "municipio", "regras": ["acidentes-semad", "pautas-copam-cmi", "tacs-mpmg-meio-ambiente"]}, {"chave": "populacao-a-jusante", "etapa": "fontes_complementares", "fonte": "Plano de ação de emergência (PAEBM) e Defesa Civil do município", "pergunta": "Quantas pessoas estão na zona de autossalvamento e o plano de emergência foi testado?"}]}, "evento": {"fixos": {}, "mapa": {"cnpj": "cnpj", "empreendimento": "mina", "empresa": "empreendedor", "estrutura": "nome", "municipio": "municipio", "situacao_processual": "nivel"}, "tipo_evento": "barragem_nivel_emergencia", "titulo": "SIGBM: {nome}, em {municipio}, {nivel}", "url": "https://sigbm.anm.gov.br/Publico"}, "execucao": {"dias_semana": ["seg", "ter", "qua", "qui", "sex", "sab", "dom"], "intervalo_maximo_horas": 48, "ordem": 20, "prioridade": 1, "timeout_minutos": 15}, "filtros": {"excluir": [{"campo": "nivel", "igual": ["Sem emergência", "-"], "nome": "sem_emergencia"}], "incluir": [{"campo": "uf", "igual": ["MG"], "nome": "minas_gerais"}]}, "identidade": {"campos": ["id"], "prefixo": "sigbm-barragem-"}, "novidade": {"vigiar": ["nivel", "dce_estabilidade", "dce_revisao", "dco", "situacao", "descaracterizacao"]}, "pontuacao": {"base": 30, "gatilhos": [{"nome": "emergencia_nivel_3", "pontos": 60, "quando": {"campo": "nivel", "igual": ["Emergência Nivel 3"]}}, {"nome": "emergencia_nivel_2", "pontos": 45, "quando": {"campo": "nivel", "igual": ["Emergência Nivel 2"]}}, {"nome": "emergencia_nivel_1", "pontos": 30, "quando": {"campo": "nivel", "igual": ["Emergência Nivel 1"]}}, {"nome": "estabilidade_nao_atestada", "pontos": 10, "quando": {"campos": ["dce_estabilidade", "dce_revisao", "dco"], "termos": ["Não Atestado"]}}, {"nome": "dano_potencial_alto", "pontos": 5, "quando": {"campo": "dano", "igual": ["Alto"]}}], "pisos": [], "redutores": [], "tetos": []}, "schema": "radar-regra/1", "temas": ["barragens"]}'::jsonb,
          'Cadastro inicial de 27/12/2026.')
  on conflict (id) do nothing;
  -- 5 · Fiscalização e justiça: Termos de ajustamento do MPMG em meio ambiente
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '5 · Fiscalização e justiça';
  select id into strict v_fonte from public.sources where empresa_id = v_emp and id = '860af48b-8524-4995-95c4-a28a58072a0e';
  insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, versao, ativo, status_homologacao, config_json, observacoes)
  values ('ac392bf9-5a98-5afb-9733-07484aef57fc', 'Termos de ajustamento do MPMG em meio ambiente', v_fonte, v_cart, 'tac_mpmg', 1, false, 'rascunho',
          '{"adaptador": "json-listagem", "captura": {"campos": {"area": "NOM_AREA_ATUACAO", "arquivo": "NOM_ARQ_TAC", "comarca": "COMARCA_MUNICIPIO", "data": "DATA_TAC_FORMATADO", "encerramento": "DATA_ENCERRAMENTO", "numero": "NUM_DOCUMENTO_FORMATADO", "promotoria": "NOM_UNIDADE"}, "lista": "rows", "pagina": {"campo": "page", "inicio": 1, "max_paginas": 10, "passo": 1, "total_paginas": "total"}, "parametros": {"data_final": "{hoje:%d/%m/%Y}", "data_inicial": "{hoje-30:%d/%m/%Y}", "id_area_atuacao": "5eea4e50266cee67449d9dbd", "rows": 20}, "url": "https://transparencia.mpmg.mp.br/trino/api/atividade_fim/tacs"}, "chave": "tacs-mpmg-meio-ambiente", "descricao": "Termo de ajustamento de conduta de meio ambiente publicado nos últimos 30 dias. A fonte não diz o assunto: o vínculo com mineração precisa ser conferido no documento.", "encaminhamento": {"ia": "clique_humano", "prioridades_fila": ["A", "B"], "revisao_inicial": "Pendente", "status_inicial": "em_apuracao"}, "enriquecimento": {"trilhas": [{"chave": "cronologia", "etapa": "reanalise", "operacao": "cronologia", "pergunta": "Quanto tempo separa os atos registrados?"}, {"chave": "mudancas", "etapa": "reanalise", "operacao": "mudancas", "pergunta": "O que mudou entre as leituras da fonte?"}, {"chave": "recorrencia", "etapa": "reanalise", "operacao": "recorrencia", "pergunta": "Quem aparece aqui já apareceu em outros eventos do Radar?"}, {"chave": "assunto-do-termo", "etapa": "fontes_complementares", "fonte": "Documento do termo no portal do MPMG", "pergunta": "O termo trata de mineração? Quem assina, qual obrigação e qual prazo?"}, {"chave": "entorno", "etapa": "fontes_complementares", "pergunta": "O que mais o Radar tem sobre o município?", "por": "municipio", "regras": ["acidentes-semad", "pautas-copam-cmi", "barragens-sigbm"]}]}, "evento": {"fixos": {"instrumento": "Termo de ajustamento de conduta"}, "mapa": {"data_evento": "data", "municipio": "comarca", "processo": "numero", "resumo_factual": "arquivo"}, "tipo_evento": "tac_mpmg", "titulo": "MPMG firma termo de ajustamento em {comarca} ({numero})", "url": "https://transparencia.mpmg.mp.br/form/atividade_fim/tacs"}, "execucao": {"dias_semana": ["ter", "sex"], "intervalo_maximo_horas": 120, "ordem": 60, "timeout_minutos": 15}, "filtros": {"excluir": [], "incluir": []}, "identidade": {"campos": ["numero", "arquivo"], "prefixo": "mpmg-tac-"}, "novidade": {"vigiar": ["encerramento", "arquivo"]}, "pontuacao": {"base": 20, "gatilhos": [{"nome": "documento_cita_mineracao", "pontos": 45, "quando": {"campos": ["arquivo"], "termos": ["minera", "barragem", "lavra", "pilha", "rejeito"]}}], "pisos": [], "redutores": [], "tetos": []}, "schema": "radar-regra/1", "temas": ["tacs"]}'::jsonb,
          'Cadastro inicial de 27/12/2026.')
  on conflict (id) do nothing;
  -- 6 · Mercado e arrecadação: Cobranças de CFEM em Minas
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '6 · Mercado e arrecadação';
  select id into strict v_fonte from public.sources where empresa_id = v_emp and id = '3bba0d5b-b3f6-5190-83b3-4a7788681f65';
  insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, versao, ativo, status_homologacao, config_json, observacoes)
  values ('1069cce8-193f-5b7c-a7c0-dd814a488a02', 'Cobranças de CFEM em Minas', v_fonte, v_cart, 'cfem_autuacao', 1, false, 'rascunho',
          '{"adaptador": "csv-tabela", "captura": {"campos": {"ano": "AnoPublicação", "auto": "NúmeroAuto", "cnpj": "CPF_CNPJ", "cobranca": "ProcessoCobrança", "mes": "MêsPublicação", "municipio": "Município", "processo": "ProcessoMinerário", "substancia": "Substância", "tipo_pessoa": "Tipo_PF_PJ", "titular": "NomeTitular", "uf": "UF", "valor": "Valor"}, "codificacao": "cp1252", "separador": ";"}, "chave": "cfem-autuacoes-mg", "descricao": "Cobrança de CFEM publicada em 2026 ou depois contra titular de Minas.", "encaminhamento": {"ia": "clique_humano", "prioridades_fila": ["A", "B"], "revisao_inicial": "Pendente", "status_inicial": "em_apuracao"}, "enriquecimento": {"trilhas": [{"chave": "cronologia", "etapa": "reanalise", "operacao": "cronologia", "pergunta": "Quanto tempo separa os atos registrados?"}, {"chave": "mudancas", "etapa": "reanalise", "operacao": "mudancas", "pergunta": "O que mudou entre as leituras da fonte?"}, {"chave": "recorrencia", "etapa": "reanalise", "operacao": "recorrencia", "pergunta": "Quem aparece aqui já apareceu em outros eventos do Radar?"}, {"chave": "mesmo-processo", "etapa": "fontes_complementares", "pergunta": "Que atos da ANM existem no mesmo processo minerário?", "por": "processo", "regras": ["movimentacoes-anm"]}, {"chave": "direitos-da-empresa", "etapa": "fontes_complementares", "pergunta": "Que atos da ANM envolvem a mesma empresa?", "por": "cnpj", "regras": ["movimentacoes-anm"]}, {"chave": "barragens-da-empresa", "etapa": "fontes_complementares", "pergunta": "A empresa tem barragem em alerta ou emergência?", "por": "cnpj", "regras": ["barragens-sigbm"]}, {"chave": "defesa", "etapa": "fontes_complementares", "fonte": "Processo de cobrança no SEI da ANM e posição da empresa", "pergunta": "A empresa contestou a cobrança ou parcelou?"}]}, "evento": {"fixos": {}, "mapa": {"cnpj": "cnpj", "empresa": "titular", "municipio": "municipio", "processo": "processo"}, "tipo_evento": "cfem_autuacao", "titulo": "ANM cobra CFEM de {titular} em {municipio} (auto {auto})", "url": "https://dadosabertos.anm.gov.br/CFEM/"}, "execucao": {"dias_semana": ["seg", "qui"], "intervalo_maximo_horas": 120, "ordem": 70, "timeout_minutos": 15}, "filtros": {"excluir": [], "incluir": [{"campo": "uf", "igual": ["MG"], "nome": "minas_gerais"}, {"campos": ["cobranca"], "nome": "cobranca_aberta_desde_2026", "termos": ["/2026", "/2027", "/2028"]}, {"campo": "tipo_pessoa", "igual": ["J"], "nome": "pessoa_juridica"}]}, "identidade": {"campos": ["cobranca", "processo"], "prefixo": "cfem-autuacao-"}, "novidade": {"vigiar": ["valor"]}, "pontuacao": {"base": 20, "gatilhos": [{"nome": "a_partir_de_1_milhao", "pontos": 35, "quando": {"campo": "valor", "minimo": 1000000}}, {"nome": "a_partir_de_10_milhoes", "pontos": 25, "quando": {"campo": "valor", "minimo": 10000000}}], "pisos": [], "redutores": [], "tetos": []}, "schema": "radar-regra/1", "temas": ["cfem"]}'::jsonb,
          'Cadastro inicial de 27/12/2026.')
  on conflict (id) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '1 · Descoberta (a triar)';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'diario-oficial-sem-tema', 'Diários oficiais sem tema definido', 'Itens dos diários que ainda não couberam em outra carteira', 2, 'rascunho',
          '{"termos": ["mineração", "mineradora", "minério"]}'::jsonb, null, null, 48)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '1 · Descoberta (a triar)';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, (select id from public.carteira_temas where carteira_id = v_cart and chave = 'diario-oficial-sem-tema'), 'normas-e-atos-de-governo', 'Normas e atos de governo', null, 3, 'rascunho',
          '{"termos": ["decreto", "resolução", "portaria conjunta"]}'::jsonb, null, null, 48)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'acidentes-ambientais', 'Acidentes e emergências ambientais', null, 1, 'rascunho',
          '{"modulos": ["M8"]}'::jsonb, null, null, 36)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'barragens', 'Barragens de mineração', null, 1, 'rascunho',
          '{"termos": ["barragem", "dique"], "tipos_evento": ["barragem_nivel_emergencia"]}'::jsonb, null, null, 48)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, (select id from public.carteira_temas where carteira_id = v_cart and chave = 'barragens'), 'descaracterizacao', 'Descaracterização de barragens', null, 2, 'rascunho',
          '{"termos": ["descaracterização"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '2 · Emergências e geotecnia';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'pilhas-e-cavas', 'Pilhas, cavas e taludes', null, 2, 'rascunho',
          '{"termos": ["pilha de estéril", "pilha de rejeito", "talude", "cava"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '3 · Direitos e regulação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'atos-anm', 'Atos da ANM e títulos minerários', null, 1, 'rascunho',
          '{"modulos": ["M9A"]}'::jsonb, null, null, 48)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '3 · Direitos e regulação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, (select id from public.carteira_temas where carteira_id = v_cart and chave = 'atos-anm'), 'concessao-de-lavra', 'Concessão e portaria de lavra', null, 1, 'rascunho',
          '{"termos": ["concessão de lavra", "portaria de lavra"]}'::jsonb, null, null, 72)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '3 · Direitos e regulação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, (select id from public.carteira_temas where carteira_id = v_cart and chave = 'atos-anm'), 'caducidade-e-disponibilidade', 'Caducidade, disponibilidade e indeferimento', null, 2, 'rascunho',
          '{"termos": ["caducidade", "disponibilidade", "indeferimento"]}'::jsonb, null, null, 72)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '3 · Direitos e regulação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'normas-minerarias', 'Normas do setor mineral', null, 2, 'rascunho',
          '{"termos": ["resolução anm", "instrução normativa"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '4 · Licenciamento e água';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'copam-cmi', 'Copam e Câmara de Atividades Minerárias', null, 1, 'rascunho',
          '{"modulos": ["M7"]}'::jsonb, null, null, 72)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '4 · Licenciamento e água';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'outorgas-de-agua', 'Outorgas de água', null, 2, 'rascunho',
          '{"modulos": ["M6"]}'::jsonb, null, null, 72)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '4 · Licenciamento e água';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'licencas-ambientais', 'Licenças ambientais', null, 1, 'rascunho',
          '{"termos": ["licença prévia", "licença de instalação", "licença de operação", "lac1", "lac2", "las"]}'::jsonb, null, null, 72)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '4 · Licenciamento e água';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'audiencias-publicas', 'Audiências públicas de licenciamento', null, 2, 'rascunho',
          '{"termos": ["audiência pública"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '5 · Fiscalização e justiça';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'autos-de-infracao', 'Autos de infração e multas', null, 1, 'rascunho',
          '{"termos": ["auto de infração", "multa ambiental", "embargo"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '5 · Fiscalização e justiça';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'tacs', 'Termos de ajustamento e de compromisso', null, 1, 'rascunho',
          '{"termos": ["termo de ajustamento", "termo de compromisso"], "tipos_evento": ["tac_mpmg"]}'::jsonb, null, null, 120)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '5 · Fiscalização e justiça';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'acoes-judiciais', 'Ações judiciais e acordos', null, 2, 'rascunho',
          '{"termos": ["ação civil pública", "acordo judicial", "liminar"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '6 · Mercado e arrecadação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'cfem', 'CFEM: arrecadação, distribuição e cobrança', null, 1, 'rascunho',
          '{"termos": ["cfem"], "tipos_evento": ["cfem_autuacao"]}'::jsonb, null, null, 120)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '6 · Mercado e arrecadação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'investimentos-e-negocios', 'Investimentos, fusões e aquisições', null, 2, 'rascunho',
          '{"termos": ["investimento", "aquisição", "fusão"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '6 · Mercado e arrecadação';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'minerais-criticos', 'Minerais críticos e estratégicos', null, 1, 'rascunho',
          '{"termos": ["lítio", "terras raras", "nióbio", "grafita"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '7 · Território e patrimônio';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'comunidades', 'Comunidades atingidas e tradicionais', null, 1, 'rascunho',
          '{"termos": ["quilombola", "indígena", "comunidade tradicional", "atingidos"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '7 · Território e patrimônio';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'patrimonio', 'Patrimônio histórico e arqueológico', null, 2, 'rascunho',
          '{"termos": ["patrimônio cultural", "arqueológico", "tombamento", "iepha", "iphan"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = '7 · Território e patrimônio';
  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,
                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)
  values (v_emp, v_cart, null, 'cavernas', 'Cavernas e patrimônio espeleológico', null, 2, 'rascunho',
          '{"termos": ["caverna", "cavidade natural", "espeleológic"]}'::jsonb, null, null, 168)
  on conflict (carteira_id, chave) do nothing;
end $semente$;
commit;
