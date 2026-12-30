-- PENDENTE: não aplicar em produção sem aprovação. Desfaz com 20270104_decisao_com_motivo_rollback.sql.
-- Exige antes a etapa 5 do registro central (coordenacao.motivos, coordenacao.decisoes_editoriais e coordenacao.v_decisao).
-- Etapa 5, parte do site (RAD-098). Autorização separada, porque acrescenta um gatilho à tabela de eventos.
-- Não muda nenhum evento existente. As decisões antigas não são preenchidas nem interpretadas.
begin;
-- Toda decisão feita por uma pessoa gera uma linha. Pelo botão novo, com motivo; por outro caminho, "sem motivo", com autor e data.
create function app_private.registrar_decisao_editorial() returns trigger language plpgsql security definer set search_path = pg_catalog as $$
declare dec text := case new.status_editorial::text when 'descartado' then 'descartada' when 'em_apuracao' then 'apuracao' when 'pronto_para_publicar' then 'aprovada' when 'publicado' then 'aprovada' end;
  m text := nullif(current_setting('coordenacao.motivo',true),''); quem text; ant uuid;
begin
  if auth.uid() is null or dec is null then return new; end if; -- robôs e cortes automáticos não contam como decisão humana
  if m is null and new.status_editorial::text='publicado' and old.status_editorial::text='pronto_para_publicar' then return new; end if; -- a aprovação já foi registrada
  begin
    select nome into quem from public.usuarios_perfil where id=auth.uid();
    select id into ant from coordenacao.v_decisao where event_id=new.id and sugestao_id is null order by em desc limit 1;
    insert into coordenacao.decisoes_editoriais(event_id,decisao,motivo,texto,por,origem,substitui) values (new.id,dec,m,case when m is not null then current_setting('coordenacao.texto',true) end,coalesce(quem,auth.uid()::text),case when m is null then 'site_sem_motivo' else 'site' end,ant);
  exception when others then if m is not null then raise; end if; raise warning 'registrar_decisao_editorial: %', sqlerrm; -- sem motivo, a falha do registro não impede o trabalho do editor
  end; return new; end $$;
create trigger trg_registrar_decisao_editorial after update of status_editorial on public.events for each row when (old.status_editorial is distinct from new.status_editorial) execute function app_private.registrar_decisao_editorial();
-- Botões do site: situação e motivo na mesma operação. Roda com a permissão de quem clicou, então as travas atuais de acesso e publicação continuam valendo.
create function public.decisao_editorial_registrar(p_evento uuid, p_status text, p_motivo text, p_texto text) returns jsonb language plpgsql security invoker set search_path = pg_catalog as $$
declare s public.events.status_editorial%type := p_status;
begin
  if p_status not in ('descartado','em_apuracao','pronto_para_publicar') then raise exception 'status_sem_decisao: %', p_status using errcode='check_violation'; end if;
  if nullif(btrim(p_texto),'') is null or not exists (select 1 from public.motivos_editoriais() m where m.codigo=p_motivo) then raise exception 'motivo_obrigatorio' using errcode='check_violation'; end if;
  perform set_config('coordenacao.motivo',p_motivo,true); perform set_config('coordenacao.texto',p_texto,true);
  update public.events set status_editorial=s where id=p_evento and status_editorial is distinct from s;
  if not found then raise exception 'nada_mudou: sem permissão ou situação já era esta' using errcode='insufficient_privilege'; end if;
  perform set_config('coordenacao.motivo','',true); perform set_config('coordenacao.texto','',true);
  return jsonb_build_object('evento',p_evento,'status',p_status,'motivo',p_motivo);
end $$;
create function public.motivos_editoriais() returns table (codigo text, nome text) language sql stable security definer set search_path = pg_catalog as $$ select codigo, nome from coordenacao.motivos where ativo order by erro, nome $$;
revoke all on function public.decisao_editorial_registrar, public.motivos_editoriais, app_private.registrar_decisao_editorial from public, anon;
grant execute on function public.decisao_editorial_registrar, public.motivos_editoriais to authenticated;
commit;
