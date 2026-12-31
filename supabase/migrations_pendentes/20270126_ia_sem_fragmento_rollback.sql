-- Desfaz 20270126_ia_sem_fragmento.sql. Recusa se alguma carteira já usa a escolha nova, para não invalidar a configuração.
-- A migração não guarda decisão, só a regra; os eventos nunca foram tocados.
begin;
do $$
declare d text; r record;
begin
  if exists (select 1 from public.carteira_ia where atualidade ? 'aceita_fragmento') then raise exception 'rollback_recusado: há carteira com aceita_fragmento'; end if;
  for r in select * from (values
    ('public.ia_elegibilidade_evento_para_ia(uuid)', E'  if v_flag is not null then f := f ||',
     E'  if not coalesce((c.atualidade ->> ''aceita_fragmento'')::boolean, false) and app_private.evento_e_fragmento(p_event_id) then\n    f := f || ''{"fragmento_de_documento":true,"descartado_por_regra_deterministica":true}''::jsonb;\n  end if;\n  if v_flag is not null then f := f ||'),
    ('app_private.carteira_ia_erro(jsonb, jsonb)', '''marcos'',''classes'') limit 1;', '''marcos'',''classes'',''aceita_fragmento'') limit 1;'),
    ('app_private.carteira_ia_erro(jsonb, jsonb)', E'  if (a ->> ''dias_fato_novo'')::int not between',
     E'  if a ? ''aceita_fragmento'' and jsonb_typeof(a -> ''aceita_fragmento'') <> ''boolean'' then return ''aceita_fragmento: verdadeiro ou falso''; end if;\n  if (a ->> ''dias_fato_novo'')::int not between')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then execute replace(d, r.para, r.de); end if;
  end loop;
end $$;
drop function if exists app_private.evento_e_fragmento(uuid);
commit;
