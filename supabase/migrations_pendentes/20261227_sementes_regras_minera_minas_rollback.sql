-- Desfaz 20261227_sementes_regras_minera_minas.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('d0132736-327c-57bc-ad83-942791d580d5', 'ac392bf9-5a98-5afb-9733-07484aef57fc', '1069cce8-193f-5b7c-a7c0-dd814a488a02') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('d0132736-327c-57bc-ad83-942791d580d5', 'ac392bf9-5a98-5afb-9733-07484aef57fc', '1069cce8-193f-5b7c-a7c0-dd814a488a02'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('d0132736-327c-57bc-ad83-942791d580d5', 'ac392bf9-5a98-5afb-9733-07484aef57fc', '1069cce8-193f-5b7c-a7c0-dd814a488a02')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('d0132736-327c-57bc-ad83-942791d580d5', 'ac392bf9-5a98-5afb-9733-07484aef57fc', '1069cce8-193f-5b7c-a7c0-dd814a488a02');
  delete from public.carteira_fontes where source_id = '2810ad6d-0bda-5671-a3e1-0e5e3e8545fe';
  delete from public.sources where id = '2810ad6d-0bda-5671-a3e1-0e5e3e8545fe' and ativa is false;
  delete from public.carteira_fontes where source_id = '3bba0d5b-b3f6-5190-83b3-4a7788681f65';
  delete from public.sources where id = '3bba0d5b-b3f6-5190-83b3-4a7788681f65' and ativa is false;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '7 · Território e patrimônio' and t.chave = 'cavernas' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '7 · Território e patrimônio' and t.chave = 'patrimonio' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '7 · Território e patrimônio' and t.chave = 'comunidades' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '6 · Mercado e arrecadação' and t.chave = 'minerais-criticos' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '6 · Mercado e arrecadação' and t.chave = 'investimentos-e-negocios' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '6 · Mercado e arrecadação' and t.chave = 'cfem' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '5 · Fiscalização e justiça' and t.chave = 'acoes-judiciais' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '5 · Fiscalização e justiça' and t.chave = 'tacs' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '5 · Fiscalização e justiça' and t.chave = 'autos-de-infracao' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '4 · Licenciamento e água' and t.chave = 'audiencias-publicas' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '4 · Licenciamento e água' and t.chave = 'licencas-ambientais' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '4 · Licenciamento e água' and t.chave = 'outorgas-de-agua' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '4 · Licenciamento e água' and t.chave = 'copam-cmi' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '3 · Direitos e regulação' and t.chave = 'normas-minerarias' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '3 · Direitos e regulação' and t.chave = 'caducidade-e-disponibilidade' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '3 · Direitos e regulação' and t.chave = 'concessao-de-lavra' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '3 · Direitos e regulação' and t.chave = 'atos-anm' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '2 · Emergências e geotecnia' and t.chave = 'pilhas-e-cavas' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '2 · Emergências e geotecnia' and t.chave = 'descaracterizacao' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '2 · Emergências e geotecnia' and t.chave = 'barragens' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '2 · Emergências e geotecnia' and t.chave = 'acidentes-ambientais' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '1 · Descoberta (a triar)' and t.chave = 'normas-e-atos-de-governo' and t.situacao = 'rascunho' and t.versao = 1;
  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id
    and e.slug = 'minera-minas' and c.nome = '1 · Descoberta (a triar)' and t.chave = 'diario-oficial-sem-tema' and t.situacao = 'rascunho' and t.versao = 1;
end $semente$;
commit;
