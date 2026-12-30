# PR 70 — Coerência editorial e reavaliação da nota depois da IA (RAD-107 e RAD-108)

**30/12/2026: PR 70 na main e migrações 20270107 e 20270108 aplicadas em produção. Nada ligado: nenhuma regra ativa, nenhuma variável criada.** Ficam como estão o PR 63 (identidade SCM), o PR 68 (86 notas corrigidas), o PR 65 (produção automática), o PR 69 (horário fixo) e as entregas do M7.

## O que acontece quando estiver ligado

1. A análise de IA termina e passa na validação. O banco abre uma tarefa, uma por análise, com a regra, a versão, a nota de partida e as evidências daquele momento.
2. Na próxima execução regular, `coletores/comum/reavaliacao_pos_ia.py` reserva a tarefa e confere empresa, carteira, fonte, regra, versão, faixas e provas oficiais.
3. A nota sai do mesmo motor e da mesma régua versionada da carteira. O texto da IA não é lido.
4. Havendo prova, a função do banco grava a nota nova e tira a vigência da anterior na mesma transação. Sem prova ou sem regra, a nota fica e a tarefa guarda o motivo.

A tarefa parada volta sozinha, sem outra IA, quando chega evidência nova, quando a editora confirma um fato do M8 ou quando a regra já vinculada é homologada e ligada.

## O que foi corrigido na integração final

| Problema encontrado | Efeito | Correção |
|---|---|---|
| Evento do M8 e do M9A tem duas notas vigentes: sinais do módulo e régua da carteira | todo evento real desses módulos ficaria preso em "múltiplas notas" | a régua da carteira é a nota de partida; só duas da mesma família são ambíguas |
| A nota da régua não guardava regra e versão | o M8 e o M9A nunca teriam versão compatível | `criticidade_db.linha_score` grava as duas nas rodadas por regra |
| O M9A guarda a planilha oficial da ANM sem documento por evento | faltaria prova sempre | a coluna da planilha vale como prova, só no M9A e só com a fonte ativa que pode comprovar |
| Uma captura nova virava "campos divergentes" | a nota nunca subiria nem desceria por fato novo | vale a leitura mais recente; se ela vier incompleta, a tarefa espera |
| Ato com mais de 4 mil letras perdia a prova | Diário Oficial nunca seria reavaliado | a prova dos campos da régua é guardada inteira |
| Duas análises do mesmo evento | a segunda ficava presa | a segunda parte da nota da primeira, se a régua for a mesma |
| Zero por causa desconhecida saía como nota final | parecia irrelevância confirmada | é zero preliminar (réguas com contexto, V3.0 em diante) |
| Defeito ao abrir a tarefa desfaria a gravação da IA já paga | análise perdida | a análise fica e a tarefa aparece como falha técnica |
| A fila e o estoque liam a nota vigente mais nova | podiam mostrar a de sinais no lugar da reavaliada | ordem única: pessoa, régua da carteira, demais |
| O número 20270105 já era de outra migração (PR 67) | conflito | 20270107, agora com rollback |

## Arquivos

- `supabase/migrations_pendentes/20270107_reavaliacao_pos_ia.sql`: fila, gatilhos, reserva e gravação atômica.
- `supabase/migrations_pendentes/20270108_fila_e_estoque_pos_ia.sql`: fila e estoque leem a nota certa; matéria com reavaliação em aberto não conta entre as dez. Só muda leitura.
- Cada uma tem `_rollback.sql`. O da 20270107 recusa se já houver reavaliação registrada.
- `radar_diario.yml` e `coletor_regras.yml`: um job em cada agenda que já existe, sem horário novo. Desligado enquanto `RADAR_REAVALIACAO_POS_IA` não for `ligada`. Empresa sem a variável `RADAR_EMPRESA_ID_<EMPRESA>` (`MINERAMINAS`, `PODERMINAS`) não lê nem grava nada.

O patch `RAD-108_integracao_agendas_e_teste.patch` não foi recebido. Os jobs e o teste de banco foram escritos de novo a partir da descrição dele; `test_pos_ia_pg.mjs` deu lugar a `supabase/tests/reavaliacao_pos_ia`.

## Como repetir a homologação

    python3 -m venv /tmp/venv && /tmp/venv/bin/pip install -r coletores/m8_acidentes/requirements.txt -r coletores/m9a_movimentacoes/requirements.txt psycopg2-binary
    PYTHON=/tmp/venv/bin/python bash supabase/tests/reavaliacao_pos_ia/rodar_testes.sh
    cd coletores/comum && /tmp/venv/bin/python -m unittest test_reavaliacao_pos_ia -v

O teste de banco sobe um Postgres 16 temporário com a réplica do esquema (colunas, restrições, permissões e gatilhos lidos do catálogo de produção) e as migrações anteriores. Usa a gravação real dos coletores, o motor e o executor. O M8 e o M9A rodam com as regras cadastradas, V2.0 e V3.1. A regra genérica usada é uma proposta, porque nenhuma cadastrada tem critério de impacto. Os dados são inventados: não há rede, IA nem produção.

## Quais regras já podem ser reavaliadas

São 85 linhas no banco, todas em rascunho e desligadas, que correspondem a 62 regras em sua última versão. Nenhum evento e nenhuma das 1.981 notas vigentes tem regra vinculada, e nada foi vinculado para trás.

| Caminho | Regras | Situação |
|---|---|---|
| M8 `acidentes-semad` v3 (CRIT-V2.0) e M9A `movimentacoes-anm` v5 (CRIT-V3.1) | 2 | caminho testado; para ligar, usar as versões 4 e 6 (abaixo) |
| Genéricas sem critério de impacto | 52 (16 Minera, 36 Poder) | ficam em "aguardando vínculo com a regra" até ganhar esse critério |
| Agrupadas: `areas-arrematadas-anm`, `cfem-autuacoes-mg` | 2 | faltam critério e prova de todos os membros do grupo |
| Expandidas: `almg-verba-indenizatoria`, `federal-camara-plenario`, `federal-vetos-dispositivos` | 3 | faltam critério e prova da parte expandida |
| M6 `outorgas-igam`, M7 `pautas-copam-cmi` | 2 | sem régua de criticidade; ficam pendentes |
| Filtro `descoberta-p1-p12` | 1 | não pontua; não se aplica |

Há uma proposta de critério de impacto para 13 regras genéricas do Minera Minas (RAD-077 a RAD-086), não cadastrada. Para o Poder Minas não existe proposta: é decisão editorial.

## Limites conhecidos

- No M9A, nenhum coletor grava ainda a consequência comprovada vinda de outro documento. Ela entra como evidência de `validacao_editorial` ou `documento_oficial`, com documento de uma fonte ativa da empresa que pode comprovar.
- Caso do M9A com mais de um ato fica pendente: a planilha não diz qual coluna é de qual ato.
- Falha técnica (três tentativas sem concluir) volta com evidência nova ou outra análise.
- Uma reavaliação concluída não é refeita sozinha: fato novo depois dela depende de outra análise.

## Operação: o que faltava para as regras funcionarem de verdade

| Lacuna | Efeito se ligasse assim | Correção |
|---|---|---|
| A rodada das 6h continuava coletando pela carta, antes da regra | o caso nascia sem vínculo, a regra preservava o que já existia e a nota nunca seria reavaliada | com `RADAR_REGRAS_ORIGEM = supabase` e a regra ligada, a rodada das 6h coleta pela regra, no lugar da carta (`coletor.py`) |
| A coleta pela carta carimbava a nota com a regra ligada da mesma fonte | vínculo falso: a nota vinha da régua da carta | só a coleta feita pela regra grava regra e versão |
| As versões 3 e 5 não traziam as duas correções de triagem aprovadas em 30/12 (PR 71) | transferências recentes iriam para o arquivo; "Vale do Piranga" contaria como Vale | versões `acidentes-semad` 4 e `movimentacoes-anm` 6, iguais às anteriores mais esses blocos |
| Nenhuma fonte do banco estava marcada como prova (`sources.pode_comprovar`) | toda reavaliação pararia em "aguardando vínculo" | `20270109_fontes_que_comprovam.sql`, só para as duas fontes |
| PR 68 desligaria a lista "a apurar" na régua por contexto e tiraria essas transferências do lote | mesma perda da linha acima | conciliado: a nota segue zero e o caso fica em apuração, com vaga no lote |

## Para ligar, na ordem, cada passo com autorização própria

| Passo | O que muda | Como conferir | Como voltar |
|---|---|---|---|
| 1. Merge do PR | o site publica sozinho (só a tela de regras aceita os blocos novos); a coleta segue pela carta, com o PR 68 | Pages com sucesso; rodada seguinte concluída | reverter o merge |
| 2. `20270109_fontes_que_comprovam.sql` e `20270109_sementes_regras_minera_minas_triagem_aprovada.sql` | duas fontes marcadas; duas regras em rascunho | 2 fontes, 2 regras novas, 0 ativas | os `_rollback.sql` |
| 3. Variável `RADAR_REGRAS_ORIGEM = supabase` | nada, enquanto não houver regra ligada. Vem antes das regras para nunca haver regra ligada com coleta pela carta | rodada das 6h diz a carta usada | apagar a variável |
| 4. Homologar e ligar `descoberta-p1-p12` v1 | nada sozinha: é o filtro que as outras duas usam | aparece ligada | Desligar |
| 5. Homologar e ligar `acidentes-semad` v4 | a próxima rodada das 6h coleta os acidentes pela regra | execução com regra; caso novo com regra e versão nas duas notas; nenhum caso repetido | Desligar: a rodada seguinte volta à carta |
| 6. Homologar e ligar `movimentacoes-anm` v6 | idem para a ANM. Lê 60 dias e grava até 100 casos inéditos por rodada; a maior parte nasce com zero e arquivada | igual ao passo 5, mais a lista "a apurar" | Desligar |
| 7. Variável `RADAR_REAVALIACAO_POS_IA = ligada` | a nota passa a ser recalculada depois da análise da IA | tarefas concluídas com motivo; nota anterior guardada | apagar a variável |

`RADAR_REGRAS_AGENDA` continua desligada: ela só é necessária para as rondas ao longo do dia e para as regras genéricas.

Depois de homologada, a versão não é mais editável: mudança vira versão nova. As notas e o histórico ficam em qualquer volta. Para também não abrir tarefas, remover o gatilho `trg_reavaliacao_pos_ia`.
