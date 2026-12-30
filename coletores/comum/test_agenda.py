"""Rondas, janela, intervalos e ordem; e o orquestrador usando a agenda com banco em memória. Sem rede."""
import copy
import json
import os
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import acesso
import agenda
import gerar_sementes_regras
import orquestrador
import regras_config
from banco_falso import Banco

AQUI = os.path.dirname(os.path.abspath(__file__))
EX = {"dias_semana": ["seg", "ter", "qua", "qui", "sex"]}


def em(texto):
    return datetime.fromisoformat(texto).replace(tzinfo=agenda.BRASILIA)


def feita(texto, status="concluída"):
    return {"inicio": em(texto).isoformat(), "status_final": status}


class TestDecidir(unittest.TestCase):
    def motivo(self, ex, agora, *feitas):
        return agenda.decidir({**EX, **ex}, em(agora), feitas).motivo

    def test_uma_vez_por_dia_sem_horarios(self):
        self.assertEqual(self.motivo({}, "2026-12-28T06:00"), "ronda_aberta")  # segunda-feira
        self.assertEqual(self.motivo({}, "2026-12-28T20:00", feita("2026-12-28T06:00")), "ronda_ja_feita")
        self.assertEqual(self.motivo({}, "2026-12-29T00:10", feita("2026-12-28T23:50")), "ronda_aberta")
        self.assertEqual(self.motivo({}, "2026-12-27T06:00"), "dia_sem_coleta")

    def test_duas_rondas(self):
        ex = {"horarios": ["09:00", "19:00"]}
        self.assertEqual(self.motivo(ex, "2026-12-28T08:59"), "antes_da_primeira_ronda")
        self.assertEqual(self.motivo(ex, "2026-12-28T12:00", feita("2026-12-28T09:05")), "ronda_ja_feita")
        self.assertEqual(self.motivo(ex, "2026-12-28T19:01", feita("2026-12-28T09:05")), "ronda_aberta")
        self.assertEqual(self.motivo({**ex, "intervalo_minimo_horas": 12}, "2026-12-28T19:01", feita("2026-12-28T09:05")), "intervalo_minimo")

    def test_janela_e_horario_em_utc(self):
        ex = {**EX, "janela": {"inicio": "08:00", "fim": "18:00"}}
        self.assertEqual(self.motivo(ex, "2026-12-28T07:00"), "fora_da_janela")
        utc = datetime.fromisoformat("2026-12-28T11:30:00+00:00")  # 08h30 em Brasília
        self.assertTrue(agenda.decidir(ex, utc, []).rodar)

    def test_falha_reabre_a_ronda_ate_o_limite(self):
        falhas = [feita(f"2026-12-28T06:0{i}", "falha") for i in range(3)]
        self.assertEqual(self.motivo({}, "2026-12-28T07:00", *falhas[:2]), "ronda_aberta")
        self.assertEqual(self.motivo({}, "2026-12-28T07:00", *falhas), "tentativas_esgotadas_nesta_ronda")

    def test_atraso_e_avisado_mesmo_fora_do_dia(self):
        d = agenda.decidir({**EX, "intervalo_maximo_horas": 48}, em("2026-12-27T06:00"), [feita("2026-12-23T06:00")])
        self.assertEqual((d.rodar, d.atrasada), (False, True))

    def test_configuracao_errada_e_recusada(self):
        for ruim in ({"horarios": ["9:00"]}, {"horarios": ["19:00", "09:00"]}, {"horarios": []}, {"janela": {"inicio": "20:00", "fim": "08:00"}},
                     {"prioridade": 0}, {"prioridade": True}, {"intervalo_minimo_horas": 10, "intervalo_maximo_horas": 5}):
            self.assertTrue(agenda.erros(ruim), ruim)
        self.assertTrue(agenda.erros({"horarios_reforco": ["13:00", "13:00"]}))
        self.assertEqual(agenda.erros({"horarios_reforco": ["13:00", "16:00"]}), [])
        self.assertEqual(agenda.erros({"horarios": ["09:00", "19:00"], "prioridade": 1, "janela": {"inicio": "08:00", "fim": "22:00"}}), [])


class TestOrquestradorComAgenda(unittest.TestCase):
    """Duas empresas, a mesma leitura, regras com filtros diferentes."""

    def setUp(self):
        with open(os.path.join(AQUI, "exemplos_regras", "empresa-exemplo.json"), encoding="utf-8") as f:
            base = gerar_sementes_regras.configuracao(json.load(f)["regras"][2])
        base["execucao"].pop("janela")
        base["captura"].pop("expandir")
        base["novidade"] = {"vigiar": ["situacao"]}
        base["evento"]["titulo"] = "Sessão {id}"
        self.base = base
        self.b = Banco(empresas=[], carteiras=[], sources=[], carteira_fontes=[], regras_evento=[])
        self.pedidos = 0
        self.itens = [{"id": 1, "inicio": "x", "situacao": "prevista"}]
        self.status = 200
        self.addCleanup(setattr, acesso.time, "sleep", acesso.time.sleep)
        acesso.time.sleep = lambda s: None

    def empresa(self, nome, *regras):
        self.b.tabelas["empresas"].append({"id": nome, "slug": nome, "ativa": True})
        self.b.tabelas["sources"].append({"id": "f-" + nome, "nome": "Fonte", "url_base": "https://dados.exemplo.gov.br/api", "ativa": True, "empresa_id": nome})
        for i, mudancas in enumerate(regras):
            c = f"c-{nome}-{i}"
            self.b.tabelas["carteiras"].append({"id": c, "nome": c, "ativa": True, "empresa_id": nome, "banda_a_min": 80, "banda_b_min": 60, "banda_c_min": 35})
            self.b.tabelas["carteira_fontes"].append({"carteira_id": c, "source_id": "f-" + nome, "finalidade": "ambos", "empresa_id": nome})
            cfg = copy.deepcopy(self.base)
            for k, v in mudancas.items():
                cfg[k] = {**cfg[k], **v} if isinstance(cfg.get(k), dict) else v
            self.b.tabelas["regras_evento"].append({"id": f"r-{nome}-{i}", "versao": 1, "nome": cfg["chave"], "tipo_evento": "sessao_exemplo", "config_json": cfg,
                                                    "carteira_id": c, "fonte_id": "f-" + nome, "ativo": True, "status_homologacao": "homologada"})

    def sessao(self):
        def pedir(url, **_):
            self.pedidos += 1
            corpo = json.dumps({"dados": self.itens}).encode()
            return SimpleNamespace(status_code=self.status, url=url, headers={"Content-Type": "application/json"}, content=corpo, request=None)
        return SimpleNamespace(get=pedir, post=pedir)

    def rodar(self, agora, **k):
        return orquestrador.rodar(self.b, date(2026, 12, 28), "piloto", None, sessao=self.sessao(), agora=em(agora), **k)

    def acertar_relogio(self, agora):
        for ex in self.b.linhas("execucoes"):  # a execução guarda o relógio real; o teste usa o relógio simulado
            ex.setdefault("simulado", agora)
            ex["inicio"] = em(ex["simulado"]).isoformat()

    def test_ronda_feita_nao_consulta_de_novo_e_a_seguinte_consulta(self):
        self.empresa("a", {})
        self.assertEqual([r["novos"] for r in self.rodar("2026-12-28T09:01")["resultados"]], [1])
        self.acertar_relogio("2026-12-28T09:01")
        r = self.rodar("2026-12-28T10:00")
        self.assertEqual((r["resultados"], self.pedidos, r["agenda"][0]["motivo"]), ([], 1, "ronda_ja_feita"))
        self.assertEqual(len(self.rodar("2026-12-28T10:00", forcar=True)["resultados"]), 1)
        self.acertar_relogio("2026-12-28T10:00")
        self.assertEqual(len(self.rodar("2026-12-28T19:00")["resultados"]), 1)

    def test_abaixo_da_meta_muda_a_ordem_e_nunca_abre_consulta(self):
        self.empresa("a", {"temas": []}, {"chave": "outra", "temas": [], "captura": {"parametros": {"q": "2"}}})
        self.b.funcoes["carteira_indicadores"] = lambda p_carteira: {
            "alertas": [{"tipo": "estoque_abaixo_da_meta"}] if p_carteira == "c-a-1" else []}
        r = self.rodar("2026-12-28T09:01")
        self.assertEqual([x["regra"].split("/")[1] for x in r["resultados"]], ["c-a-1", "c-a-0"])
        self.acertar_relogio("2026-12-28T09:01")
        self.assertEqual(self.rodar("2026-12-28T11:00")["resultados"], [])
        self.assertEqual(self.pedidos, 2)

    def pouca(self, **por_carteira):
        self.b.funcoes["carteira_indicadores"] = lambda p_carteira: {"alertas": []}
        self.b.funcoes["carteira_estoque_elegivel"] = lambda p_carteira: {"buscar_mais": [{"chave": c} for c in por_carteira.get(p_carteira.replace("-", "_"), [])]}

    def test_tema_com_pouca_cobertura_desempata_mas_nao_passa_a_prioridade(self):
        self.empresa("a", {"temas": ["cheio"]}, {"chave": "outra", "temas": ["vazio"], "captura": {"parametros": {"q": "2"}}},
                     {"chave": "terceira", "temas": ["urgente"], "captura": {"parametros": {"q": "3"}}})
        self.b.tabelas["carteira_temas"] = [{"id": str(i), "carteira_id": f"c-a-{i}", "chave": k, "prioridade": p, "situacao": "ativo"}
                                            for i, (k, p) in enumerate((("cheio", 3), ("vazio", 3), ("urgente", 1)))]
        self.pouca(c_a_1=["vazio"])
        self.assertEqual([x["regra"].split("/")[1] for x in self.rodar("2026-12-28T09:01")["resultados"]], ["c-a-2", "c-a-1", "c-a-0"])

    def test_ronda_de_reforco_so_abre_com_pouca_cobertura_e_so_na_regra_que_pediu(self):
        reforco = {"temas": ["assunto"], "execucao": {"horarios": ["09:00"], "horarios_reforco": ["13:00"]}}
        self.empresa("a", reforco, {"chave": "sem-reforco", "temas": ["assunto"], "execucao": {"horarios": ["09:00"]}, "captura": {"parametros": {"q": "2"}}})
        self.pouca()
        self.rodar("2026-12-28T09:01")
        self.acertar_relogio("2026-12-28T09:01")
        self.assertEqual(self.rodar("2026-12-28T13:05")["resultados"], [])
        self.pouca(c_a_0=["assunto"], c_a_1=["assunto"])
        r = self.rodar("2026-12-28T13:05")
        self.assertEqual([(x["regra"].split("/")[1], x["novos"]) for x in r["resultados"]], [("c-a-0", 0)])  # mesmos critérios: nada repetido
        self.assertTrue(all(d["tema_com_pouca_cobertura"] for d in r["agenda"]))
        self.acertar_relogio("2026-12-28T13:05")
        self.assertEqual(self.rodar("2026-12-28T15:00")["resultados"], [])

    def test_tema_prioritario_vem_antes(self):
        self.empresa("a", {"temas": ["comum"]}, {"chave": "outra", "temas": ["urgente"], "captura": {"parametros": {"q": "2"}}})
        self.b.tabelas["carteira_temas"] = [{"id": "1", "carteira_id": "c-a-0", "chave": "comum", "prioridade": 4, "situacao": "ativo"},
                                            {"id": "2", "carteira_id": "c-a-1", "chave": "urgente", "prioridade": 1, "situacao": "ativo"}]
        self.assertEqual([x["regra"].split("/")[1] for x in self.rodar("2026-12-28T09:01")["resultados"]], ["c-a-1", "c-a-0"])

    def test_uma_leitura_para_duas_empresas_com_filtros_diferentes(self):
        self.itens = [{"id": 1, "situacao": "prevista"}, {"id": 2, "situacao": "cancelada"}]
        self.empresa("a", {})
        self.empresa("b", {"chave": "so-canceladas", "filtros": {"incluir": [{"campo": "situacao", "igual": ["cancelada"]}]}})
        r = self.rodar("2026-12-28T09:01")
        self.assertEqual((self.pedidos, [x["novos"] for x in r["resultados"]]), (1, [2, 1]))
        self.assertEqual(sorted((e["empresa_id"], e["carteira_id"], e["regra_evento_id"]) for e in self.b.linhas("events")),
                         [("a", "c-a-0", "r-a-0")] * 2 + [("b", "c-b-0", "r-b-0")])

    def test_falha_de_uma_fonte_nao_impede_a_outra(self):
        self.empresa("a", {}, {"chave": "outra", "captura": {"parametros": {"q": "2"}}})
        def pedir(url, params=None, **_):
            ok = (params or {}).get("q") == "2"
            return SimpleNamespace(status_code=200 if ok else 403, url=url, headers={"Content-Type": "application/json"},
                                   content=json.dumps({"dados": self.itens}).encode(), request=None)
        r = orquestrador.rodar(self.b, date(2026, 12, 28), "piloto", None, sessao=SimpleNamespace(get=pedir), agora=em("2026-12-28T09:01"))
        self.assertEqual(sorted(x["status"] for x in r["resultados"]), ["concluída", "falha"])

    def test_modulos_com_filtros_diferentes_vao_para_a_mesma_maquina(self):
        def modulo(chave, pasta):
            carta = regras_config.carta_base("pautas-copam")
            m = copy.deepcopy(carta["modulos"])
            m["M7"]["evento"]["prefixo_id"] = pasta
            return regras_config.Regra(chave, 1, chave, "pauta_copam_cmi", {"schema": "radar-regra/1", "chave": chave, "adaptador": "M7", "execucao": {"dias_semana": ["seg"], "timeout_minutos": 20}, "modulos": m},
                                       {"id": "a", "slug": "a"}, {"id": "c", "nome": "c"}, {"id": "f", "nome": "Copam"})
        c = regras_config.Conjunto(regras=[modulo("um", "a-"), modulo("dois", "b-")])
        grupos = regras_config.agrupar(c.regras)
        self.assertEqual((len(grupos), len({g.leitura for g in grupos})), (2, 1))
        capturas = orquestrador.plano(c)["capturas"]
        self.assertEqual((len(capturas), len(capturas[0]["regras"]), capturas[0]["timeout_minutos"]), (1, 2, 40))
        self.assertEqual(len(orquestrador.filtrar(c, grupos, capturas[0]["captura"], None)), 2)


if __name__ == "__main__":
    unittest.main()
