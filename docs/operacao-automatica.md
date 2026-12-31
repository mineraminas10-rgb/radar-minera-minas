# Operação automática: como ligar, acompanhar, parar e voltar

Tudo nasce desligado. São três chaves independentes, e nenhuma liga a outra:

| Chave | Onde | O que libera |
| --- | --- | --- |
| `RADAR_PRODUCAO = ligada` | variável do repositório | o passo 4 da rodada das 6h (planejar, produzir, conferir problemas) |
| modo da carteira | Carteiras › Operação automática | `desligado`, `simulacao` ou `piloto`, uma carteira por vez |
| `RADAR_REGRAS_AGENDA = ligada` (com `RADAR_REGRAS_ORIGEM = supabase`) | variável do repositório | a agenda das regras **homologadas e ativas**; rascunho nunca entra |

## Caminho de um fato

1. A coleta grava o fato. Só entra o que chegou depois da ativação da carteira; ato novo provado reabre caso antigo.
2. Confere fonte, prova, data, empresa e carteira.
3. Descarta repetido e registro sem titular ou ato identificado.
4. Usa a nota e a prioridade já calculadas pela carteira. Faixa D continua dependendo de uma pessoa.
5. Escolhe o mais barato que resolve: texto com os dados oficiais, IA, especialista ou pessoa.
6. Na IA, confere o teto global, o da empresa e o da carteira no instante da chamada.
7. O texto vai para a fila do editor. Status, nota e revisão não mudam. Nada é publicado.

## Etapas e critério para passar

| Etapa | O que roda | Passa quando |
| --- | --- | --- |
| 0. Instalar desligado | migrações 20261230 e 20270101 a 20270103, função `executar-ai`, merge | contagem e hash de eventos e notas iguais antes e depois; `producao_planejar` responde `desligada` |
| 1. Simulação | as carteiras com coleta, em `simulacao` | 3 dias diferentes; zero tarefa de ato antigo ou repetido; amostra conferida pela Raphaela |
| 2. Piloto | uma carteira em `piloto`, com teto aprovado | 7 dias; pelo menos 10 textos avaliados; aceitação acima de 50%; gasto dentro do teto; nenhum problema grave aberto |
| 3. Expansão | uma carteira por vez | os mesmos critérios em cada uma |
| 4. Empresa nova | cadastro, metas, temas, regras e tetos próprios | começa de novo na etapa 1 |

`producao_prontidao(carteira)` mostra a lista na tela. Ela informa; quem liga é o master.

## Quando para sozinha

- 3 falhas seguidas, ou editor recusando metade ou mais de pelo menos 10 textos (ajustável por carteira).
- Teto de IA atingido: a tarefa volta para a fila e espera o dia seguinte.
- Fonte com falha ou sem leitura há 30 horas abre um único aviso, que só fecha com a leitura boa seguinte.

Salvar a carteira de novo retoma, contando do zero.

## Como voltar atrás

1. Uma carteira: modo `desligado`. A fila é cancelada e o que já existe fica.
2. Tudo: apagar `RADAR_PRODUCAO`. A coleta das 6h continua como hoje.
3. Código: reverter o merge e republicar a versão anterior de `executar-ai`.
4. Banco: os arquivos `_rollback.sql`, na ordem inversa. Eles recusam se já houver registro, para não apagar histórico.

## Instalação

Ordem: migrações, depois a função, depois o merge. A função nova funciona com o banco antigo; orçamento cadastrado com a função antiga recusaria toda chamada, por falta de estimativa.

## Acidentes ambientais (migração 20270106, pendente)

A IA já cobre o módulo de acidentes quando há vínculo com a mineração. Os 6 acidentes de grau C que a simulação de 30/12/2026 mandou para uma pessoa são de estrada (carvão vegetal, combustível ou sem produto informado) e a própria coleta os marcou como sem vínculo (`faixa_vinculo = descartado`).

Com a migração, eles ficam fora da fila, com o motivo `sem_vinculo_minerario`. Nada muda nos fatos nem nas notas. Cada carteira pode aceitar esses casos com `aceita_sem_vinculo`.

## Travas antes do primeiro piloto (20270126 a 20270128)

Nada aqui liga produção, regra ou IA. As três migrações nascem sem nenhuma carteira ligada.

- **Fragmento de documento não vai para a IA paga (20270126).** Ato do Diário sem titular e sem número de processo é barrado em todas as entradas (lista, lote, API e fila), com o motivo `fragmento_de_documento`. Uma carteira só aceita fragmento se `atualidade.aceita_fragmento` for `true` na configuração dela. A função `executar-ai` passa a parar sempre que o banco disser que o evento não é elegível, mesmo com um motivo que ela não conheça.
- **Reavaliação da nota por carteira e só daqui para a frente (20270127).** Além da variável `RADAR_REAVALIACAO_POS_IA`, cada carteira tem a própria chave (`reavaliacao_carteira_salvar`, só master). Tarefas criadas antes de ligar nunca são reservadas; continuam guardadas. Um desdobramento de processo acompanhado, com a chave desligada, abre só a reavaliação editorial; com ela ligada, cria tarefa própria e não reaproveita as antigas.
- **Prontidão medida por dia rodado (20270128).** Cada rodada fica registrada em `producao_rodadas`, mesmo sem fatos. Estoque baixo aparece no detalhe, mas não impede sozinho a liberação. M1, M5 e M7 vão para uma pessoa.
- **Só conta dia em que a fonte foi lida (20270129).** O dia vale quando a última tentativa de cada coletor da carteira terminou concluída. Falha às 6h com leitura boa à tarde vale; leitura parcial, interrompida ou nenhuma leitura não vale. Dia sem fato novo continua valendo. Limite: numa carteira com mais de um coletor, o que cair antes de se registrar no banco não aparece nesta conta; o aviso de falha da rodada continua mostrando.

Reverter: rodar os `_rollback.sql` na ordem 129, 128, 127, 126. Os de 127 e 128 se recusam a rodar se já houver uso registrado, para não apagar histórico.
Testes: `bash supabase/tests/gates_piloto/rodar_testes.sh`.

## Impacto informado com causa desconhecida (M8, 20270135)

Comunicado de acidente que informa impacto ambiental, sem causa nem vínculo minerário esclarecidos (caso de Ataléia, 25/12/2026), pode ir para apuração em vez do descarte. É um bloco da triagem da carteira (`triagem_m8_produto.causa_desconhecida`); carteira sem o bloco funciona como antes.

- **Entra só se tudo valer:** impacto da lista da carteira; nenhum outro produto declarado; causa dita desconhecida ou não informada; modalidade fora de transporte; e o mínimo de indícios (`indicios_minimos`, nunca zero).
- **Indícios:** efeito de interesse, termo do setor, município da lista ou processo da ANM já guardado no Radar para o município. Indício não é vínculo.
- **Sem ponto:** nota zero, sem gravidade e sem vínculo. Segue fora da IA paga e da produção automática (`sem_vinculo_minerario`) até uma pessoa confirmar.
- **Qualidade:** cada indício aparece como forte, médio ou fraco, na ordem do mais consistente (`qualidade`, na carteira). Serve à homologação: hoje só a quantidade decide.
- **Modos:** `previa` mantém o descarte e escreve no motivo o que faria (na Fila, status "Descartado com aviso de regra em prévia"); `ligada` encaminha; `desligada` não avalia. Vale só para comunicado novo.
