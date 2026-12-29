-- Desfaz 20261229_empresas_sem_leitura_anonima.sql. ATENÇÃO: volta a expor sem login os nomes das empresas ativas.
begin;
drop policy if exists listar_empresas_ativas on public.empresas;
create policy listar_empresas_ativas on public.empresas for select to anon using (ativa = true);
grant select on public.empresas to anon;
do $$ begin
  if current_setting('server_version_num')::int >= 170000 then execute 'grant maintain on public.empresas to anon'; end if;
end $$;
commit;
