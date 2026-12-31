-- RAD-105. Pedaço de tabela de outorga (sem titular, sem decisão e sem portaria) deixa de ser elegível para a IA paga.
-- A lista da tela, o lote manual, a produção automática e a chamada direta usam a mesma função: a regra vale nas quatro.
-- Não apaga evento nem muda status, nota ou revisão. É escolha da carteira: atualidade.aceita_fragmento = true volta a aceitar.
-- O motivo vai junto com um que a função executar-ai publicada já conhece, então o bloqueio vale sem republicá-la.
-- Volta: 20270126_ia_sem_fragmento_rollback.sql
begin;
create or replace function app_private.evento_e_fragmento(p_event uuid) returns boolean language sql stable security definer set search_path to 'public', 'pg_catalog' as $f$
  select coalesce((select e.modulo::text = 'M6_outorgas' and e.tipo_evento ilike 'indeterminad%'
      and (btrim(coalesce(e.empresa, '')) = '' or e.empresa ilike '%não identificado%')
      and (btrim(coalesce(e.processo, '')) = '' or e.processo ~ '^ato-[0-9a-f]+$')   -- ato-…: número interno, criado quando o texto não traz portaria
    from public.events e where e.id = p_event), false)
$f$;
revoke all on function app_private.evento_e_fragmento(uuid) from public;
do $$
declare d text; r record;
begin
  for r in select * from (values
    ('public.ia_elegibilidade_evento_para_ia(uuid)', E'  if v_flag is not null then f := f ||',
     E'  if not coalesce((c.atualidade ->> ''aceita_fragmento'')::boolean, false) and app_private.evento_e_fragmento(p_event_id) then\n    f := f || ''{"fragmento_de_documento":true,"descartado_por_regra_deterministica":true}''::jsonb;\n  end if;\n  if v_flag is not null then f := f ||'),
    ('app_private.carteira_ia_erro(jsonb, jsonb)', '''marcos'',''classes'') limit 1;', '''marcos'',''classes'',''aceita_fragmento'') limit 1;'),
    ('app_private.carteira_ia_erro(jsonb, jsonb)', E'  if (a ->> ''dias_fato_novo'')::int not between',
     E'  if a ? ''aceita_fragmento'' and jsonb_typeof(a -> ''aceita_fragmento'') <> ''boolean'' then return ''aceita_fragmento: verdadeiro ou falso''; end if;\n  if (a ->> ''dias_fato_novo'')::int not between')
  ) x(f, de, para) loop
    d := pg_get_functiondef(r.f::regprocedure);
    if position(r.para in d) > 0 then continue; end if;   -- já aplicada
    if (length(d) - length(replace(d, r.de, ''))) / length(r.de) <> 1 then raise exception 'a função % mudou: revise esta migração', r.f; end if;
    execute replace(d, r.de, r.para);
  end loop;
end $$;
commit;
