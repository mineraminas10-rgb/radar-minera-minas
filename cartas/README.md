# Cartas estruturadas do Radar

Cada empresa cliente terá uma carta por tema, lida pelo coletor daquela empresa.
O texto completo de cada carta continua nas Cartas Operacionais do Google Drive
(pasta "01 | Documentos vigentes"); aqui fica só a parte que o coletor lê.

## Etapa 1 (esta pasta, 12/12/2026)

`base/` contém as cartas-base: os valores que estavam no código, copiados sem
alteração.

## Etapa 2: os coletores leem a carta

M6, M8, M9A e o filtro de descoberta passam a usar o valor da carta. Cada constante
continua escrita no código como valor padrão, seguida de uma linha como

    PESOS_M9A = cartas_config.valor("direitos-minerarios", "modulos.M9A.score.pesos", PESOS_M9A)

(`coletores/comum/cartas_config.py`). Regras:

- `RADAR_CARTAS_ORIGEM=carta` (padrão) usa a carta; `RADAR_CARTAS_ORIGEM=codigo`
  ignora as cartas e usa o valor escrito no código (reversão sem mexer em arquivo).
- Carta ausente, JSON inválido ou campo faltando interrompe o coletor na hora de
  carregar (`ErroCarta`), em vez de rodar com metade da configuração.
- Enquanto as cartas-base forem iguais ao código, a coleta não muda. Mudar um valor
  aqui muda a coleta, e o teste de paridade passa a apontar a diferença até o padrão
  do código ser atualizado junto.
- `coletores/comum/test_cartas_config.py` prova que o valor da carta chega ao coletor.

| Arquivo | Tema | Módulos |
| --- | --- | --- |
| `base/direitos-minerarios.json` | Direitos minerários | M9A |
| `base/acidentes-ambientais.json` | Acidentes ambientais | M8 |
| `base/outorgas-agua.json` | Outorgas de água | M6 |
| `base/descoberta.json` | Filtro de descoberta (P1–P12) | M6, M8, M9A |

O teste `coletores/comum/test_carta_paridade.py` compara cada valor da carta com a
constante do código e falha com qualquer diferença. Para rodar:

    cd coletores/comum
    python -m unittest -v test_carta_paridade.py

## Etapa 3: coletor único que aciona cada carta

Cada carta de tema tem uma seção `execucao`, que o coletor único (`coletores/coletor.py`) lê:

    "execucao": {
      "modulo": "M8",                 # qual coleta esta carta aciona
      "ativa": true,                  # false = a rodada diária pula esta carta
      "dias_semana": ["seg", "ter", "qua", "qui", "sex", "sab", "dom"],
      "timeout_minutos": 30,          # tempo máximo do job
      "parametros": {"janela_dias": 30}
    }

A rodada diária (`radar_diario.yml`) valida as cartas, lista o que roda hoje
(`coletor.py planejar`) e chama `coletor.yml` uma vez por empresa x carta, em paralelo.
Os parâmetros aceitos por módulo e a parte técnica (pasta, programas, testes) ficam em
`coletores/comum/registro_modulos.py`. Uma empresa cuja pasta (`cartas/<empresa>/`) tenha cartas de coleta (schema `radar-carta/1`
com `execucao`) usa as suas; sem elas, usa a carta-base. Hoje a Mineraminas coleta com a carta-base.

Para rodar uma carta à mão: Actions > "Coletor único - aciona uma carta" > Run workflow,
com `ajustes` em JSON para mudar um parâmetro só naquela rodada (ex.: `{"limite": 3}`).
Os workflows antigos `coletor_m6.yml`, `coletor_m8.yml` e `coletor_m9a.yml` continuam
disponíveis até duas rodadas aprovadas do coletor único.

## O que ainda não está na carta-base

Conferido em 28/12/2026. Continuam só no código:

- Prompts da IA assistida (`supabase/functions/_shared/prompts.ts`): têm versão própria e só mudam com deploy da função.
- Valores padrão dos workflows (limite de casos, piso de criticidade, máximo de requisições): são limites de execução; quem dispara pode trocar.

Já saíram do código: as palavras "barragem" e "rompimento" e os indícios lidos na descrição do comunicado (`acidentes-ambientais`,
`gravidade.termo_barragem`, `gravidade.termo_rompimento` e `leitura_texto.indicios_da_descricao`); quais prioridades entram na fila
(já vinha de `encaminhamento.prioridades_fila`; o arquivo antigo `fila_editorial.py`, sem uso, foi apagado); os limites do redutor do M6 (`outorgas-agua`, `score.redutor_limites_pontos`) e os termos dos atos do M11
(`modulos.M11.atos` e a regra da carteira). O que sobrou no M11 (`ATOS_OBRIGATORIOS` e `TIPOS_RETIRADA`) só diz quais listas
a carta precisa trazer; nenhum termo editorial está lá.

Também ficam de fora, de propósito, por serem técnicos da fonte: URLs, seletores HTML,
expressões regulares de extração, tamanhos de download e `HOSTS_OFICIAIS`.

## Reverter

Etapa 3: reverter o commit do coletor único; a rodada diária volta a chamar os três workflows antigos.

Etapa 2: definir `RADAR_CARTAS_ORIGEM=codigo` no workflow, ou reverter o commit da etapa 2.
Etapa 1: apagar a pasta `cartas/` e o arquivo `coletores/comum/test_carta_paridade.py`.

## Regras por carteira (`cartas/regras/`)

`cartas/regras/<empresa>.json` descreve as regras de cada carteira. `coletores/comum/gerar_sementes_regras.py` transforma esses arquivos nas migrações `supabase/migrations_pendentes/*_sementes_regras_*.sql`; depois de aplicadas, a regra que vale é a do banco (`regras_evento`), editada na tela da carteira.

Cadastradas em produção em 28/12/2026, desligadas e como rascunho; não reaplicar: `20261228_sementes_regras_minera_minas_regua.sql`, `20261228_sementes_regras_minera_minas_temas.sql` e `20261229_sementes_regras_minera_minas_temas_2.sql`. O cabeçalho desses arquivos é gerado, por isso o registro fica aqui. Também cadastradas em 28/12, desligadas; não reaplicar: `20261230_sementes_regras_minera_minas_autos.sql` e `20261230_sementes_regras_minera_minas_ajustes.sql` (versão 2 de áreas da ANM, pilhas e comunidades).

- Precedência: a regra vence a carta-base (só com `herda: "carta-base"`); a carteira manda nas bandas, pesos e critério; a fonte manda no endereço e em estar ativa.
- Regra nova nasce desligada. Só liga depois de homologada; regra ligada não é editada, ganha versão nova.
- O contrato de cada adaptador está em `coletores/comum/adaptadores.json`.
- Régua de criticidade da carteira: a partir da `CRIT-V2.0` ela mora inteira na regra (`modulos.<módulo>.criticidade.parametros`): pesos, gatilhos, termos, recorte territorial (`m9a.recorte_territorial`), camadas de mapa e distâncias (`m9a.relevancia`). `cartas/reguas/*.json` é só o texto de partida das sementes; coleta por regra sem esses parâmetros para com erro, sem cair em valor do código. A rodada diária segue na régua em arquivo até as regras serem ativadas.
- Ato avaliado por causa e consequência: a partir da `CRIT-V3.0`, os objetos listados em `m9a.contexto.objetos` (hoje, a suspensão judicial de lavra) não pontuam pelo ato nem pelo porte. Só impacto comprovado em documento pontua; indício sem prova vai para apuração com nota zero; sem consequência, não gera matéria. Causas, termos, graus, quantidades, abrangência, porte e indícios são todos da regra da carteira.
- `CRIT-V3.1` leva o mesmo princípio a todos os atos da ANM (perda de título, guia de utilização, barragem, alvará, servidão e o que hoje cairia fora da lista): sem consequência comprovada a nota é zero. `pontua_com_outros_documentos` diz em quais objetos um documento externo oficial pode comprovar o impacto; `indicios_do_mapa` diz quais relações do mapa só levam a apuração; `fases_sem_apuracao` evita que protocolo de rotina vire apuração.
- Impacto em comunicados de acidente (M8): o bloco opcional `modulos.M8.gravidade.impacto` separa impacto comprovado, possível e negado. Possível não pontua e vai para conferência humana. Sem o bloco, vale a leitura anterior.
- `ajustes_do_modulo` em `cartas/regras/*.json` troca só os caminhos citados da configuração do módulo, para não copiar a regra inteira.
- Ver sem gravar: `python coletores/coletor.py planejar-regras --incluir-em-homologacao` e `python coletores/coletor.py rodar-regras --simular`.
- Gravar exige `RADAR_REGRAS_ORIGEM=supabase`. Sem ela, vale a rodada diária pelas cartas, como antes.

## Ajustes da rodada diária

`ajustes/<tema>.json` guarda blocos opcionais que a rodada diária lê sem mudar a carta-base, que continua igual ao
código. Sem o bloco, ou com ele desligado, nada muda. A coleta por regra de carteira não lê esta pasta: quem quiser o
mesmo bloco numa carteira o escreve na regra dela.

| Bloco | O que faz quando ligado |
| --- | --- |
| `identidade_empresas` (M9A, M8) | Nome ambíguo, como "Vale", só conta como empresa grande quando é a própria empresa. |
| `encaminhamento.lista_a_apurar` (M9A) | Transferência aprovada pela ANM fica em apuração em vez de ser arquivada: até 30 dias, ou 2 anos entre duas empresas grandes. Não muda nota. |
| `encaminhamento.cessao_pequena` (M9A) | **Desligado.** Cessão de área em pesquisa, de até 200 hectares no caso e sem empresa grande, vai para o arquivo com o motivo, mesmo recente ou de mineral estratégico. Vence a `lista_a_apurar`. Sem área ou sem titular, não se aplica. |
| `encaminhamento.grava_motivo_descarte` (M6) | A outorga nova descartada grava o motivo e a palavra do documento que o sustenta. |

`identidade_empresas`, `lista_a_apurar` e `grava_motivo_descarte` foram ligados em 30/12/2026 com o ok da Raphaela. Para desligar: voltar a `false`. Só fatos novos são afetados.

`ajustes/casos-prioritarios.json` lista casos que a editora pediu para acompanhar de perto (`coletores/comum/casos_prioritarios.py`).
Ligado, toda rodada diária confere o último ato dos processos na ANM, as audiências e decisões de licença na Semad e as pautas e
decisões da CMI/Copam. O que não estava em `ajustes/casos-prioritarios-retrato.json` entra em apuração no topo da fila, sem nota e sem arquivamento automático.
Ligado em 30/12/2026 com o ok da Raphaela. Para desligar tudo: `ativo: false`; o `ativo` de cada caso liga ou desliga só ele. Ver sem gravar:
`python coletores/comum/casos_prioritarios.py --simular`.

O bloco `vigias`, do mesmo arquivo, procura os próximos casos: licenciamento minerário de classe 5 ou 6 na Semad, item da CMI/Copam
com barragem ou classe 5/6 e notícia oficial do TCE-MG sobre mineração. Entra como "A apurar", fora do topo. Cada vigia tem o seu
`ativo`; os dois foram ligados em 30/12/2026 com o ok da Raphaela (PR 73). `--tudo` mostra o que entraria com tudo ligado, sem gravar. O TCE-MG e o Nacab (assessoria dos
atingidos, que noticia decisões do TJMG e do Incra) são leitura complementar: se o site recusar o acesso, a rodada avisa e segue.
