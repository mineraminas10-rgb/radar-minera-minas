-- Autuação sem descrição do dano (20270137). Roda depois de 82_cinco_situacoes_testes.sql, no mesmo banco.
select t.chk('leitura: ' || w.txt, t.ler(w.doc, w.txt) = w.quer, t.ler(w.doc, w.txt)) from (values
  ('parecer_tecnico','Foi lavrado o Auto de Infração nº 735371/2026 e o empreendedor optou pelo pagamento da penalidade','autuacao_sem_dano'),
  ('parecer_tecnico','Auto de Infração nº 735371/2026, referente à intervenção ambiental objeto de regularização','autuacao_sem_dano'),
  ('parecer_tecnico','Auto de Infração por operar sem autorização','autuacao_sem_dano'),
  ('parecer_tecnico','Foi constatada a infração e lavrado o Auto de Infração nº 1/2026','autuacao_sem_dano'),
  ('parecer_tecnico','Na vistoria foi constatada a supressão irregular, sendo lavrado o Auto de Infração nº 211582/2019','constatado/ambiental'),
  ('parecer_tecnico','Foram constatadas intervenções posteriores, resultando na lavratura do Auto de Infração nº 734832/2026','constatado'),
  ('parecer_tecnico','Auto de Infração lavrado por supressão de 2 hectares sem autorização','constatado/ambiental'),
  ('parecer_tecnico','Foi encaminhado memorando à Coordenação de Fiscalização e Gestão de Denúncias, solicitando a quantificação do dano','sem_sinal'),
  ('oficio','Segundo as denúncias, o assoreamento atingiu a nascente','alegacao/ambiental'),
  ('parecer_tecnico','Auto de Infração lavrado diante do risco de contaminação do córrego','sinais_em_conflito/ambiental')) w(doc, txt, quer);
