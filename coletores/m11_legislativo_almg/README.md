# M11 — coletor legislativo da ALMG (modo arquivo)

Primeira versão, feita para homologar o gabarito do PL 6.309/2026 (fila: FI-20261212-02).

Lê PDFs do Diário do Legislativo **já baixados** (`L<AAAAMMDD>.pdf`), reconhece as proposições citadas e
o tipo de cada ato, e monta **um dossiê por proposição**. Cada ato fica com Diário, página e trecho literal.

O que esta versão **não** faz: não grava no Supabase, não chama IA, não baixa o Diário e não entra na
rodada diária (`radar_diario.yml`). A única rede possível é a consulta da ficha com `--ficha online`
(uma requisição GET por proposição em foco, sem custo).

## Arquivos

| Arquivo | Papel |
| --- | --- |
| `diario.py` | PDF → texto, sem cabeçalho e rodapé, com a página de cada trecho |
| `reconhecimento.py` | Números de proposição (inclusive listas como "5.616 e 6.309/2026") e tipo do ato |
| `ficha.py` | Ficha da proposição: `indisponivel`, `online` ou `arquivo`. Só confere; não cria nem apaga ato |
| `dossie.py` | Dossiê por proposição, deduplicação e resumo |
| `main.py` | Linha de comando; valida a carta antes de coletar |
| `test_m11.py` | Testes com trechos literais dos Diários de 20/11 e 4/12/2026 |

Os termos de cada tipo de ato ficam na carta `cartas/base/legislativo-almg.json` (status `rascunho`).

## Regras de reconhecimento

- Retirada de pauta: a frase cita a proposição e tem um termo de `atos_retirada_pauta`.
- Retirada coletiva ("a presidência retira [...] todos os projetos constantes na pauta"): vale para as
  proposições já citadas **na mesma ata**, com `vinculo: contexto_da_reuniao`.
- Convocação de reunião que cita a proposição é `convocacao`, não retirada.
- Número sem ano só entra se o ano aparecer depois na mesma lista ("6.309, 6.027 e 5.616/2026").
- Chave do ato = proposição + data do Diário + página + tipo + hash do trecho. Rodar de novo, ou completar
  uma saída anterior com `--base`, não duplica.

## Homologação FI-02 (Windows, PowerShell)

Requer Python 3.12 ou mais novo e `pip install -r coletores/m11_legislativo_almg/requirements.txt`.

```powershell
cd "C:\Users\zecat\OneDrive\Área de Trabalho\dev radar\radar-minera-minas"
$dl  = "C:\Users\zecat\Downloads\Telegram Desktop"
$out = "C:\Users\zecat\OneDrive\Área de Trabalho\dev radar\comissao\fi-02"
New-Item -ItemType Directory -Force $out | Out-Null

# Rodada 1: ficha indisponível
python coletores\m11_legislativo_almg\main.py --pdfs $dl --diarios 2026-11-20,2026-12-04 --proposicao PL-6309-2026 --ficha indisponivel --sem-banco --saida "$out\saida-1-ficha-fora.json" *>&1 | Tee-Object "$out\execucao-1.log"

# Rodada 2: ficha de volta, completando a saída 1
python coletores\m11_legislativo_almg\main.py --pdfs $dl --diarios 2026-11-20,2026-12-04 --proposicao PL-6309-2026 --ficha online --sem-banco --base "$out\saida-1-ficha-fora.json" --saida "$out\saida-2-ficha-de-volta.json" *>&1 | Tee-Object "$out\execucao-2.log"
```

Aceite: `dossiês=1 retiradas=3 ['2026-12-04 p.73', '2026-12-04 p.75', '2026-12-04 p.80'] duplicados=0`
nas duas rodadas; na rodada 2, `0 novos` em cada Diário e `ficha=conferido`.

## Testes

```
cd coletores/m11_legislativo_almg
python -m unittest -v test_m11.py
```

Com `M11_PDFS=<pasta dos PDFs>`, roda também o teste com os PDFs reais.

## Reverter

Apagar a pasta `coletores/m11_legislativo_almg/` e o arquivo `cartas/base/legislativo-almg.json`.
Nenhum outro arquivo, tabela ou workflow foi alterado.
