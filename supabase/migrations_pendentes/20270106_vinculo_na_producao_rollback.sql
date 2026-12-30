-- Desfaz 20270106_vinculo_na_producao.sql. Recusa se alguma carteira tiver escolhido aceitar acidente sem vínculo.
begin;
do $$
declare d text; r record;
begin
  if exists (select 1 from information_schema.columns where table_schema = 'public' and table_name = 'carteira_autonomia' and column_name = 'aceita_sem_vinculo') then
    if exists (select 1 from public.carteira_autonomia where aceita_sem_vinculo) then raise exception 'rollback_recusado: há carteira que escolheu aceitar acidente sem vínculo'; end if;
  end if;
  for r in select * from (values
    ('app_private.producao_avaliar(uuid, public.carteira_autonomia, timestamptz)', E'  if not coalesce(a.aceita_sem_vinculo, false) and exists (select 1 from public.m8_acidentes_detalhe z where z.event_id = p_event and z.faixa_vinculo = ''descartado'') then return jsonb_build_object(''motivo'', ''sem_vinculo_minerario''); end if;\n', ''),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', '''aceita_sem_vinculo'',', ''),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', ' aceita_sem_vinculo,', ''),
    ('public.carteira_autonomia_salvar(uuid, jsonb)', ' coalesce((p ->> ''aceita_sem_vinculo'')::boolean, a.aceita_sem_vinculo, false),', '')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.de in d) > 0 then execute replace(d, r.de, r.para); end if;
  end loop;
end $$;
alter table public.carteira_autonomia drop column if exists aceita_sem_vinculo;
commit;
