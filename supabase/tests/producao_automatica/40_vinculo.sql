-- Acidente sem vínculo minerário: fora por padrão, e a carteira pode escolher aceitar
select t.sou('00000000-0000-0000-0000-00000000000a');
select t.novo('v-estrada', 'C', repeat('Carreta com carvão vegetal tombou na rodovia. ', 5), 'M8_acidentes_ambientais');
select t.novo('v-rejeito', 'C', repeat('Mineroduto rompeu e atingiu o córrego. ', 5), 'M8_acidentes_ambientais');
insert into public.m8_acidentes_detalhe (event_id, faixa_vinculo) select id, case id_evento when 'v-estrada' then 'descartado' else 'confirmado' end from public.events where id_evento in ('v-estrada', 'v-rejeito');
select t.chk('acidente sem vínculo não vira tarefa', t.motivo('v-estrada') = 'sem_vinculo_minerario', t.motivo('v-estrada'));
select t.chk('acidente com vínculo segue o caminho normal', t.motivo('v-rejeito') is distinct from 'sem_vinculo_minerario', t.motivo('v-rejeito'));
create temp table vs as select public.producao_simular('a1000000-0000-0000-0000-000000000000', '{"aceita_sem_vinculo":true}', now() - interval '1 hour') #>> '{ficaram_fora,sem_vinculo_minerario}' as com, public.producao_simular('a1000000-0000-0000-0000-000000000000', '{}', now() - interval '1 hour') #>> '{ficaram_fora,sem_vinculo_minerario}' as sem;
select t.chk('a carteira pode aceitar, e a simulação mostra antes', (select com is null and sem = '1' from vs), (select vs::text from vs));
select public.carteira_autonomia_salvar('a1000000-0000-0000-0000-000000000000', '{"aceita_sem_vinculo":true}');
select t.chk('a escolha é gravada em versão nova', (select aceita_sem_vinculo from public.carteira_autonomia where carteira_id = 'a1000000-0000-0000-0000-000000000000' and vigente));
select public.carteira_autonomia_salvar('a1000000-0000-0000-0000-000000000000', '{"max_ia_dia":3}');
select t.chk('mexer em outro limite não perde a escolha', (select aceita_sem_vinculo and max_ia_dia = 3 from public.carteira_autonomia where carteira_id = 'a1000000-0000-0000-0000-000000000000' and vigente));
