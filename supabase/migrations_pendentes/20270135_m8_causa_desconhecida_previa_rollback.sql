-- Volta da 20270135: retira só o bloco `causa_desconhecida`. Fatos já criados não mudam.
begin;
update public.carteiras set criterio_regra = jsonb_set(criterio_regra::jsonb, '{triagem_m8_produto}',
    to_jsonb(((criterio_regra::jsonb ->> 'triagem_m8_produto')::jsonb - 'causa_desconhecida')::text))
 where id = 'dcc99361-49f1-4ee5-b362-d7dde39495aa' and criterio_regra::jsonb ? 'triagem_m8_produto';
commit;
