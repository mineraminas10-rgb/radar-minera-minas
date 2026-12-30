-- Desfaz 20270118: religa a régua V2. A versão ajustada fica guardada, desligada.
begin;
update public.carteira_ia set vigente = false where carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and vigente and observacao = 'REGUA_LICENCIAMENTO_V2_1 — prioridade alta exige urgência ou dano grave documentado';
update public.carteira_ia a set vigente = true where a.carteira_id = '3e5f6f8a-6a73-4404-8188-aaf21331b5aa'::uuid and a.modulo in ('m1','m5','m6','m7') and a.observacao = 'REGUA_LICENCIAMENTO_V2 — relevância comprovada, potencial ou indeterminada'
  and not exists (select 1 from public.carteira_ia x where x.carteira_id = a.carteira_id and x.modulo = a.modulo and x.vigente);
commit;
