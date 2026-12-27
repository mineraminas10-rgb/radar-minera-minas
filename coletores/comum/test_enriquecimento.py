"""Dossiê de enriquecimento: contas com memória, estados das trilhas, versões e isolamento entre empresas."""
import json
import unittest
from datetime import date

import enriquecimento as en
from banco_falso import Banco

EMP, OUTRA, CART = "emp", "outra", "cart"


def regra(chave, **cfg):
    return {"id": "r-" + chave, "versao": 1, "carteira_id": CART, "config_json": {"chave": chave, **cfg}}


def evento(id_, **c):
    return {"id": id_, "id_evento": "ev-" + id_, "empresa_id": EMP, "status_editorial": "em_apuracao", "titulo_fato": "T " + id_, "data_evento": "2022-03-01",
            "url_oficial": "https://x.gov.br/" + id_, "tipo_evento": "contrato", "created_at": "2026-12-27T10:00:00+00:00", **c}


def prova(id_, ev, campo, trecho, hora="10"):
    return {"id": id_, "event_id": ev, "empresa_id": EMP, "campo_sustentado": campo, "trecho_literal": trecho, "tipo_afirmacao": "fato",
            "hash_evidencia": "h" + id_, "created_at": f"2026-12-27T{hora}:00:00+00:00"}


def vigiados(id_, ev, hora, **c):
    return prova(id_, ev, en.CAMPO_VIGIADO, json.dumps(c), hora)


class TestEnriquecimento(unittest.TestCase):
    def banco(self, **extra):
        t = {"empresas": [{"id": EMP, "slug": "e"}], "carteiras": [{"id": CART, "empresa_id": EMP}], "events": [evento("1", cnpj="11", municipio="Araxá")],
             "evidencias": [prova("p1", "1", "registro_da_fonte", "contrato assinado")], "timeline_processual": [], "documentos": [], "dossies_enriquecimento": [],
             "regras_evento": [regra("contratos")], "execucoes": []}
        t.update(extra)
        return Banco(**t)

    def montar(self, sb, trilhas, **kw):
        return en.montar(sb, sb.linhas("events")[0], {"familias": ["G01"], "trilhas": trilhas}, sb.linhas("regras_evento"), **kw)

    def test_460_dias_entre_atos(self):
        c = en.cronologia(evento("1"), [{"data_marco": "2023-06-04", "tipo_marco": "assinatura", "evidencia_id": "p"}])
        self.assertEqual([(x["valor"], [e["data"] for e in x["entradas"]]) for x in c], [(460, ["2022-03-01", "2023-06-04"])])
        self.assertIn("não prova demora", c[0]["limite"])
        self.assertEqual(en.cronologia(evento("1"), []), [])

    def test_mudanca_com_conta_e_campo_novo_ignorado(self):
        m = en.mudancas([vigiados("a", "1", "10", valor="1.000,00", ano="2025"), vigiados("b", "1", "11", valor="1.250,00", ano="2026", novo="x")])
        self.assertEqual([(x["campo"], x.get("valor"), x.get("percentual")) for x in m], [("ano", None, None), ("valor", 250.0, 25.0)])

    def test_estados_do_cruzamento(self):
        t = {"chave": "c", "pergunta": "?", "etapa": "fontes_complementares", "regras": ["contratos"], "por": "cnpj"}
        estado = lambda sb, **k: self.montar(sb, [{**t, **k}])["trilhas"][0]["estado"]     # noqa: E731
        exec_ = lambda s: [{"id": "x", "empresa_id": EMP, "carteira_id": CART, "id_execucao": "REGRA-contratos-v1-1", "status_final": s, "inicio": "2026-12-27"}]  # noqa: E731
        outro = evento("2", cnpj="11", municipio="Araxá", regra_evento_id="r-contratos")
        self.assertEqual(estado(self.banco()), "pendente")                                       # regra nunca coletada não é "sem achado"
        self.assertEqual(estado(self.banco(execucoes=exec_("falha"))), "fonte_indisponivel")
        self.assertEqual(estado(self.banco(execucoes=exec_("concluída"))), "busca_sem_achado")
        self.assertEqual(estado(self.banco(), por="processo"), "nao_aplicavel")
        com = self.banco(events=[evento("1", cnpj="11", municipio="Araxá"), outro])
        self.assertEqual(estado(com), "achado_comprovado")
        self.assertEqual(estado(com, por="municipio"), "vinculo_incerto")
        legado = self.banco(events=[evento("1", cnpj="11"), evento("2", cnpj="11", modulo="M9A_anm_movimentacoes"), evento("3", cnpj="11", modulo="M8_acidentes_ambientais")],
                            regras_evento=[regra("contratos", adaptador="M9A")])
        self.assertEqual([x["id_evento"] for x in self.montar(legado, [t])["trilhas"][0]["resultado"]], ["ev-2"])   # acervo anterior às regras
        alheio = self.banco(events=[evento("1", cnpj="11"), {**outro, "empresa_id": OUTRA}], execucoes=exec_("concluída"))
        self.assertEqual(estado(alheio), "busca_sem_achado")                                     # evento de outra empresa nunca aparece

    def test_lacuna_visivel_e_factual_segue(self):
        d = self.montar(self.banco(), [{"chave": "diario", "pergunta": "Quem fiscaliza?", "etapa": "fontes_complementares", "fonte": "Diário do Município"}])
        self.assertEqual([(x["trilha"], x["estado"]) for x in d["lacunas"]], [("diario", "pendente")])
        self.assertTrue(d["factual_pode_seguir"])
        sem_prova = self.montar(self.banco(evidencias=[]), en.PADRAO)
        self.assertFalse(sem_prova["factual_pode_seguir"])

    def test_versoes_respostas_e_descartes_permanecem(self):
        sb = self.banco()
        trilhas = [{"chave": "diario", "pergunta": "Quem fiscaliza?", "etapa": "fontes_complementares", "fonte": "Diário"}, en.PADRAO[1]]
        ev = sb.linhas("events")[0]

        def passo(**kw):
            a = en.ultimo(sb, "1")
            return en.gravar(sb, ev, "fontes_complementares", self.montar(sb, trilhas, anterior=a and a["conteudo"], **kw), a)
        self.assertEqual(passo(), 1)
        self.assertIsNone(passo())                                                                # nada mudou, nada grava
        with self.assertRaises(ValueError):
            passo(respostas={"diario": {"estado": "achado_comprovado", "resultado": "Fulano"}})   # sem endereço da prova
        self.assertEqual(passo(respostas={"diario": {"estado": "achado_comprovado", "resultado": "Fulano", "url": "https://x"}},
                               descartes=[{"texto": "homônimo", "motivo": "CPF diferente"}]), 2)
        self.assertIsNone(passo())
        sb.tabelas["evidencias"] += [vigiados("a", "1", "11", s="x"), vigiados("b", "1", "12", s="y")]
        self.assertEqual(passo(), 3)                                                              # prova tardia reabre o MESMO dossiê
        d = en.ultimo(sb, "1")["conteudo"]
        self.assertEqual((d["trilhas"][0]["resultado"], d["descartes"][0]["texto"], d["trilhas"][1]["estado"]), ("Fulano", "homônimo", "achado_comprovado"))
        self.assertEqual(sb.alteradas, [])

    def test_so_eventos_recentes_e_simulacao_nao_grava(self):
        velho = evento("velho", created_at="2026-10-01T00:00:00+00:00")
        fora = evento("fora", status_editorial="descartado")
        sb = self.banco(events=[evento("1"), velho, fora])
        r = en.rodar(sb, {"id": EMP, "slug": "e"}, date(2026, 12, 26))
        self.assertEqual(([d["id_evento"] for d in r["dossies"]], r["erros"], sb.linhas("dossies_enriquecimento")), (["ev-1"], [], []))
        en.rodar(sb, {"id": EMP, "slug": "e"}, date(2026, 12, 26), valendo=True)
        self.assertEqual({t for t, _ in sb.gravadas}, {"dossies_enriquecimento"})

    def test_validacao(self):
        boa = {"familias": ["G01"], "trilhas": en.PADRAO}
        self.assertEqual(en.erros(boa), [])
        for ruim in ({"x": 1}, {"trilhas": [{"chave": "a", "pergunta": "?", "etapa": "reanalise"}]},
                     {"trilhas": [{"chave": "a", "pergunta": "?", "etapa": "reanalise", "regras": ["r"]}]}, {"trilhas": [en.PADRAO[0]] * 2}):
            self.assertTrue(en.erros(ruim), ruim)
        self.assertTrue(en.erros_do_dossie({"schema": en.SCHEMA, "fatos_confirmados": [{"texto": "x"}], "calculos": [{"tipo": "y"}],
                                            "hipoteses": [{"texto": "z"}], "descartes": [{"texto": "w"}]}).__len__() == 4)


if __name__ == "__main__":
    unittest.main()
