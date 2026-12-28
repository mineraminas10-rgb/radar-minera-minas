-- Desfaz 20261229_sementes_regras_minera_minas_temas_2.sql. Não apaga regra que já gerou evento, nota ou foi ativada.
begin;
do $semente$
begin
  if exists (select 1 from public.regras_evento where id in ('dbb6d1cb-a518-50c7-b19f-5042e17141df', 'fab9acb9-c5e5-5ab1-aaff-ffbbe5b246f0', '3a678041-e018-563b-a54e-69b9638c5b10', 'a913f594-9671-5e9d-b67f-7db3f177bdd1', '9a65e8d5-8f52-53d4-a8ae-7670a3d7a283', '9312fe8e-fc93-5e1e-90f3-3d7d5ed097c1', '8e0dd7c8-b55f-5acf-a829-47383f4e9c05', '9cd95268-7218-5a1d-af02-b2180abeaa9a', 'c96f4a21-2d2d-521b-91b3-7a4d7a3790dd', '3be4deca-d753-5b28-b378-8caf7b33baa0') and ativo)
     or exists (select 1 from public.events where regra_evento_id in ('dbb6d1cb-a518-50c7-b19f-5042e17141df', 'fab9acb9-c5e5-5ab1-aaff-ffbbe5b246f0', '3a678041-e018-563b-a54e-69b9638c5b10', 'a913f594-9671-5e9d-b67f-7db3f177bdd1', '9a65e8d5-8f52-53d4-a8ae-7670a3d7a283', '9312fe8e-fc93-5e1e-90f3-3d7d5ed097c1', '8e0dd7c8-b55f-5acf-a829-47383f4e9c05', '9cd95268-7218-5a1d-af02-b2180abeaa9a', 'c96f4a21-2d2d-521b-91b3-7a4d7a3790dd', '3be4deca-d753-5b28-b378-8caf7b33baa0'))
     or exists (select 1 from public.event_scores where regra_evento_id in ('dbb6d1cb-a518-50c7-b19f-5042e17141df', 'fab9acb9-c5e5-5ab1-aaff-ffbbe5b246f0', '3a678041-e018-563b-a54e-69b9638c5b10', 'a913f594-9671-5e9d-b67f-7db3f177bdd1', '9a65e8d5-8f52-53d4-a8ae-7670a3d7a283', '9312fe8e-fc93-5e1e-90f3-3d7d5ed097c1', '8e0dd7c8-b55f-5acf-a829-47383f4e9c05', '9cd95268-7218-5a1d-af02-b2180abeaa9a', 'c96f4a21-2d2d-521b-91b3-7a4d7a3790dd', '3be4deca-d753-5b28-b378-8caf7b33baa0')) then
    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';
  end if;
  delete from public.regras_evento where id in ('dbb6d1cb-a518-50c7-b19f-5042e17141df', 'fab9acb9-c5e5-5ab1-aaff-ffbbe5b246f0', '3a678041-e018-563b-a54e-69b9638c5b10', 'a913f594-9671-5e9d-b67f-7db3f177bdd1', '9a65e8d5-8f52-53d4-a8ae-7670a3d7a283', '9312fe8e-fc93-5e1e-90f3-3d7d5ed097c1', '8e0dd7c8-b55f-5acf-a829-47383f4e9c05', '9cd95268-7218-5a1d-af02-b2180abeaa9a', 'c96f4a21-2d2d-521b-91b3-7a4d7a3790dd', '3be4deca-d753-5b28-b378-8caf7b33baa0');
  delete from public.carteira_fontes where source_id = '534977f0-661b-5085-ad13-4cf32255caae';
  delete from public.sources where id = '534977f0-661b-5085-ad13-4cf32255caae' and ativa is false;
  delete from public.carteira_fontes where source_id = '1b38d667-db8b-5cfe-b617-a6c9c2fe06b0';
  delete from public.sources where id = '1b38d667-db8b-5cfe-b617-a6c9c2fe06b0' and ativa is false;
  delete from public.carteira_fontes where source_id = '9e0bbcef-d942-5aa9-929a-7b1b1100a222';
  delete from public.sources where id = '9e0bbcef-d942-5aa9-929a-7b1b1100a222' and ativa is false;
  delete from public.carteira_fontes where source_id = '83d737d4-cdb6-5aa5-abd5-45c40d1a2101';
  delete from public.sources where id = '83d737d4-cdb6-5aa5-abd5-45c40d1a2101' and ativa is false;
  delete from public.carteira_fontes where source_id = '02945d98-0f96-520f-9eca-b6933a2f454c';
  delete from public.sources where id = '02945d98-0f96-520f-9eca-b6933a2f454c' and ativa is false;
  delete from public.carteira_fontes where source_id = 'ae4f4363-b95b-59b5-8c10-2bf4e84ef0cc';
  delete from public.sources where id = 'ae4f4363-b95b-59b5-8c10-2bf4e84ef0cc' and ativa is false;
end $semente$;
commit;
