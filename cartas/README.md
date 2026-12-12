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
