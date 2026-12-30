"""Casos sintéticos sem rede, serviços, IA, coletores ou registros reais."""
import copy
import json
import sys
import unittest

import motor_regras
import reavaliacao_pos_ia as p
from test_impacto import regra
from test_motor_regras import ITEM, HOJE


def fixture():
    cfg = copy.deepcopy(regra())
    campos = {**ITEM, "objeto": "A lama contaminou o rio", "valor": "10"}
    u = lambda i: "00000000-0000-0000-0000-" + str(i).zfill(12)
    e = dict(id=u(5), empresa_id=u(1), carteira_id=u(2), fonte_id=u(4), id_evento=motor_regras.id_evento(cfg, campos),
             regra_evento_id=u(3), regra_evento_versao=1, status_editorial="em_apuracao", modulo="generico")
    r = dict(id=u(3), carteira_id=u(2), fonte_id=u(4), versao=1, chave="teste", config_json=cfg, ativo=True,status_homologacao="homologada")
    c = dict(id=u(2), empresa_id=u(1), ativa=True,banda_a_min=80,banda_b_min=60,banda_c_min=40)
    f = dict(id=u(4), empresa_id=u(1), ativa=True, pode_comprovar=True,url_base="https://oficial.example/atos")
    s = dict(id=u(6), score_bruto=0, score_normalizado=0, versao_score="REGRA-teste-v1", prioridade="D",estagio="preliminar",
             regra_evento_id=u(3),regra_evento_versao=1, componentes={"provisoria":True})
    q = dict(empresa_id=u(1),carteira_id=u(2),regra_evento_id=u(3),regra_evento_versao=1,
             configuracao_regra=copy.deepcopy(cfg),bandas={"A":80,"B":60,"C":40},score_anterior_id=u(6),
             resposta_texto={"score":100,"impacto":"irrelevante"})  # deve ser ignorada
    d = dict(id=u(7),empresa_id=u(1),url="https://oficial.example/ato",hash_documento="hash1",status="processado",superseded=False)
    v = dict(id=u(8),event_id=u(5),empresa_id=u(1),documento_id=u(7),campo_sustentado=p.CAMPO_PROVA,
             tipo_afirmacao="fato",metodo_extracao="regra:json-listagem",superseded=False,
             trecho_literal=json.dumps(p.prova_campos(cfg,u(3),1,campos,e["id_evento"],"hash1")))
    return dict(q=q,evento=e,regra=r,carteira=c,fonte=f,score=s,evidencias=[v],docs={u(7):d},hoje=HOJE)


class TestPosIA(unittest.TestCase):
    def setUp(self):
        self.x=fixture()
    def avaliar(self):
        return p.avaliar(**self.x)
    def campos(self, **kw):
        v=self.x["evidencias"][0]
        obj=json.loads(v["trecho_literal"])
        obj["campos"].update(kw)
        v["trecho_literal"]=json.dumps(obj)
    def espera(self,estado):
        r=self.avaliar()
        self.assertEqual(r["situacao"],estado,r)
        self.assertIsNone(r["nota"])
    def test_impacto_recalculado_pela_regra(self):
        r=self.avaliar()
        self.assertEqual(r["situacao"],"recalculado",r)
        self.assertEqual((r["nota"]["score_normalizado"],r["nota"]["prioridade"],r["nota"]["estagio"]),(65,"B","final"))
        self.assertEqual(self.x["score"]["score_normalizado"],0)
    def test_negacao(self):
        self.campos(objeto="vistoria sem dano ambiental")
        self.espera("aguardando_evidencia")
    def test_hipotese(self):
        self.campos(objeto="risco de dano ambiental")
        self.espera("aguardando_evidencia")
    def test_ato_porte_valor_sem_impacto(self):
        self.campos(objeto="licença deferida", valor="999999999")
        self.espera("aguardando_evidencia")
    def test_sem_regra(self):
        self.x["regra"]=None
        self.espera("aguardando_regra")
    def test_regra_inativa(self):
        self.x["regra"]["ativo"]=False
        self.espera("aguardando_regra")
    def test_versao_divergente(self):
        self.x["regra"]["versao"]=2
        self.espera("aguardando_regra")
    def test_mutacao_config(self):
        self.x["regra"]["config_json"]["pontuacao"]["impacto"]["graus"]["grave"]=99
        self.espera("aguardando_regra")
    def test_fonte_fora(self):
        next(iter(self.x["docs"].values()))["url"]="https://oficial.example.fake/ato"
        self.espera("aguardando_evidencia")
    def test_documento_superado(self):
        next(iter(self.x["docs"].values()))["superseded"]=True
        self.espera("aguardando_evidencia")
    def test_documento_outra_empresa(self):
        next(iter(self.x["docs"].values()))["empresa_id"]="outra"
        self.espera("aguardando_evidencia")
    def test_identidade_errada(self):
        self.campos(id=19)
        self.espera("aguardando_evidencia")
    def test_divergencia_evidencias(self):
        alt=copy.deepcopy(self.x["evidencias"][0])
        alt["id"]="outra"
        obj=json.loads(alt["trecho_literal"]);obj["campos"]["objeto"]="contaminou e causou morte";alt["trecho_literal"]=json.dumps(obj)
        self.x["evidencias"].append(alt)
        self.espera("aguardando_evidencia")
    def test_nota_manual(self):
        self.x["score"]["score_relevancia"]=15
        self.espera("sem_alteracao")
    def test_publicado(self):
        self.x["evento"]["status_editorial"]="publicado"
        self.espera("sem_alteracao")
    def test_baseline_mudou(self):
        self.x["score"]["id"]="outra"
        self.espera("aguardando_regra")
    def test_duplicidade(self):
        self.x["duplicidade"]=True
        self.espera("aguardando_evidencia")
    def test_janela(self):
        self.campos(data="20/12/2024")
        self.espera("sem_alteracao")
    def test_sem_ia_e_sem_nota(self):
        self.x["score"]=None
        self.x["q"]["score_anterior_id"]=None
        self.assertEqual(self.avaliar()["nota"]["score_normalizado"],65)
    def test_versao_legada(self):
        self.x["score"]["regra_evento_id"]=None
        self.espera("aguardando_regra")
    def test_ia_nao_e_prova(self):
        self.x["evidencias"]=[]
        self.x["q"]["resposta_texto"]={"score":100,"impacto":"grave"}
        self.espera("aguardando_evidencia")

if __name__=="__main__":
    if "--fixture" in sys.argv:
        x=fixture(); r=p.avaliar(**x)
        assert r["situacao"]=="recalculado",r
        print(json.dumps({"config":x["regra"]["config_json"],"nota":r["nota"]}))
    else:
        unittest.main()
