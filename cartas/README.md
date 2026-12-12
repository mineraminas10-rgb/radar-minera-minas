# Cartas estruturadas do Radar

Cada empresa cliente terá uma carta por tema, lida pelo coletor daquela empresa.
O texto completo de cada carta continua nas Cartas Operacionais do Google Drive
(pasta "01 | Documentos vigentes"); aqui fica só a parte que o coletor lê.

## Etapa 1 (esta pasta, 12/12/2026)

`base/` contém as cartas-base: os valores que hoje estão no código, copiados sem
alteração. Nenhum coletor lê estes arquivos ainda, então a coleta não muda.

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

## O que ainda não está na carta-base

Estes valores continuam escritos dentro do corpo de funções, sem nome próprio, e só
entram na carta depois de virarem constantes (etapa 2):

- M8: limites de nível do vínculo (8, 5, 2) e da gravidade (7, 4, 1) em `m8_acidentes/scoring.py`.
- M6: tetos das travas (59 e 79) e redutor de 10 a 25 pontos em `m6_outorgas/scoring.py`.
- M9A: cerca de 50 termos de "titularidade sem impacto" na linha 150 de `coletores/main.py`.
- Valores padrão dos workflows (limite de casos, piso de criticidade, máximo de requisições).

Também ficam de fora, de propósito, por serem técnicos da fonte: URLs, seletores HTML,
expressões regulares de extração, tamanhos de download e `HOSTS_OFICIAIS`.

## Reverter

Apagar a pasta `cartas/` e o arquivo `coletores/comum/test_carta_paridade.py`.
Nada mais foi alterado.

## Cartas editoriais da Mineraminas (`mineraminas/`, 12/12/2026)

A pasta `mineraminas/` traz a carteira enxuta de 7 cartas que a Raphaela decidiu em 12/12/2026. As cartas de `base/` continuam organizadas por coletor. As editoriais são organizadas pelo que o leitor recebe, e cada uma informa quais coletores a alimentam.

| Arquivo | Carta | Coletores (coletando / planejados) |
| --- | --- | --- |
| `carta-1-descoberta.json` | Descoberta e roteamento | M6, M8, M9A |
| `carta-2-emergencias-geotecnia.json` | Emergências, acidentes e geotecnia | M8 / M9B |
| `carta-3-direitos-regulacao.json` | Direitos minerários e regulação | M9A |
| `carta-4-licenciamento-agua.json` | Licenciamento ambiental e água | M6 / M7 |
| `carta-5-fiscalizacao-justica.json` | Fiscalização, multas, justiça e crimes | — / M3 |
| `carta-6-mercado-arrecadacao.json` | Mercado, minerais críticos e arrecadação | — |
| `carta-7-territorio-patrimonio.json` | Território, comunidades e patrimônio | — |

Todas estão em `rascunho`. **Nenhum coletor lê estes arquivos**, e a validação que roda antes da coleta (`radar_diario.yml`) não olha esta pasta. Assim, uma carta editorial com erro nunca bloqueia a rodada.

Cada carta lista separadamente as fontes já aprovadas e as fontes pendentes. Uma fonte só entra como aprovada se o endereço passar por `rotas.url_permitida`, ou seja, se estiver dentro dos hosts oficiais. Fonte com host novo fica como pendente até a aprovação da Raphaela.

Na carta 1, o roteamento segue uma ordem: **primeiro o tipo de ato oficial, depois o risco agudo**. Essa ordem é uma proposta e ainda está pendente de decisão. A carta também traz casos de referência que servirão de teste para o roteador da etapa 2.

Para validar:

    python coletores/comum/validar_cartas.py --editoriais
    cd coletores/comum && python -m unittest -v test_cartas_editoriais.py

Para reverter, apague `cartas/mineraminas/` e `coletores/comum/test_cartas_editoriais.py` e desfaça a mudança em `coletores/comum/validar_cartas.py`. A coleta não é afetada.
