"""Gera o SQL com as duas regras (rascunho) e o ajuste que o motor do coletor dá a cada par classe/atividade. Sem rede e sem banco."""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "coletores" / "comum"))
import motor_regras  # noqa: E402

IDS = {"licencas-mineracao-semad": "3bc3debb-3fb2-5ea9-a198-255acb0dcd28", "audiencias-mineracao-semad": "d1bbcf6e-1fcf-5d59-a396-6bb42f9ae8ba"}
CLASSES = ["classe 2", "Classe  3", "classe 4", "CLASSE 5", "classe 6", "", None]
ATIVIDADES = ["A-05-04-5", "A-02-03-8 Lavra a céu aberto - Minerio de Ferro", "Extração de MINÉRIO DE  FERRO", "A-03-01-8 Extração de areia e cascalho",
              "Lavra subterrânea de ouro", "A-02-07-0 minerais não metálicos", "A-05-01-0 / A-05-04-7", "Lítio e terras raras", "tesouro", None]


def q(v):
    return "null" if v is None else "'" + str(v).replace("'", "''") + "'"


print("insert into public.sources (id, nome, url_base, empresa_id) values ('af000000-0000-0000-0000-0000000000f1', 'Semad de teste', 'https://sistemas.meioambiente.mg.gov.br', '4a8f5089-7662-4b38-a07b-907b76428a88');")
print("insert into public.carteira_fontes (carteira_id, source_id, empresa_id) values ('3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'af000000-0000-0000-0000-0000000000f1', '4a8f5089-7662-4b38-a07b-907b76428a88');")
regras = {}
for r in json.loads((RAIZ / "cartas/regras/minera-minas-20270110-impacto.json").read_text())["regras"]:
    c = r.get("config") or r.get("config_json") or r
    if c.get("chave") in IDS:
        regras[c["chave"]] = c
assert set(regras) == set(IDS)
for chave, c in regras.items():
    print("insert into public.regras_evento (id, nome, carteira_id, fonte_id, tipo_evento, versao, ativo, status_homologacao, config_json) "
          f"select '{IDS[chave]}', '{chave}', '3e5f6f8a-6a73-4404-8188-aaf21331b5aa', 'af000000-0000-0000-0000-0000000000f1', "
          f"'{chave}', 2, false, 'rascunho', {q(json.dumps(c, ensure_ascii=False))}::jsonb;")
print("create table t.paridade (regra uuid, classe text, atividade text, esperado numeric);")
for chave, c in regras.items():
    p = c["pontuacao"]
    for cl in CLASSES:
        for at in ATIVIDADES:
            s = sum(g["pontos"] for g in p["gatilhos"] + p["redutores"] if motor_regras.atende(g["quando"], {"classe": cl, "atividade": at}))
            print(f"insert into t.paridade values ('{IDS[chave]}', {q(cl)}, {q(at)}, {min(p['impacto']['ajuste_maximo'], s)});")
