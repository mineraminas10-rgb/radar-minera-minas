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

Etapa 2: definir `RADAR_CARTAS_ORIGEM=codigo` no workflow, ou reverter o commit da etapa 2.
Etapa 1: apagar a pasta `cartas/` e o arquivo `coletores/comum/test_carta_paridade.py`.
