# Coerência editorial pós-IA — lote de homologação

## Estado observado em 30/12/2026

- PR 63 já estabilizou a identidade de novos atos do SCM e o conjunto de substâncias. Não refazer.
- PR 68 contém a sincronização da correção dos scores M9A; não repetir o lote dos 86 eventos corrigidos.
- PR 65 separa produção automática e análise assistida. O validador da IA rejeita atribuição de score; manter.
- O script `recalcular_criticidade.py` atende parte do M9A CRIT, não a generalidade das notas por carteira. Não chamar seu CLI de backfill.
- Auditoria somente leitura: 23 grupos candidatos, 50 registros, 27 excedentes (critério: empresa, carteira, módulo, fonte, processo normalizado, dia e título). Não é uma contagem de duplicatas confirmadas.
- Processo ANM 830.184/2021, ato 05/08/2024: três registros com evidências ativas de substâncias ouro, ferro e manganês. Não eleger uma delas automaticamente; podem ser diferentes observações temporais ou substâncias do processo. Conferir os documentos oficiais e a data a que se referem.

## O que este lote entrega

1. View restrita de candidatos, sem apagar, juntar ou esconder eventos. Confirmação de equivalência e vínculo canônico ainda precisam de validação documental e implementação do consumo na fila/estoque.
2. Fila durável por execução real de IA assistida validada, via gatilho transacional. Idempotente; sem backfill. Captura baseline, contexto e IDs de evidência; nenhum custo adicional de IA.
3. RPC restrita ao service role para registrar pendência/resultado e aplicar uma nota determinística final, na versão de origem, em operação atômica. Requer prova documental e validação pelo executor; a mera existência de um documento, resposta da IA ou quantidade de campos não é prova de impacto. Notas manuais, status editoriais travados, divergências de versão/escopo e baseline ambígua falham fechadas. Registra a ligação entre nota anterior e resultado; não mexe em pré-release ou eventos.
4. Tela: rótulo de publicação em vez de ineditismo presumido; data de entrada separada de data material; não apresenta faixa “muito forte” para score preliminar; distingue IA processada de score homologado. Nenhuma prioridade ou ordenação alterada neste lote.

## Integração obrigatória antes de ativar

O executor automático da fila **ainda não está ligado**. Implementar o consumidor reutilizando motor_regras.pontuar, as réguas específicas e nota_estavel, conforme o tipo da regra. Para régua ausente, versão histórica desconhecida, evidência insuficiente, conflitos de identidade ou fonte, deixar pendente. Não transformar texto da IA em evidência oficial. Reconhecer também evidência já existente mas antes não considerada; referenciar o documento e o trecho que fundamentam a causa/consequência. Não executar coletor nem IA para reavaliar. A confirmação de materialidade e o cálculo têm de ocorrer antes de chamar a RPC. Não utilizar o service role no frontend. Para as réguas de arquivo sem ID de regra, decisão de compatibilidade explícita: não aplicar parâmetros globais por fallback. Tratar scores antigos sem identidade de regra como pendência.
 
O consumidor deve aproveitar o fluxo prospectivo de produção do PR 65 (não criar cron concorrente), reservar tarefa única e só computar após análise validada, com auditoria da versão, campos verificados e evidências utilizadas; se não houver impacto comprovado, manter nota anterior/preliminar e justificar. A fila precisa expor seu estado ao editor, com escopo RLS apropriado, antes de operar. Não confundir a mensagem atual da UI com confirmação de reavaliação.

## Aceite de banco em homologação

Em cópia isolada: sucesso validado cria exatamente uma fila; falha, reutilizado e operação não editorial não criam fila; repetição não duplica; implantação não gera backfill. Confirmar isolamento de empresa/carteira, acesso anon/authenticated negado e service_role mínimo. Testar evidência faltante/substituída/fora do evento; múltiplas notas vigentes; regra inexistente ou alterada; ausência de score; nota preliminar zero; mesma nota idempotente; nova evidência material com mudança de score; rollback íntegro em falha do INSERT; status editorial travado e score manual preservados. Verificar que rows/versões antigas, rascunhos e status ficaram iguais, salvo desvigência da nota explicitamente reavaliada. Os testes devem mostrar qualquer mudança derivada dos critérios versionados da carteira, nunca de uma nota inventada pela IA.

## Restrições

Migration em migrations_pendentes; não executar, não aplicar deploy/merge, não acionar coletores, agentes ou IA. Não reprocessar histórico. Separar desenvolvido de publicado, ativado e homologado. Revisar concorrência com PR 66 (tela), PR 67 (M7), PR 68 (M9A) e evolução do PR 65 antes de merge.
