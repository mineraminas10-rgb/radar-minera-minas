-- Desfaz 20261226_regras_por_carteira.sql. Recusa se houver regra ativa ou usada por evento ou nota.
-- As linhas de admin_auditoria ficam: são histórico.
begin;
do $$ begin
  if exists (select 1 from public.regras_evento where ativo)
     or exists (select 1 from public.events where regra_evento_id is not null)
     or exists (select 1 from public.event_scores where regra_evento_id is not null) then
    raise exception 'rollback_recusado: há regra ativa ou já usada. Volte a coleta com RADAR_REGRAS_ORIGEM=carta e suspenda as regras';
  end if;
  if exists (select 1 from public.regras_evento group by fonte_id, tipo_evento, subtipo_evento, versao
              having count(*) > 1 and subtipo_evento is not null) then
    raise exception 'rollback_recusado: há regras da mesma fonte em mais de uma carteira';
  end if;
end $$;

drop policy if exists regras_evento_select_acesso on public.regras_evento;
drop policy if exists regras_evento_write_master on public.regras_evento;
drop policy if exists execucoes_select_acesso on public.execucoes;
drop policy if exists log_coleta_select_acesso on public.log_coleta;
grant all on public.regras_evento, public.execucoes, public.log_coleta to anon, authenticated;
drop function if exists public.regra_ativar(uuid);
drop trigger if exists trg_regra_auditoria on public.regras_evento;
drop trigger if exists trg_regra_versao_imutavel on public.regras_evento;
drop function if exists public.trg_regra_evento_auditoria();
drop function if exists public.trg_regra_evento_versao_imutavel();
drop index if exists public.uq_regra_carteira_chave_versao;
drop index if exists public.uq_regra_uma_versao_ativa;
drop index if exists public.idx_regra_fonte;
alter table public.regras_evento drop constraint if exists chk_regra_contrato;
alter table public.regras_evento drop constraint if exists chk_regra_ativa_homologada;
alter table public.regras_evento drop constraint if exists chk_regra_status_homologacao;
alter table public.regras_evento drop column if exists chave;
alter table public.regras_evento drop column if exists status_homologacao;
alter table public.regras_evento drop column if exists homologada_por;
alter table public.regras_evento drop column if exists homologada_em;
alter table public.regras_evento alter column ativo set default true;
alter table public.regras_evento add constraint regras_evento_fonte_id_tipo_evento_subtipo_evento_versao_key
  unique (fonte_id, tipo_evento, subtipo_evento, versao);

-- Função como estava em produção em 26/12/2026.
create or replace function public.trg_regra_evento_carteira_herda_e_valida()
returns trigger language plpgsql set search_path to 'public', 'pg_catalog' as $function$
declare
  v_carteira_fonte uuid;
begin
  select carteira_id into v_carteira_fonte from sources where id = new.fonte_id;
  if new.carteira_id is null then
    new.carteira_id := v_carteira_fonte;
    return new;
  end if;
  if v_carteira_fonte is null then
    raise exception
      'regra_evento % não pode ter carteira_id (%) sem que a fonte % '
      'já tenha essa carteira definida em sources.carteira_id — '
      'preencha a fonte primeiro.', new.nome, new.carteira_id, new.fonte_id;
  end if;
  if new.carteira_id is distinct from v_carteira_fonte then
    raise exception
      'Hierarquia violada: regra_evento % tem carteira_id % mas sua fonte % '
      'pertence à carteira % — regra sempre herda a carteira da fonte, '
      'nunca diverge.', new.nome, new.carteira_id, new.fonte_id, v_carteira_fonte;
  end if;
  return new;
end;
$function$;
commit;
