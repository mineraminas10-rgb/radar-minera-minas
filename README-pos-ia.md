# PR 70 — Coerência editorial e reavaliação prospectiva (RAD-108)

**30/12/2026 — homologação técnica isolada; não ativado.** Preservar PR 63 (identidade SCM), PR 68 (correção dos 86 scores), PR 65 (produção automática) e as entregas M7. Não repetir coleta nem IA. Auditoria anterior encontrou 23 grupos candidatos a duplicidade (50 registros; 27 excedentes), não duplicatas confirmadas. Processo 830.184/2021: ouro, ferro e manganês registrados; não escolher substância sem documentos oficiais.

## Fluxo entregue

- Nova análise editorial com sucesso e validação ok enfileira tarefa transacional. Sem backfill, sem reagendamento de IA, sem sobrescrever rascunhos. Execução reutilizada/falha não enfileira.
- Consumidor determinístico em coletores/comum/reavaliacao_pos_ia.py: reserva por empresa; confere régua, versão, carteira, fonte, baseline, campos e documentos oficiais; reutiliza motor_regras.avaliar e nota_estavel. A IA nunca fornece score. Ato/porte/valor sem impacto não pontuam. Evidências divergentes/ausentes, identidade duplicada, regra ausente, desativada ou versão divergente resultam em pendência.
- Regras genéricas individuais: snapshots rastreáveis dos campos da fonte para futuras capturas; captura agrupada/expandida exige prova dos membros (pendência). M8/M9A: adaptadores condicionais às versões de criticidade ligadas, documentos e, para M8, confirmações humanas existentes; nenhuma regra legada recebe régua genérica por fallback. Outros módulos sem caminho compatível permanecem pendentes.
- RPC com lease, rechecagem de snapshot, regra, versão, histórico, manual e status editorial, transação e deduplicação. Nova evidência ou revisão humana elegível pode reabrir pendência; não há reprocessamento de execução antiga à instalação.
- UI mostra estado pós-IA por RLS, distinto de IA processada. View de candidatos M9A não mescla nem apaga eventos.
- Job nas duas agendas já existentes: diária após produção e horária independente da coleta, somente em execuções agendadas e com RADAR_REAVALIACAO_POS_IA=ligada. Sem cron novo; reserva impede duplicação. Empresa ausente: não consome. IA manual atendida no próximo horário regular. Nenhuma chamada adicional paga.

## Homologação isolada

    cd coletores/comum
    python -m unittest test_reavaliacao_pos_ia test_impacto test_motor_regras.TestAvaliacao -v
    cd ../..
    npm install --no-save --ignore-scripts @electric-sql/pglite@0.3.14
    node supabase/tests/test_pos_ia_pg.mjs

37 testes Python (21 novos + 16 regressão) e 15 casos PostgreSQL/PGlite. Teste integrado calcula 65/B no motor a partir de campos comprovados, insere a nota final em fixture com baseline zero e verifica a preservação do score anterior e pré-release. Testes cobrem RLS, concorrência, evidências, idempotência, versão, exclusão de IA inválida, nota manual e status travado. Dados sintéticos. Não equivale a homologação de fontes reais nem a staging com todo o esquema de produção.

## Bloqueios antes de ativar

Na leitura de 30/12/2026: 85 regras cadastradas, nenhuma ativa/homologada; nenhum evento ou score vigente vinculado a versão da regra. Sem vincular a versão inequívoca, o executor só registra pendência; não inventar vínculos, não recalcular legado e não autorizar ativação em massa. Validar M8/M9A com versão real e provas estruturadas, cobertura dos demais tipos de captura e UI/cron em homologação. Conferir conflito com main antes de merge.

Ativação exige aprovação específica: migração pendente, homologação de regras/fontes, aprovação das estratégias de vínculo prospectivo, publicação do PR e variável separada. Desativação operacional: remover variável para interromper consumo; para parar também enfileiramento, remover apenas gatilhos prospectivos mediante aprovação, preservando tabela e notas. Nenhum comando de histórico, IA, coletor ou agente como teste.
