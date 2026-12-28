-- Completa isolamento/00_producao.sql com o acesso sem login que existe em produção (catálogo lido em 28/12/2026).
-- Corpo das funções reduzido: o que se testa aqui é quem pode chamar. Dados fictícios. Nunca aplicar em produção.
create policy listar_empresas_ativas on public.empresas for select to anon using (ativa = true);
grant select on public.empresas to anon;
create function public.fila_excecao_revisao_ativa(p uuid) returns boolean language sql stable security definer set search_path to 'public' as $$ select false $$;
create function public.fila_bloqueios_por_evento(a uuid, b text, c text, d text, e text, f jsonb, g jsonb) returns jsonb language sql stable security definer set search_path to 'public' as $$ select '[]'::jsonb $$;
create function t.trava() returns trigger language plpgsql as $$ begin
  if new.status_editorial = 'publicado' and not public.fila_excecao_revisao_ativa(new.id) and public.fila_bloqueios_por_evento(new.id, '', '', '', '', '{}', '{}') is not null then
    raise exception 'sem_revisao_humana'; end if;
  return new; end $$;
create trigger trava_teste before update on public.events for each row execute function t.trava();
grant usage on schema t to anon, authenticated;
do $$ declare f text; begin
  foreach f in array array['fila_excecao_revisao_ativa(uuid)', 'fila_bloqueios_por_evento(uuid,text,text,text,text,jsonb,jsonb)', 'trg_regra_evento_carteira_herda_e_valida()', 'trg_regra_evento_versao_imutavel()', 'trg_regra_evento_auditoria()'] loop
    if to_regprocedure('public.' || f) is null then execute format('create function public.%s returns trigger language plpgsql as $f$ begin return new; end $f$', f); end if;
    execute format('grant execute on function public.%s to public, anon, authenticated, service_role', f);
  end loop; end $$;
create function t.sou(p text) returns void language sql as $$ select set_config('t.uid', p, false), set_config('t.role', 'authenticated', false); $$;
