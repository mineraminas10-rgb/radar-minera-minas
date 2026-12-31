-- Desfaz 20270123_ia_coleta_de_outra_carteira.sql: volta a trava anterior.
create or replace function app_private.valida_api_execucao() returns trigger language plpgsql security definer set search_path to 'public', 'pg_catalog' as $function$
declare v_ev_emp uuid; v_ev_cart uuid; v_ex_emp uuid; v_ex_cart uuid;
begin
  if new.event_id is not null then
    select empresa_id, carteira_id into v_ev_emp, v_ev_cart from public.events where id = new.event_id;
    if v_ev_emp is distinct from new.empresa_id then raise exception 'evento_de_outra_empresa' using errcode = '42501'; end if;
    if v_ev_cart is not null and new.carteira_id is not null and v_ev_cart <> new.carteira_id then raise exception 'evento_de_outra_carteira' using errcode = '42501'; end if;
  end if;
  if new.execucao_id is not null then
    select empresa_id, carteira_id into v_ex_emp, v_ex_cart from public.execucoes where id = new.execucao_id;
    if v_ex_emp is distinct from new.empresa_id then raise exception 'execucao_de_outra_empresa' using errcode = '42501'; end if;
    if v_ex_cart is not null and new.carteira_id is not null and v_ex_cart <> new.carteira_id
      then raise exception 'execucao_de_outra_carteira' using errcode = '42501'; end if;
  end if;
  return new;
end $function$;
