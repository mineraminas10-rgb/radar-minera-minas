"""Processo do módulo M9A chamado pela rodada nos testes: main.run real, planilha da ANM inventada, banco temporário, sem rede."""
import argparse
import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.getcwd(), AQUI, os.path.join(os.getcwd(), "..", "comum")]
from banco import Banco  # noqa: E402
import cruzamento_geografico  # noqa: E402
import main as m  # noqa: E402

p = argparse.ArgumentParser()
for a in ("--ambiente", "--microdados", "--registro-download"):
    p.add_argument(a)
for a in ("--janela-dias", "--limite-ineditos", "--limite-casos", "--offset-casos"):
    p.add_argument(a, type=int)
a = p.parse_args()
cruzamento_geografico.cruzador_da_regua = lambda *_: None      # o mapa é serviço externo
r = m.run(os.environ["TESTE_MICRODADOS"], ambiente=a.ambiente, sb=Banco(), empresa_id=os.environ["RADAR_EMPRESA_ID"], carteira_id=os.environ["RADAR_CARTEIRA_ID"],
          janela_dias=a.janela_dias, limite_ineditos=a.limite_ineditos, limite_casos=a.limite_casos, offset_casos=a.offset_casos or 0,
          env={"SUPABASE_URL": "https://abc.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "sb_secret_teste"})
print({k: r["resumo"].get(k) for k in ("novos", "atualizados", "preservados", "erros", "falha")}, [x for x in r["resultados"] if "erro" in x])
sys.exit(1 if r["resumo"]["erros"] else 0)
