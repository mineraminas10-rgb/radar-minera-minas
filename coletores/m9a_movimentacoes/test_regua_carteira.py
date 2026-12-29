"""Homologação da régua da carteira: rodada completa do M9A pela regra cadastrada, sem rede, sem banco e sem IA.

A regra sai da semente (cartas/regras), vira carta como o orquestrador faz, e o módulo roda com ela em um dump sintético
do SCM e com o recorte real do mapa em comum/exemplos_mapa.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date

AQUI = os.path.dirname(os.path.abspath(__file__))
COMUM = os.path.join(AQUI, "..", "comum")
sys.path.insert(0, COMUM)
SEMENTES = os.path.join(AQUI, "..", "..", "cartas", "regras")
CASOS = {   # processo: (titular, substância, municípios, texto do ato)
    "830.685/1979": ("VALE S.A.", "AREIA", ["Ouro Preto"], "alvará de pesquisa"),                       # dentro do parque
    "008.337/1960": ("VALE S.A.", "AREIA", ["Itabira"], "alvará de pesquisa"),                          # só o porte
    "830.001/2026": ("VALE S.A.", "AREIA", ["Mariana"], "constatada supressão de vegetação nativa"),      # impacto no texto
    "830.002/2026": ("VALE S.A.", "MINÉRIO DE FERRO", ["Itabira"], "alvará de pesquisa"),               # estratégica
    "830.003/2026": ("Areal Pequeno Ltda", "AREIA", ["Itabira"], "constatada supressão de vegetação"),    # empresa pequena
    "830.005/2026": ("VALE S.A.", "AREIA", ["Nova Lima"], "alvará de pesquisa"),                        # impacto em outro documento
    "830.004/2026": ("VALE S.A.", "MINÉRIO DE FERRO", ["Santos"], "alvará de pesquisa"),                # fora do território
}


TIPOS = {"1": "AUT PESQ/ALVARÁ DE PESQUISA 03 ANOS PUBL", "2130": "CONC LAV/SUSPENSÃO JUDICIAL DA PORTARIA DE LAVRA PUBL"}
PADRAO = "Suspende os efeitos da Portaria de Lavra, com paralisação das atividades, por decisão judicial."
SUSPENSOES = {   # mesmo formato, com o código 2130
    "001.001/1950": ("VALE S.A.", "MINÉRIO DE FERRO", ["Itabira", "Mariana"], PADRAO),                                          # causa desconhecida
    "001.002/1950": ("VALE S.A.", "MINÉRIO DE FERRO", ["Itabira"], PADRAO + " Motivo: vício formal na documentação."),       # administrativa
    "001.003/1950": ("Areal Pequeno Ltda", "AREIA", ["Itabira"], PADRAO + " Constatada contaminação do solo."),               # impacto comprovado
    "001.004/1950": ("Mineração Miúda Ltda", "AREIA", ["Itabira"], PADRAO + " Há risco de contaminação do solo."),              # potencial
}


def dump(d, casos=None, codigo="1"):
    CASOS = casos or globals()["CASOS"]
    from test_ingestao_blocos import escrever
    p, m = list(CASOS), {"Ouro Preto": ("1", "MG"), "Itabira": ("2", "MG"), "Mariana": ("4", "MG"), "Nova Lima": ("5", "MG"), "Santos": ("3", "SP")}
    subs, pes = sorted({c[1] for c in CASOS.values()}), sorted({c[0] for c in CASOS.values()})
    escrever(d, "Evento.txt", [list(x) for x in TIPOS.items()])
    escrever(d, "Processo.txt", [[x, "1", "2020", "1", "n", "1", "1", "1", "1", "2020-01-01", "2020-01-01", "12,5"] for x in p])
    escrever(d, "Municipio.txt", [[i, n, uf] for n, (i, uf) in m.items()])
    escrever(d, "ProcessoMunicipio.txt", [[x, m[n][0]] for x in p for n in CASOS[x][2]])
    escrever(d, "Substancia.txt", [[str(i), s] for i, s in enumerate(subs)])
    escrever(d, "ProcessoSubstancia.txt", [[x, str(subs.index(CASOS[x][1])), "1", "", "2020-01-01", ""] for x in p])
    escrever(d, "Pessoa.txt", [[str(i), "11111111000111", "J", s] for i, s in enumerate(pes)])
    escrever(d, "ProcessoPessoa.txt", [[x, str(pes.index(CASOS[x][0])), "1", "", "", "", "2020-01-01", ""] for x in p])
    escrever(d, "ProcessoEvento.txt", [[x, codigo, "2026-12-01", CASOS[x][3], ""] for x in p])


def _dentro():
    """Roda no processo filho, com o ambiente que o orquestrador monta para a regra."""
    import main as m
    import db_writer
    from exemplos_mapa import Mapa
    from test_main_run import ENV_OK, SB
    mapa, gravados, scores = Mapa(), {}, {}

    class Acessador:
        def __init__(self, *a, **k): pass

        def get(self, url, params, metodo_acesso=None): return type("R", (), {"corpo": mapa(url, params)})()
    m.acesso.Acessador = Acessador
    existentes = json.loads(os.environ["TESTE_EXISTENTES"])
    db_writer.listar_versoes_criticidade_m9a = lambda sb, empresa_id, pagina=1000: existentes
    db_writer.listar_eventos_por_processo = lambda sb, empresa_id, pagina=1000: {}
    db_writer.listar_ids_evento_m9a = lambda sb, empresa_id, pagina=1000: set(existentes)
    db_writer.buscar_fonte = lambda sb, **k: {"id": "SRC", "empresa_id": "EMP", "carteira_id": "CART"}
    db_writer.criar_execucao = lambda *a, **k: "EXEC"
    db_writer.finalizar_execucao = db_writer.registrar_log_coleta = lambda *a, **k: None
    # critérios descritivos, como os da carteira 3 em produção: não podem arquivar tudo
    config = {"nome": "3 · Direitos e regulação", "bandas": {"A": 80.0, "B": 60.0, "C": 35.0}, "pesos": [],
              "criterios": {"triagem_inicial": "tema_fonte_e_tipo_documental", "exigir_fato_novo": True}}
    m.carteira_config.carregar = lambda sb, **k: config
    for nome in ("gravar_evidencias_caso", "gravar_timeline", "gravar_score", "buscar_antecedentes_m9a", "gravar_checklist_editorial",
                 "gravar_job_enriquecimento", "upsert_m9a_estado", "buscar_regra_evento", "gravar_ato_na_timeline", "gravar_eventos_relacionados"):
        setattr(db_writer, nome, lambda *a, **k: [])
    m.novidades.vincular_mesmo_processo = lambda *a, **k: []
    ids = {}

    def upsert(sb, id_evento, campos, *a, **k):
        ids.setdefault(id_evento, campos.get("processo"))
        gravados.setdefault(ids[id_evento], []).append(campos.get("status_editorial"))
        return id_evento, True
    db_writer.upsert_caso_editorial = upsert
    m.criticidade_db.gravar_criticidade = lambda sb, ev, res, **k: scores.__setitem__(ids[ev], [res.versao_regra, res.nivel, res.pontuacao]) or "gravado"
    # outro documento do mesmo processo (uma pauta do Copam, por exemplo) descreve o impacto que o ato não traz
    m.documentos_processo.trechos = lambda sb, emp, processo, tipos: ([{"texto": "houve contaminação do solo", "origem": "pauta Copam", "url": "u"}]
                                                                      if processo == "830.005/2026" else [])
    m.novidades.evento_existente = lambda sb, emp, id_evento: {"id": id_evento, "id_evento": id_evento} if id_evento in existentes else None
    m._acrescentar_novidades = lambda *a, **k: []
    with tempfile.TemporaryDirectory() as d:
        dump(d, *((SUSPENSOES, "2130") if os.environ.get("TESTE_SUSPENSOES") else ()))
        r = m.run(d, sb=SB(), env=ENV_OK, tamanho_bloco=3, hoje=date(2026, 12, 28), recalcular_pendentes=False,
                  **json.loads(os.environ.get("TESTE_LOTE") or "{}"))
    print("ERROS", [x["erro"] for x in r["resultados"] if "erro" in x])
    print("RESULTADO " + json.dumps({"scores": scores, "arquivados": sorted(p for p, s in gravados.items() if "arquivado" in s),
                                     "ids": {p: i for i, p in ids.items()}, "pedidos": mapa.pedidos,
                                     "resumo": {k: r["resumo"][k] for k in ("versao_regra_criticidade", "situacoes_de_relevancia", "cruzamento_geografico",
                                                                             "casos_na_regua_do_acervo", "chamadas_ia", "erros", "avaliados_por_contexto", "novos", "lote", "criterios_da_carteira_para_triagem_humana")}}))


class TestReguaDaCarteira(unittest.TestCase):
    def rodar(self, existentes=None, lote=None, semente="minera-minas-20261228-regua.json", suspensoes=False):
        import gerar_sementes_regras
        import regras_config

        def ler(nome):
            with open(os.path.join(SEMENTES, nome), encoding="utf-8") as f:
                return json.load(f)["regras"]
        def regra(r):
            return regras_config.Regra(id=f"R-{r['chave']}", versao=r.get("versao", 1), nome=r["nome"], tipo_evento=r["tipo_evento"],
                                       config=gerar_sementes_regras.configuracao(r), empresa={"id": "EMP"}, fonte={}, carteira={"id": "CART"})
        m9a = regra(next(r for r in ler(semente) if r["adaptador"] == "M9A"))
        filtro = regra(next(r for r in ler("minera-minas.json") if r["chave"] == "descoberta-p1-p12"))
        with tempfile.TemporaryDirectory() as cartas:
            regras_config.materializar(m9a, [m9a, filtro], cartas)
            env = {**os.environ, "RADAR_CARTAS_DIR": cartas, "RADAR_REGRA_ID": m9a.id, "RADAR_REGRA_VERSAO": str(m9a.versao), "TESTE_SUSPENSOES": "1" if suspensoes else "",
                   "RADAR_PRESERVAR_EXISTENTES": "1", "TESTE_EXISTENTES": json.dumps(existentes or {}),
                   "TESTE_LOTE": json.dumps(lote or {})}
            r = subprocess.run([sys.executable, "-c", "import test_regua_carteira as t; t._dentro()"], cwd=AQUI, env=env,
                               capture_output=True, text=True, timeout=120)
        linhas = [l for l in r.stdout.splitlines() if l.startswith("RESULTADO ")]
        self.assertTrue(linhas, r.stdout[-1500:] + r.stderr[-1500:])
        return json.loads(linhas[0][len("RESULTADO "):])

    def test_caso_novo_recebe_a_regua_da_carteira(self):
        r = self.rodar()
        self.assertEqual(r["scores"], {
            "830.001/2026": ["CRIT-V2.0", "ALTA", 85.0], "830.005/2026": ["CRIT-V2.0", "ALTA", 85.0], "830.685/1979": ["CRIT-V2.0", "MEDIA", 75.0], "830.002/2026": ["CRIT-V2.0", "MEDIA", 70.0],
            "008.337/1960": ["CRIT-V2.0", "BAIXA", 45.0], "830.003/2026": ["CRIT-V2.0", "BAIXA", 25.0]})
        self.assertEqual(r["arquivados"], ["008.337/1960", "830.003/2026"])
        self.assertEqual(r["resumo"]["criterios_da_carteira_para_triagem_humana"], ["exigir_fato_novo", "triagem_inicial"])
        self.assertEqual((r["resumo"]["chamadas_ia"], r["resumo"]["erros"]), (0, 0))
        self.assertNotIn("DSProcesso = '830.003/2026'", r["pedidos"])       # empresa pequena não gasta consulta

    def test_evento_existente_fica_intacto(self):
        ids = self.rodar()["ids"]
        r = self.rodar({ids["830.685/1979"]: "CRIT-V1.3", ids["830.002/2026"]: "CRIT-V2.0"})
        self.assertNotIn("830.685/1979", r["scores"])
        self.assertNotIn("830.002/2026", r["scores"])
        self.assertEqual((r["resumo"]["casos_na_regua_do_acervo"], r["resumo"]["novos"], r["resumo"]["erros"]), (1, 4, 0))
        self.assertFalse([p for p in r["pedidos"] if "830.685" in p or "830.002" in p])

    NOVA = {"semente": "minera-minas-20261229-anm-contexto.json", "suspensoes": True}

    def test_suspensao_judicial_entra_pela_consequencia_e_nao_pelo_ato_ou_porte(self):
        r = self.rodar(**self.NOVA)
        self.assertEqual(r["scores"], {
            "001.001/1950": ["CRIT-V3.0", "ROTINA", 0.0], "001.002/1950": ["CRIT-V3.0", "ROTINA", 0.0],
            "001.003/1950": ["CRIT-V3.0", "ALTA", 65.0], "001.004/1950": ["CRIT-V3.0", "NAO_AVALIAVEL", 0.0]})
        self.assertEqual(r["arquivados"], ["001.001/1950", "001.002/1950"])        # o indício fica em apuração, sem ponto
        self.assertEqual(r["resumo"]["avaliados_por_contexto"], {"indeterminado": 1, "sem_consequencia": 1, "comprovado": 1, "a_apurar": 1})
        self.assertEqual((r["resumo"]["chamadas_ia"], r["resumo"]["erros"]), (0, 0))
        # o indício não perde a vaga para ato de rotina quando o lote é curto
        self.assertEqual(sorted(self.rodar(lote={"limite_casos": 2}, **self.NOVA)["scores"]), ["001.003/1950", "001.004/1950"])

    def test_na_v3_1_nenhum_ato_entra_na_fila_pela_nota_do_modulo(self):
        """RAD-075: só impacto comprovado pontua; indício entra com zero; o resto é arquivado com o motivo."""
        r = self.rodar(semente="minera-minas-20261229-impacto-comprovado.json")
        self.assertEqual(r["scores"], {
            "830.001/2026": ["CRIT-V3.1", "ALTA", 75.0], "830.003/2026": ["CRIT-V3.1", "ALTA", 65.0],
            "830.005/2026": ["CRIT-V3.1", "NAO_AVALIAVEL", 0.0], "830.685/1979": ["CRIT-V3.1", "NAO_AVALIAVEL", 0.0],
            "830.002/2026": ["CRIT-V3.1", "ROTINA", 0.0], "008.337/1960": ["CRIT-V3.1", "ROTINA", 0.0]})
        self.assertEqual(r["arquivados"], ["008.337/1960", "830.002/2026"])
        self.assertEqual((r["resumo"]["chamadas_ia"], r["resumo"]["erros"]), (0, 0))

    def test_suspensao_que_ja_esta_no_banco_nao_muda(self):
        ids = self.rodar(**self.NOVA)["ids"]
        r = self.rodar({ids["001.001/1950"]: "CRIT-V2.0", ids["001.003/1950"]: "CRIT-V1.4"}, **self.NOVA)
        self.assertEqual(sorted(r["scores"]), ["001.002/1950", "001.004/1950"])

    def test_os_outros_atos_seguem_iguais_na_versao_nova(self):
        antes, depois = self.rodar(), self.rodar(semente=self.NOVA["semente"])
        self.assertEqual({p: v[1:] for p, v in antes["scores"].items()}, {p: v[1:] for p, v in depois["scores"].items()})
        self.assertEqual(antes["arquivados"], depois["arquivados"])

    def test_limite_conta_so_o_que_ainda_nao_esta_no_banco(self):
        """28/12/2026: os mesmos 100 casos de maior nota ocupavam o lote e nenhum ato novo entrava."""
        r = self.rodar(lote={"limite_casos": 2})
        ids, primeiros = r["ids"], sorted(r["scores"])
        self.assertEqual(len(primeiros), 2)
        existentes = {i: "CRIT-V2.0" for i in ids.values()}
        parado = self.rodar(existentes, {"limite_casos": 2})
        self.assertEqual((parado["scores"], parado["resumo"]["novos"]), ({}, 0))
        r = self.rodar(existentes, {"limite_casos": 2, "limite_ineditos": 2})
        self.assertEqual((len(r["scores"]), r["resumo"]["novos"]), (2, 2))
        self.assertFalse(set(primeiros) & set(r["scores"]))
        self.assertEqual({k: r["resumo"]["lote"][k] for k in ("ja_no_banco", "ineditos", "selecionados")}, {"ja_no_banco": 2, "ineditos": 4, "selecionados": 4})


if __name__ == "__main__":
    unittest.main()
