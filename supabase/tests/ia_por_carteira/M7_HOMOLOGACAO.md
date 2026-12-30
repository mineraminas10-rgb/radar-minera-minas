# M7 — integração assistida com carteira_ia

O coletor mantém sua função de captura. A régua editorial, as janelas e o prompt
ficam na configuração versionada da carteira. O gate técnico exige prova do
item específico e preserva as demais travas do fluxo. Nenhuma publicação, nota,
status, coleta ou chamada de agentes faz parte da migração.

## Antes de efetivar

1. Conferir o estado do repositório, inclusive PRs concorrentes. Aplicar a
   migração pendente em banco isolado e validar o rollback; não executar em
   produção como parte do teste.
2. Preparar amostra documental de M7: agenda simples, decisão de reunião
   diferente, parecer material recente do processo correto, deliberação
   específica, fato antigo e evento com pré-release/análise anterior.
3. Para cada prova material conferida, vincular documento ativo do mesmo evento
   e empresa, URL oficial, data do documento, página/seção e trecho literal.
   Usar campo_sustentado = parecer_item_material ou decisao_item_copam conforme
   o que o documento comprova. Não marcar um PDF como decisão só porque o
   coletivo publicou alguma decisão. O coletor atual não foi alterado para
   extrair ou conferir esses marcadores; é necessária curadoria documental
   ou homologação futura do extrator. Sem essa prova, o gate fica fechado.
4. Rodar 20_m7_smoke.sql na amostra e as suítes Deno existentes, incluindo os
   testes M7. Verificar também que o dossiê limitado inclui a evidência que
   liberou o item. Fazer simulação da chamada sem provedor real.
5. Aceite: agenda e documento de outro item não habilitam IA; parecer recente
   material admite somente rascunho que atribui a recomendação e não afirma
   decisão; deliberação exige comprovante específico; fatos históricos,
   pré-release existente, tentativa anterior e rotina automática não chamam
   o provedor. M6/M8/M9A, regras de estoque, scores e histórico ficam iguais.
6. Após autorização, deploy coordenado da função, migração e interface.
   Não executar automaticamente o passivo nem reabrir lote de IA.

## Situação em 30/12/2026

Feito e provado em banco Postgres temporário (`rodar_m7.sh`, 27 verificações) e nas suítes Deno (48), sem provedor
real:

- Migração 20270105 aplicada, desfeita e reaplicada. O rollback deixa o esquema idêntico. Reaplicar volta a ligar a
  configuração do M7, o que antes não acontecia.
- A lacuna da prova do item (passo 3) foi fechada pela 20270114. O master registra, no painel, o documento já coletado
  do próprio evento, a data, a página e dois trechos literais. O banco recusa processo diferente, endereço de fora do
  Copam, data futura e trecho curto. A prova pode ser retirada; tudo fica na auditoria.
- Casos reais da 143ª reunião da CMI: parecer do processo certo libera rascunho; pauta, parecer de outro item e fato
  antigo continuam fechados.

Falta, e depende de autorização: aplicar 20270105 e 20270114, publicar a função e a tela, e conferir com um caso de
**decisão** publicada (na amostra só havia pareceres). Nada é executado sozinho depois da instalação.
