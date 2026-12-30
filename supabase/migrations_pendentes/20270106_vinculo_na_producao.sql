-- PENDENTE: não aplicada. Exige 20270102_producao_automatica.sql. Desfaz com 20270106_vinculo_na_producao_rollback.sql.
--
-- Acidente que a própria coleta marcou como sem vínculo minerário (faixa_vinculo = descartado) não vira tarefa na operação
-- automática: nem texto, nem IA, nem pedido a uma pessoa. A simulação de 30/12/2026 mostrou 6 acidentes de estrada, como
-- carga de carvão vegetal e combustível, indo para o editor. O fato continua no site, com a nota que já tem.
-- É escolha da carteira: aceita_sem_vinculo = true volta a aceitar. A IA já cobre acidente com vínculo; isso não muda.
begin;
alter table public.carteira_autonomia add column if not exists aceita_sem_vinculo boolean not null default false;
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz)', E'  -- (4) régua vigente',
     E'  if not coalesce(a.aceita_sem_vinculo, false) and exists (select 1 from public.m8_acidentes_detalhe z where z.event_id = p_event and z.faixa_vinculo = ''descartado'') then return jsonb_build_object(''motivo'', ''sem_vinculo_minerario''); end if;\n  -- (4) régua vigente'),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', '''aceita_sem_nota'',''prioridades''', '''aceita_sem_nota'',''aceita_sem_vinculo'',''prioridades'''),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', 'politica_ia, aceita_sem_nota, prioridades,', 'politica_ia, aceita_sem_nota, aceita_sem_vinculo, prioridades,'),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', 'coalesce((p ->> ''aceita_sem_nota'')::boolean, a.aceita_sem_nota, false),', 'coalesce((p ->> ''aceita_sem_nota'')::boolean, a.aceita_sem_nota, false), coalesce((p ->> ''aceita_sem_vinculo'')::boolean, a.aceita_sem_vinculo, false),')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then continue; end if;   -- já aplicada
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
commit;
