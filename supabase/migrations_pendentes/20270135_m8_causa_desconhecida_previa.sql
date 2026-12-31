-- RAD-011/069. Comunicado de acidente com impacto informado e causa ainda não esclarecida (caso de Ataléia), só na carteira
-- 2 · Emergências e geotecnia. Entra em PRÉVIA: o caso continua descartado como hoje, e o motivo diz que iria para apuração.
-- Só acrescenta o bloco `causa_desconhecida` à triagem da carteira; termos e versão atuais não mudam. Vale para comunicado novo.
-- Exige o coletor com o mesmo PR. Volta: 20270135_m8_causa_desconhecida_previa_rollback.sql
begin;
do $m$
declare v_id uuid; v_t jsonb;
begin
  select id, (criterio_regra::jsonb ->> 'triagem_m8_produto')::jsonb into v_id, v_t from public.carteiras
   where id = 'dcc99361-49f1-4ee5-b362-d7dde39495aa' and criterio_regra::jsonb ? 'triagem_m8_produto' for update;
  if not found then raise exception 'carteira 2 sem triagem_m8_produto: nada foi mudado'; end if;
  if v_t ? 'causa_desconhecida' then raise notice 'já configurada; nada a fazer'; return; end if;
  update public.carteiras set criterio_regra = jsonb_set(criterio_regra::jsonb, '{triagem_m8_produto}',
    to_jsonb((v_t || jsonb_build_object('causa_desconhecida', $cfg${
  "modo": "previa",
  "indicios_minimos": 1,
  "qualidade": {
    "termo": "forte",
    "municipio": "medio",
    "anm": "medio",
    "efeito": "fraco"
  },
  "consultar_processos_anm": true,
  "aceita_causa_nao_informada": true,
  "impactos": [
    "mortandade de peixes",
    "peixes mortos",
    "morte de peixes",
    "água turva",
    "água barrenta",
    "turbidez",
    "mancha na água",
    "mudança na cor da água",
    "lama no rio",
    "lama no córrego"
  ],
  "palavras_causa": [
    "causa",
    "causas",
    "origem",
    "origens",
    "fonte",
    "responsável",
    "responsáveis"
  ],
  "causas_conhecidas": [
    "esgoto",
    "vinhaça",
    "laticínio",
    "agrotóxico",
    "agrotóxicos",
    "herbicida",
    "frigorífico",
    "chorume",
    "causa foi identificada",
    "origem foi identificada",
    "causado por",
    "causada por",
    "provocado por",
    "provocada por"
  ],
  "modalidades_fora": [
    "transporte",
    "acidente rodoviário",
    "acidente ferroviário",
    "acidente em via pública"
  ],
  "efeitos_de_interesse": [
    "mortandade de peixes",
    "peixes mortos",
    "morte de peixes",
    "turbidez",
    "água barrenta",
    "água turva",
    "lama no rio",
    "lama no córrego"
  ],
  "termos_de_interesse": [
    "lama",
    "rejeito",
    "sedimento",
    "garimpo",
    "dragagem",
    "pedreira",
    "cava",
    "drenagem ácida",
    "metais pesados",
    "minério"
  ],
  "municipios_de_interesse": []
}$cfg$::jsonb))::text)) where id = v_id;
end $m$;
commit;
