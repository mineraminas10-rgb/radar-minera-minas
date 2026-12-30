# Coleta diária na hora certa

O agendamento do GitHub não garante horário: de 22 a 29/12/2026 a rodada das 6h começou entre 12h30 e 16h50. Aqui o relógio passa a ser o do banco (Supabase Cron), que pede ao GitHub para começar a mesma rodada. O agendamento do GitHub fica de reserva e não repete a do dia.

## Ligar

1. Merge do PR (a reserva passa a conferir se a rodada do dia já aconteceu).
2. Aplicar `20270104_coleta_no_horario.sql`. Sem a chave, ela não chama nada.
3. A Raphaela cria uma chave do GitHub só para este repositório, com uma permissão: **Actions, leitura e escrita**. Validade sugerida: 1 ano.
4. A Raphaela guarda a chave no cofre do Supabase com o nome `radar_github_disparo`. Nunca em conversa, planilha ou arquivo.

A partir daí roda todo dia às 6h de Brasília. Se o GitHub recusar, tenta às 6h10 e às 6h25; se não der, abre um problema na tela e a reserva faz a coleta mais tarde.

## Mudar o horário

`select cron.schedule('radar-coleta-6h', '0,10,25 9 * * *', 'select app_private.coleta_disparar()');` O horário é UTC: some 3 horas ao de Brasília. Mudar também o `radar-coleta-6h-aviso`, para 10 minutos depois da última tentativa.

## Voltar atrás

- Pausar: `select cron.alter_job((select jobid from cron.job where jobname = 'radar-coleta-6h'), active := false);`
- Desfazer: `20270104_coleta_no_horario_rollback.sql` e apagar a chave no GitHub.

Nos dois casos a coleta volta a depender do agendamento do GitHub, como hoje. Nenhum evento, nota ou texto é tocado.

## Limite conhecido

Enquanto um pedido espera para sair, a chave aparece na fila interna do `pg_net`, visível a quem tem acesso direto ao banco. Por isso ela só pode mexer nas rotinas deste repositório.
