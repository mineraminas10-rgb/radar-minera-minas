"""Regras do segundo lote de temas (29/12/2026), do formato da página ao evento. Trechos copiados das fontes em 28/12/2026. Sem rede."""
import json
import os
import unittest
from datetime import date

import adaptadores
import motor_regras
import regras_config
from test_adaptadores import Sessao
import acesso

AQUI = os.path.dirname(os.path.abspath(__file__))
BANDAS = {"A": 70, "B": 50, "C": 30}
HOJE = date(2026, 12, 28)
with open(os.path.join(AQUI, "..", "..", "cartas", "regras", "minera-minas-20261229-temas.json"), encoding="utf-8") as f:
    LOTE = json.load(f)
CONFIG = {r["config"]["chave"]: r["config"] for r in LOTE["regras"]}
FONTES = {"licencas-mineracao-semad": "https://sistemas.meioambiente.mg.gov.br/licenciamento/site/consulta-licenca",
          "audiencias-mineracao-semad": "https://sistemas.meioambiente.mg.gov.br/licenciamento/site/consulta-audiencia",
          "dou-normas-mineracao": "https://www.in.gov.br/leiturajornal", "dou-mineracao-a-triar": "https://www.in.gov.br/leiturajornal",
          **{r["config"]["chave"]: LOTE["fontes_novas"][r["fonte_nova"]]["url_base"] for r in LOTE["regras"] if "fonte_nova" in r}}
VAZIA = "<table><tbody><tr><td>Não foram encontrados resultados.</td></tr></tbody></table>"


def rodar(chave, paginas):
    """Lê páginas na ordem (a última se repete) e aplica a regra. Devolve (avaliações, pedidos)."""
    sessao = Sessao(lambda p: paginas[min(len(sessao.pedidos), len(paginas)) - 1].encode())
    url = FONTES[chave]
    a = acesso.Acessador("REGRAS", session=sessao, hosts_autorizados=(url.split("/")[2],), espera=lambda x: None)
    c = adaptadores.capturar(CONFIG[chave]["adaptador"], CONFIG[chave]["captura"], url, a, HOJE)
    return [motor_regras.avaliar(CONFIG[chave], r.campos, BANDAS, HOJE) for r in c.registros], sessao.pedidos


def tabela(*linhas):
    return "<table><tbody>%s</tbody></table>" % "".join(
        f'<tr data-key="{i}">' + "".join(f"<td>{c}</td>" for c in l) + f'<td><a href="/licenciamento/site/view-externo?id={i}">Visualizar</a></td></tr>'
        for i, l in enumerate(linhas, 1042))


def licenca(modalidade, classe, atividade, decisao="Deferida", publicacao="22/12/2026"):
    return ["Alto São Francisco", "Arcos", "SUP***** **DA", "71.***.***/****-80", "00000/0006/914/2026", "00006914/2026", modalidade, classe,
            atividade, "2026", "Dezembro", publicacao, decisao]


def dou(elemento, *atos):
    base = {"pubName": "DO1", "pubDate": "23/12/2026", "hierarchyStr": "", "content": "", "title": "", "artType": "Portaria"}
    lista = [{**base, "urlTitle": f"ato-{i}", **a} for i, a in enumerate(atos)]
    return f'<html><script id="{elemento}" type="application/json">{json.dumps({"jsonArray": lista}, ensure_ascii=False)}</script></html>'


BUSCA = "_br_com_seatecnologia_in_buscadou_BuscaDouPortlet_params"


class TestSegundoLote(unittest.TestCase):
    def selecionados(self, avaliacoes):
        return [a.situacao == "selecionado" for a in avaliacoes]

    def test_dez_regras_validas_para_nove_temas(self):
        for c in CONFIG.values():
            self.assertEqual(regras_config.erros_config(c), [], c["chave"])
            self.assertEqual(len(c["temas"]), 1)
        self.assertEqual({c["temas"][0] for c in CONFIG.values()},
                         {"licencas-ambientais", "pilhas-e-cavas", "audiencias-publicas", "patrimonio", "comunidades", "cavernas", "acoes-judiciais",
                          "normas-e-atos-de-governo", "diario-oficial-sem-tema"})
        self.assertIn("autos-de-infracao", {l["tema"] for l in LOTE["lacunas"]})

    def test_licencas_deixam_fora_cadastro_e_pilha(self):
        a, pedidos = rodar("licencas-mineracao-semad", [tabela(
            licenca("LAC 1 - LP + LI + LO", "classe 4", "A-02-09-7-Extração de rocha para produção de britas"),
            licenca("LAS Cadastro", "classe 2", "A-03-01-8-Extração de areia"),
            licenca("LAC 1 - LP + LI + LO", "classe 3", "A-05-04-6-Pilha de rejeito/estéril"),
            licenca("LAS RAS", "classe 2", "A-02-07-0-Lavra a céu aberto", "Indeferida", "10/01/2026")), VAZIA])
        self.assertEqual(self.selecionados(a), [True, False, False, False])
        self.assertEqual(pedidos[0]["params"], {"LicencaSearch[atividade_id]": "A-", "LicencaSearch[ano]": "2026", "page": 1})
        self.assertEqual((a[0].id_evento, a[0].campos_evento["municipio"]), ("semad-licenca-1042", "Arcos"))
        self.assertTrue(a[0].campos_evento["url_oficial"].endswith("view-externo?id=1042"))

    def test_pilhas_ficam_com_a_regra_delas(self):
        a, pedidos = rodar("licencas-pilhas-semad", [tabela(licenca("LAC 1", "classe 4", "A-05-04-6-Pilha de rejeito/estéril")), VAZIA])
        self.assertEqual((self.selecionados(a), a[0].pontos, a[0].prioridade), ([True], 60, "B"))
        self.assertEqual(pedidos[0]["params"]["LicencaSearch[atividade_id]"], "A-05-0")

    def test_audiencia_nao_leva_pessoa_fisica(self):
        def linha(nome, doc, atividade):
            return ["Alto São Francisco", nome, doc, "68021/2026/___/____", atividade, "24/12/2026", "classe 5", "Aguardando Solicitação", "08/02/2027"]
        a, _ = rodar("audiencias-mineracao-semad", [tabela(linha("MINERACAO SERRAS DO OESTE LIMITADA", "28.917.748/0013-06", "A-05-04-5"),
                                                           linha("Fulano", "***.123.456-**", "A-03-01-8"),
                                                           linha("USINA SOLAR", "28.917.748/0013-06", "E-02-06-2")), VAZIA])
        self.assertEqual(self.selecionados(a), [True, False, False])
        self.assertEqual((a[0].campos_evento["data_evento"], a[0].pontos), ("2027-02-08", 65))

    def test_normas_e_triagem_nao_disputam_o_mesmo_ato(self):
        pagina = dou("params", {"title": "RESOLUÇÃO ANM Nº 258, DE 2 DE DEZEMBRO DE 2026", "artType": "Resolução", "content": "Institui Política de barragens de mineração",
                                "hierarchyStr": "Ministério de Minas e Energia/Agência Nacional de Mineração"},
                     {"title": "RESOLUÇÃO GECEX Nº 1.012", "artType": "Resolução", "content": "óleos brutos de petróleo ou de minerais betuminosos"},
                     {"title": "Despacho", "artType": "Despacho", "content": "Despacho Relação nº 400/2026 Mineração", "hierarchyStr": "MME/Agência Nacional de Mineração"},
                     {"title": "Despacho", "artType": "Despacho", "content": "MME Nº 909 - MINERVERA - Mineradora Primavera", "hierarchyStr": "Ministério de Minas e Energia"},
                     {"title": "PORTARIA Nº 1", "content": "Nomear Fulano para a Coordenação de Mineração"})
        normas, pedidos = rodar("dou-normas-mineracao", [pagina])
        triar, _ = rodar("dou-mineracao-a-triar", [pagina])
        self.assertEqual(pedidos[0]["params"], {"data": "28-12-2026", "secao": "do1"})
        self.assertEqual(self.selecionados(normas), [True, False, False, False, False])
        self.assertEqual(self.selecionados(triar), [False, False, False, True, False])
        self.assertEqual(normas[0].prioridade, "A")

    def test_territorio_de_outro_estado_sai_e_o_sem_estado_fica(self):
        incra = "Ministério do Desenvolvimento Agrário/Instituto Nacional de Colonização e Reforma Agrária"
        a, pedidos = rodar("dou-comunidades", [
            dou(BUSCA, {"title": "PORTARIA Nº 2.404", "content": "Reconhece e declara como terras da <span class='highlight'>Comunidade</span> X, em Serro, Minas Gerais", "hierarchyStr": incra},
                {"title": "EDITAL Nº 2428/2026", "artType": "Edital", "content": "consta no Relatório Técnico de Identificação e Delimitação", "hierarchyStr": incra},
                {"title": "EDITAL Nº 9", "artType": "Edital", "content": "território em Alcântara/MA, com área", "hierarchyStr": incra},
                {"title": "EXTRATO", "artType": "Extrato de Contrato", "content": "caminhão-pipa, Minas Gerais", "hierarchyStr": "Funai/Povos Indígenas"}),
            dou(BUSCA)])
        self.assertEqual(len(pedidos), 3)
        self.assertEqual(self.selecionados(a), [True, True, False, False])
        self.assertEqual([x.prioridade for x in a[:2]], ["A", "C"])   # sem o Estado no trecho não entra na fila sozinho
        self.assertNotIn("<", a[0].campos_evento["resumo_factual"])

    def test_iphan_e_cavernas(self):
        a, _ = rodar("dou-arqueologia", [dou(BUSCA, {"title": "Portaria nº 122", "content": "suspender as atividades de mineração em Congonhas/MG", "hierarchyStr": "MinC/Instituto do Patrimônio Histórico e Artístico Nacional"},
                                             {"title": "Portaria nº 5", "content": "x", "hierarchyStr": "Ministério da Saúde"}), dou(BUSCA)])
        self.assertEqual(([x.situacao for x in a], a[0].prioridade), (["selecionado", "descartado"], "A"))
        b, _ = rodar("dou-cavernas", [dou(BUSCA, {"title": "Extrato de Termo de Compromisso", "artType": "Extrato", "content": "compensação espeleológica", "hierarchyStr": "ICMBio"}), dou(BUSCA)])
        self.assertEqual(self.selecionados(b), [True])

    def test_acordo_do_rio_doce_so_empenho_grande_a_pessoa_juridica(self):
        cab = ("ano;codigo_orgao;nome_orgao;no_empenho;data_empenho;no_processo_compra;modalidade_licitacao;nome_item_despesa;cnpj_cpf_credor;credor;valor_empenhado;valor_total_pago\n")
        linhas = ["2026;4251;FEAS;2103;2026-12-23;0;NÃO SE APLICA;AUXILIOS;18.334.276/0001-71;PM BOM JESUS DO GALHO;816792,5;816792,5",
                  "2026;1301;SEINFRA;10;2026-12-20;0;DISPENSA;OBRAS;11.111.111/0001-11;CONSTRUTORA;12000000,0;0,0",
                  "2026;1301;SEINFRA;11;2026-12-20;0;DISPENSA;OBRAS;***.111.111-**;FULANO;12000000,0;0,0"]
        a, _ = rodar("acordo-rio-doce-empenhos", [cab + "\n".join(linhas) + "\n"])
        self.assertEqual((self.selecionados(a), a[1].pontos), ([False, True, False], 80))

    def test_tombamento_olha_lugar_e_nao_imagem_sacra(self):
        a, _ = rodar("iepha-tombamentos", ["cidade;denominacao_do_bem_tombado;endereco;tipo;ano_de_tombamento\n"
                                           "Cachoeira Dourada;Serra da Cruz;Rodovia MG 226;CP;2027\nCampo do Meio;Imagem de Nossa Senhora;Serra do Amargoso;BM;2027\n"
                                           "Conceição do Mato Dentro;Paisagem da Serra da Ferrugem - Mina da Torre;Monumento Natural;CP;2026/2027\nX;Serra Velha;;CP;1999\n"])
        self.assertEqual((self.selecionados(a), a[2].pontos), ([True, False, True, False], 70))


if __name__ == "__main__":
    unittest.main()
