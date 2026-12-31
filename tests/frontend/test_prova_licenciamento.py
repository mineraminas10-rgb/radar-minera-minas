"""Card da fila: marcação da prova do impacto no licenciamento. Supabase simulado, sem rede e sem IA."""
import os
from playwright.sync_api import sync_playwright
from test_fila_editorial import FINAL, abrir, carregar

DOCS = [{"id": "d1", "url": "https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/a.pdf", "tipo": "parecer_tecnico", "data_documento": "2026-11-19"},
        {"id": "d2", "url": "https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/b.pdf", "tipo": "certificado_de_licenca", "data_documento": None}]
SUG = [{"evidencia_id": "e1", "documento_id": "d1", "pagina": "p. 133", "trecho": "Constatou-se a supressão de 0,9901ha sem autorização <b>prévia</b>", "retirada_antes": False,
        "leitura": {"ocorrencia": "constatado", "sem_sugestao": None, "tipo": "ambiental", "sinais": ["constatado"], "medidas": ["0,9901ha"], "datas": []}},
       {"evidencia_id": "e2", "documento_id": "d2", "pagina": "p. 2", "trecho": "Não foi constatada contaminação no córrego", "retirada_antes": True,
        "leitura": {"ocorrencia": None, "sem_sugestao": "negacao", "tipo": None, "sinais": ["constatado"], "medidas": [], "datas": []}}]
RPC = """([docs, homologada, sugestoes]) => {
  window.__rpc = []; window.__marcas = [];
  const nota = () => { const m = window.__marcas.some(x => x.ocorrencia === 'constatado');
    return { situacao: m ? 'comprovado' : 'a_apurar', pontos: m ? 65 : 0, prioridade: m ? 'B' : 'D', pontos_do_grau: m ? 65 : 0, ajuste: 0, regra_homologada: homologada, gravada: m && homologada, motivo: homologada ? undefined : 'prévia: a regra desta carteira ainda não foi homologada' }; };
  sb.rpc = async (nome, args) => { window.__rpc.push({ nome, args });
    if (docs === null) return { data: null, error: { code: 'PGRST202', message: 'x' } };
    if (nome === 'licenciamento_prova_registrar') { if (args.p_trecho.includes('recusar')) return { data: null, error: { message: 'este documento não serve de prova' } };
      window.__marcas.push({ id: 'm1', documento_id: args.p_documento_id, pagina: args.p_pagina, trecho: args.p_trecho, ocorrencia: args.p_ocorrencia, do_empreendimento: args.p_do_empreendimento, novidade: args.p_novidade, tipo: args.p_tipo, grau: args.p_grau }); return { data: { id: 'm1', nota: nota() }, error: null }; }
    if (nome === 'licenciamento_prova_retirar') { window.__marcas = []; return { data: { nota: nota() }, error: null }; }
    if (nome === 'licenciamento_nota_aplicar') return { data: nota(), error: null };
    return { data: { documentos: docs, marcacoes: window.__marcas, sugestoes: sugestoes && sugestoes.filter(s => !window.__marcas.some(m => m.trecho === s.trecho)), nota: nota() }, error: null }; };
}"""


def tela(pg, docs=DOCS, homologada=False, master=True, tipo="licenca_ambiental_mineracao", sugestoes=None):
    carregar(pg, [dict(k=1, titulo='Anex', score=FINAL(70)), dict(k=2, titulo='Outro', score=FINAL(60))], master=master)
    pg.evaluate("t => { filaData.find(x => x.event.titulo_fato === 'Anex').event.tipo_evento = t; renderFila(); }", tipo)
    pg.evaluate(RPC, [docs, homologada, sugestoes])
    pg.set_default_timeout(4000)
    # a tela de entrada fica por cima quando não há sessão: aqui só interessa a fila
    pg.evaluate("for (let x = document.getElementById('filaWrap'); x && x !== document.body; x = x.parentElement) { x.hidden = false; if (getComputedStyle(x).display === 'none') x.style.display = 'block'; }")


def preencher(pg, trecho, ocorrencia="constatado"):
    pg.fill(".provaLic [name=pagina]", "p. 15"); pg.fill(".provaLic [name=trecho]", trecho)
    for campo, valor in (("ocorrencia", ocorrencia), ("empreendimento", "sim"), ("novidade", "sim"), ("tipo", "ambiental"), ("grau", "relevante")):
        pg.select_option(f".provaLic [name={campo}]", valor)
    pg.click(".provaLic form button[type=submit]")


def texto(pg):
    return pg.text_content(".provaLicBody")


def test_marca_ve_a_previa_e_retira():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg)
        assert pg.locator("details.provaLic").count() == 1        # só no caso de licenciamento
        pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert "zero, a apurar" in texto(pg) and pg.get_attribute(".provaLic form a", "href") == DOCS[0]["url"]
        pg.click(".provaLic form button[type=submit]")                                       # sem resposta não envia
        assert [r["nome"] for r in pg.evaluate("window.__rpc")] == ["licenciamento_prova_abrir"]
        preencher(pg, "trecho a recusar pelo banco"); pg.wait_for_function("document.querySelector('.provaLicAviso').textContent.includes('não serve de prova')")
        preencher(pg, "foi constatada a supressão <img src=x> irregular"); pg.wait_for_selector("[data-retirar]")
        assert "65 pontos, prioridade B" in texto(pg) and "prévia" in texto(pg) and pg.locator(".provaLic img").count() == 0
        enviado = [r for r in pg.evaluate("window.__rpc") if r["nome"] == "licenciamento_prova_registrar"][-1]["args"]
        assert enviado["p_documento_id"] == "d1" and enviado["p_novidade"] is True and enviado["p_ocorrencia"] == "constatado" and enviado["p_grau"] == "relevante"
        assert pg.locator("[data-aplicar]").count() == 0
        if os.environ.get("FOTO"):
            pg.locator("details.provaLic").screenshot(path=os.environ["FOTO"])
        pg.click("[data-retirar]"); pg.wait_for_function("!document.querySelector('[data-retirar]')")
        assert "zero, a apurar" in texto(pg)
        br.close()


def test_com_a_regua_homologada_a_nota_e_gravada():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, homologada=True); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        preencher(pg, "foi constatada a supressão irregular"); pg.wait_for_function("document.querySelector('.provaLicAviso')?.textContent.includes('Nota gravada')")
        assert pg.locator("[data-aplicar]").count() == 1 and "prévia" not in texto(pg)
        br.close()


def test_quem_nao_e_master_nao_ve_e_sem_instalacao_diz_o_motivo():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, master=False)
        assert pg.locator("details.provaLic").count() == 0
        tela(pg, docs=None); pg.click("details.provaLic summary"); pg.wait_for_function("document.querySelector('.provaLicBody').textContent.includes('ainda não foi instalada')")
        tela(pg, docs=[]); pg.click("details.provaLic summary"); pg.wait_for_function("document.querySelector('.provaLicBody').textContent.includes('ainda não guardou nenhum documento')")
        tela(pg, tipo="acidente"); assert pg.locator("details.provaLic").count() == 0
        br.close()


def test_chega_preenchida_com_o_trecho_guardado_e_deixa_o_julgamento_em_branco():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, sugestoes=SUG); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        v = lambda n: pg.input_value(f".provaLic [name={n}]")
        assert (v("doc"), v("pagina"), v("trecho"), v("ocorrencia"), v("tipo")) == ("d1", "p. 133", SUG[0]["trecho"], "constatado", "ambiental")
        assert v("empreendimento") == v("novidade") == v("grau") == ""
        assert "Situação sugerida por regra: impacto ocorrido" in texto(pg) and "Números no trecho: 0,9901ha" in texto(pg) and pg.locator(".provaLic form b").count() == 0
        pg.click(".provaLic form button[type=submit]")                                       # faltando o julgamento, não envia
        assert [r["nome"] for r in pg.evaluate("window.__rpc")] == ["licenciamento_prova_abrir"]
        if os.environ.get("FOTO_SUG"):
            pg.locator("details.provaLic").screenshot(path=os.environ["FOTO_SUG"])
        pg.select_option(".provaLic [name=sugestao]", "1")
        assert v("doc") == "d2" and v("ocorrencia") == "" and "o trecho nega o fato" in texto(pg) and "já foi retirada" in texto(pg) and pg.get_attribute(".provaLic form a", "href") == DOCS[1]["url"]
        pg.select_option(".provaLic [name=sugestao]", ""); assert v("trecho") == v("pagina") == "" and v("ocorrencia") == ""
        pg.select_option(".provaLic [name=sugestao]", "0")
        for campo, valor in (("empreendimento", "sim"), ("novidade", "sim"), ("grau", "relevante")):
            pg.select_option(f".provaLic [name={campo}]", valor)
        pg.click(".provaLic form button[type=submit]"); pg.wait_for_selector("[data-retirar]")
        a = pg.evaluate("window.__rpc.find(r => r.nome === 'licenciamento_prova_registrar').args")
        assert a["p_trecho"] == SUG[0]["trecho"] and a["p_pagina"] == "p. 133" and a["p_ocorrencia"] == "constatado"
        assert pg.locator(".provaLic [name=sugestao] option").count() == 2                      # o trecho respondido saiu da lista
        br.close()


def test_sem_trecho_guardado_nao_diz_que_falta_impacto():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, sugestoes=[]); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert "Falta de trecho não quer dizer falta de impacto" in texto(pg) and pg.locator(".provaLic [name=sugestao]").count() == 0
        # antes da migração o banco não manda sugestões: a tela segue como era, sem oferecer o que ele recusaria
        tela(pg); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert "Falta de trecho" not in texto(pg) and pg.locator(".provaLic [name=ocorrencia] option[value=previsao]").count() == 0
        assert pg.locator(".provaLic [name=ocorrencia] option").count() == 4                    # escolha + as três de antes
        assert "podem ter relevância jornalística" in texto(pg)
        br.close()


def test_cinco_situacoes_quando_o_banco_aceita():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, sugestoes=SUG)
        pg.evaluate("""() => { const r = sb.rpc; sb.rpc = async (n, a) => { const x = await r(n, a); if (n === 'licenciamento_prova_abrir') x.data.situacoes = ['constatado', 'risco', 'previsao', 'autorizado', 'alegacao']; return x; }; }""")
        pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert pg.locator(".provaLic [name=ocorrencia] option").all_text_contents() == ["Escolha", "Impacto ocorrido", "Risco fundamentado", "Previsão de impacto", "Autorização formal", "Alegação sem comprovação"]
        preencher(pg, "Moradores alegam contaminação do córrego", "alegacao"); pg.wait_for_selector("[data-retirar]")
        assert "Alegação sem comprovação" in texto(pg) and "zero, a apurar" in texto(pg)
        br.close()


PRI = {"modo": "previa", "versao": 3, "nivel": "alta", "confirmada": False, "situacao": "sinalizada", "classificados": 1, "sem_classificacao": 2, "itens": [
    {"tipo": "previsao", "origem": "sugerido", "documento_id": "d1", "pagina": "p. 43", "trecho": "Prevista a supressão de 0,9 ha <img src=x>", "a_confirmar": True,
     "motivos": [{"nome": "remocao", "rotulo": "remoção de famílias", "nivel": "alta", "termos": ["reassentamento"]}],
     "supressao": {"hectares": 0.9, "percentual": None, "sensibilidade": ["mata atlântica"], "social": [], "acumulado": [], "contexto": [], "contam": 1, "sinaliza": False}}]}


def abre_com_prioridade(pg, pri):
    tela(pg, sugestoes=SUG)
    pg.evaluate("p => { const r = sb.rpc; sb.rpc = async (n, a) => { const x = await r(n, a); if (n === 'licenciamento_prova_abrir') x.data.prioridade_apuracao = p; return x; }; }", pri)
    pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")


def test_prioridade_de_apuracao_separada_da_nota_e_da_fila():
    with sync_playwright() as p:
        br, pg = abrir(p); abre_com_prioridade(pg, PRI)
        t = pg.text_content(".provaLicPri")
        assert "Prioridade de apuração: alta, a confirmar" in t and "remoção de famílias (alta)" in t and "Parecer de 19/11/2026, p. 43" in t
        assert "0,9 ha; sensibilidade ambiental (mata atlântica)" in t and "A apurar: proporção, impacto social, efeito acumulado, contexto da decisão" in t
        assert "2 trechos guardados ficaram sem classificação" in t and "Não muda a nota, a prioridade A a D nem a ordem da fila" in t and "É uma prévia" in t
        assert "zero, a apurar" in pg.text_content(".provaLicNota") and pg.locator(".provaLic img").count() == 0
        if os.environ.get("FOTO_PRI"):
            pg.locator("details.provaLic").screenshot(path=os.environ["FOTO_PRI"])
        for sit, frase in (("sem_motivo", "sem motivo encontrado"), ("evidencia_insuficiente", "evidência insuficiente")):
            abre_com_prioridade(pg, {**PRI, "nivel": None, "situacao": sit, "itens": [], "modo": "ligada"})
            t = pg.text_content(".provaLicPri"); assert frase in t and "não quer dizer que o caso é irrelevante" in t and "baixa" not in t and "prévia" not in t
        br.close()


def test_sinal_sem_situacao_e_monitoramento_aparecem_separados():
    trecho = {"documento_id": "d1", "pagina": "p. 57", "trecho": "A área está inserida na APA <img src=x>"}
    pri = {**PRI, "nivel": "media", "itens": [{"tipo": None, "origem": "sugerido", "documento_id": "d1", "pagina": "p. 6", "trecho": "em desacordo com os resultados", "a_confirmar": True,
             "motivos": [{"nome": "divergencia_tecnica", "rotulo": "divergência entre o estudo e o órgão", "nivel": "media", "termos": []}], "supressao": None}],
           "sinais_do_caso": [{"nome": "porte", "rotulo": "porte, construção e exposição", "nivel": "media", "termos": [], "trechos": [trecho]}],
           "monitoramento": [{"nome": "area_protegida", "rotulo": "sobreposição com área protegida", "nivel": "media", "termos": [], "trechos": [trecho]}]}
    with sync_playwright() as p:
        br, pg = abrir(p); abre_com_prioridade(pg, pri); t = pg.text_content(".provaLicPri")
        assert "Prioridade de apuração: média, a confirmar" in t and "Sem situação definida: divergência entre o estudo e o órgão (média)" in t and "não diz que houve dano nem risco" in t
        assert "porte, construção e exposição (média)" in t and "Monitorar: sobreposição com área protegida (média)" in t and "a escolha é sua" in t and "undefined" not in t
        assert "zero, a apurar" in pg.text_content(".provaLicNota") and pg.locator(".provaLic img").count() == 0
        br.close()


def test_prioridade_desligada_ou_nao_instalada_nao_aparece():
    with sync_playwright() as p:
        br, pg = abrir(p)
        for pri in (None, "ausente"):
            tela(pg, sugestoes=SUG) if pri else abre_com_prioridade(pg, None)
            if pri:
                pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
            assert pg.locator(".provaLicPri").count() == 0


def test_autuacao_sem_dano_deixa_a_situacao_em_branco_com_o_motivo():
    s = [{**SUG[1], "leitura": {**SUG[1]["leitura"], "sem_sugestao": "autuacao_sem_dano"}}]
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, sugestoes=s); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert "cita a autuação, mas não descreve o dano" in texto(pg) and pg.input_value(".provaLic [name=ocorrencia]") == ""
        br.close()


CONF = {"modo": "previa", "antecedente_dias": 365, "desde": None, "evidencias": [
    {"id": "e1", "documento_id": "d1", "pagina": "p. 133", "trecho": "Constatou-se <img src=x> a supressão em 2019", "prova_nexo": True, "data": {"ocorrencia": "2019-12-31", "publicacao": None, "situacao": "historico", "documento": None}},
    {"id": "e3", "documento_id": "d2", "pagina": "p. 2", "trecho": "Licença corretiva de 2026", "prova_nexo": True, "data": {"ocorrencia": "2026-12-20", "publicacao": None, "situacao": "atual", "documento": None}},
    {"id": "e4", "documento_id": "d1", "pagina": "p. 9", "trecho": "Trecho de estudo da empresa", "prova_nexo": False, "data": {"ocorrencia": None, "publicacao": "2026-11-05", "situacao": "so_publicacao", "documento": None}}]}


def abre_com_conferencia(pg, conf=CONF, urgencia=None):
    tela(pg, sugestoes=SUG)
    pg.evaluate("""([c, u]) => { const r = sb.rpc; window.__marcas.push({ id: 'm1', documento_id: 'd1', evidencia_id: 'e1', pagina: 'p. 133', trecho: 'Constatou-se a supressão em 2019', ocorrencia: 'constatado', do_empreendimento: 'sim', novidade: true, tipo: 'ambiental', grau: 'relevante', conferencia: null, nexo_evidencia_id: null, consequencia: null, desdobramento_evidencia_id: null });
      sb.rpc = async (n, a) => { if (n === 'licenciamento_prova_conferir') { window.__rpc.push({ nome: n, args: a }); if (a.p_nexo_evidencia_id === 'e3') return { data: null, error: { message: 'recusado pelo banco' } };
          Object.assign(window.__marcas[0], { conferencia: a.p_conferencia, nexo_evidencia_id: a.p_nexo_evidencia_id, nexo_fundamento: a.p_nexo_fundamento, consequencia: a.p_consequencia, desdobramento_evidencia_id: a.p_desdobramento_evidencia_id, desdobramento_data: a.p_desdobramento_data, desdobramento_data_origem: a.p_desdobramento_data_origem }); return { data: { id: 'm1', nota: { gravada: false, motivo: 'a conferência está em prévia' } }, error: null }; }
        const x = await r(n, a); if (n === 'licenciamento_prova_abrir') { const m = window.__marcas[0]; x.data.conferencia = c; x.data.urgencia = u;
          x.data.nota.retidas = [{ marcacao: 'm1', motivos: [...(m.conferencia === 'conferida' ? [] : ['conferencia_pendente']), ...(m.nexo_evidencia_id ? [] : ['sem_nexo']), 'antecedente'] }]; } return x; }; }""", [conf, urgencia])
    pg.click("details.provaLic summary"); pg.wait_for_selector("form[data-conferir]", state="attached")


def test_conferencia_mostra_o_que_falta_e_envia_a_resposta():
    with sync_playwright() as p:
        br, pg = abrir(p); abre_com_conferencia(pg); t = texto(pg)
        assert "Conferência pendente" in t and "Na prévia, a nota não muda" in t and "falta confirmar, com fundamento, o que liga o fato ao empreendimento" in t and "Data do fato no trecho: fato histórico até 31/12/2019" in t and "é um antecedente" in t and "não quer dizer que o fato é irrelevante" in t and "65 pontos" in t
        assert pg.locator("[name=nexo] option").count() == 3 and pg.locator("[name=desdobramento] option").count() == 3 and pg.locator(".provaLic img").count() == 0   # estudo não prova o responsável; trecho antigo não prova desdobramento
        pg.click("form[data-conferir] >> xpath=.. >> summary"); pg.select_option("[name=conferencia]", "conferida"); pg.select_option("[name=nexo]", "e3"); pg.click("form[data-conferir] button")
        assert pg.evaluate("window.__rpc.filter(x => x.nome === 'licenciamento_prova_conferir').length") == 0          # vínculo sem fundamento não sai da tela
        assert "ocorreu em 20/12/2026" in t and "só traz a data de publicação, 05/11/2026" in t
        pg.fill("[name=fundamento]", "O trecho cita a empresa e o processo dela <img src=x>"); pg.click("form[data-conferir] button")
        pg.wait_for_function("document.querySelector('.provaLicAviso').textContent.includes('recusado pelo banco')")
        pg.select_option("[name=nexo]", "e1"); pg.select_option("[name=consequencia]", "nao_comprovada")
        assert pg.is_hidden("[name=dataFato]"); pg.select_option("[name=desdobramento]", "e3"); assert pg.is_hidden("[name=dataFato]")
        pg.select_option("[name=desdobramento]", "e4"); assert pg.is_visible("[name=dataFato]")
        antes = pg.evaluate("window.__rpc.length"); pg.click("form[data-conferir] button"); assert pg.evaluate("window.__rpc.length") == antes   # publicação não serve: pede a data
        pg.fill("[name=dataFato]", "2026-12-01"); pg.fill("[name=dataOrigem]", "vistoria citada na p. 17"); pg.click("form[data-conferir] button")
        pg.wait_for_function("document.querySelector('.provaLicBody').textContent.includes('Documento conferido · consequência: ainda não comprovada')")
        env = pg.evaluate("window.__rpc.filter(x => x.nome === 'licenciamento_prova_conferir').at(-1).args")
        assert env == {"p_marcacao_id": "m1", "p_conferencia": "conferida", "p_nexo_evidencia_id": "e1", "p_nexo_fundamento": "O trecho cita a empresa e o processo dela <img src=x>", "p_consequencia": "nao_comprovada", "p_desdobramento_evidencia_id": "e4",
                       "p_desdobramento_data": "2026-12-01", "p_desdobramento_data_origem": "vistoria citada na p. 17"} and "falta confirmar, com fundamento" not in texto(pg) and "Desdobramento em 01/12/2026 (data informada: vistoria citada na p. 17)" in texto(pg) and pg.locator(".provaLic img").count() == 0
        abre_com_conferencia(pg, {**CONF, "modo": "ligada"}); assert "Não pontua: o documento ainda não foi conferido" in texto(pg)
        br.close()


def test_prazo_da_audiencia_aparece_como_urgencia_e_nao_como_nota():
    with sync_playwright() as p:
        br, pg = abrir(p)
        for u, frase in (({"data": "2027-01-01", "dias": 1, "proximo": True}, "Prazo próximo: O pedido de audiência pública vai até 01/01/2027 (falta 1 dia)."), ({"data": "2027-02-12", "dias": 43, "proximo": False}, "vai até 12/02/2027 (faltam 43 dias)"),
                         ({"data": "2026-12-31", "dias": 0, "proximo": True}, "termina hoje"), ({"data": "2026-12-01", "dias": -30, "proximo": False}, "terminou em 01/12/2026")):
            abre_com_conferencia(pg, urgencia=u); t = pg.text_content(".provaLicUrg"); assert frase in t and "Data publicada pela Semad. Não muda a nota." in t
        if os.environ.get("FOTO_CONF"):
            abre_com_conferencia(pg, urgencia={"data": "2027-01-01", "dias": 1, "proximo": True}); pg.click("form[data-conferir] >> xpath=.. >> summary"); pg.locator("details.provaLic").screenshot(path=os.environ["FOTO_CONF"])
        br.close()


def test_sem_a_conferencia_no_banco_a_tela_fica_como_hoje():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, sugestoes=SUG); pg.click("details.provaLic summary"); pg.wait_for_selector(".provaLic form")
        assert pg.locator("form[data-conferir], .provaLicUrg").count() == 0 and "Conferência" not in texto(pg)
        br.close()
