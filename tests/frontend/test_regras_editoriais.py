"""Card da fila: ineditismo e situação atual. Supabase simulado, sem rede e sem IA."""
import os
from playwright.sync_api import sync_playwright
from test_fila_editorial import FINAL, abrir, carregar

RPC = """([modo, andamentos]) => { window.__rpc = []; window.__regs = [];
  const estado = () => { const c = window.__regs.filter(r => r.tipo === 'cobertura'), s = window.__regs.find(r => r.tipo === 'situacao');
    return { modo, relevancia: { nota: 60 }, ineditismo: { texto: c.length ? 'Já publicado, sem diferencial comprovado' : 'Cobertura não verificada', veiculos_independentes: c.length, republicacoes: 0 },
      prioridade: { atual: 'B', com_a_regra: c.length ? 'C' : 'B' }, situacao: { codigo: s ? 'em_dia' : 'sem_conferencia', pendencia: s ? null : 'conferir a situação atual do processo', vence_em: '2027-01-03T12:00:00Z', motivos: s ? ['decisão provisória'] : [] },
      registros: window.__regs, evidencias: [], ...(andamentos ? { andamentos } : {}) }; };
  sb.rpc = async (nome, a) => { window.__rpc.push({ nome, a });
    if (modo === null) return { data: null, error: { code: 'PGRST202', message: 'x' } };
    if (nome === 'apuracao_editorial_registrar') { if (a.p_descricao.includes('recusar')) return { data: null, error: { message: 'a data não pode ser futura' } };
      window.__regs.push({ id: 'r' + window.__regs.length, tipo: a.p_tipo, descricao: a.p_descricao, url: a.p_url, data_ref: a.p_data, dados: a.p_dados, criada_em: '2026-12-31T12:00:00Z' }); }
    if (nome === 'apuracao_editorial_retirar') window.__regs = window.__regs.filter(r => r.id !== a.p_id);
    return { data: modo === 'desligada' ? { modo } : estado(), error: null }; }; }"""


def tela(pg, modo="previa", andamentos=None):
    carregar(pg, [dict(k=1, titulo="Caso", score=FINAL(60))], master=True)
    pg.evaluate("renderFila()"); pg.evaluate(RPC, [modo, andamentos]); pg.set_default_timeout(4000)
    pg.evaluate("for (let x = document.getElementById('filaWrap'); x && x !== document.body; x = x.parentElement) { x.hidden = false; if (getComputedStyle(x).display === 'none') x.style.display = 'block'; }")
    pg.click("details.apurEd summary"); pg.wait_for_function("!document.querySelector('.apurEdBody').textContent.match(/^(Abra|Carregando)/)")


def corpo(pg):
    return pg.text_content(".apurEdBody")


def test_registra_conferencia_e_materia_e_retira():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg)
        assert "conferir a situação atual do processo" in corpo(pg) and "É uma prévia" in corpo(pg)
        pg.fill(".apurEd [name=processo]", "2865143-21"); pg.fill(".apurEd [name=url]", "https://consulta.tjmg.jus.br/x"); pg.fill(".apurEd [name=data]", "2026-12-28")
        pg.fill(".apurEd [name=descricao]", "Intimação <b>confirmada</b>"); assert pg.input_value(".apurEd [name=vigencia]") == ""        # nada vem presumido como vigente
        for campo, valor in (("fonte", "autos"), ("vigencia", "vigente"), ("provisoria", "sim"), ("mudou", "nao")):
            pg.select_option(f".apurEd [name={campo}]", valor)
        pg.click(".apurEd form button[type=submit]")
        pg.wait_for_function("document.querySelector('.apurEdBody').textContent.includes('vale até')")
        a = pg.evaluate("window.__rpc.at(-1).a")
        assert a["p_tipo"] == "situacao" and a["p_dados"] == {"processo": "2865143-21", "fonte": "autos", "vigencia": "vigente", "provisoria": True, "mudou": False} and a["p_evidencia_id"] is None
        assert "<b>confirmada</b>" in corpo(pg) and "Prazo menor por decisão provisória" in corpo(pg)
        pg.select_option(".apurEd [name=tipo]", "cobertura"); pg.fill(".apurEd [name=veiculo]", "Jornal A"); pg.fill(".apurEd [name=url]", "https://a.br/1"); pg.fill(".apurEd [name=data]", "2026-12-18")
        pg.fill(".apurEd [name=descricao]", "Título da matéria"); pg.select_option(".apurEd [name=natureza]", "propria"); pg.click(".apurEd form button[type=submit]")
        pg.wait_for_function("document.querySelector('.apurEdBody').textContent.includes('seria C')")
        assert "nota 60. A publicação por outros veículos não muda a nota" in corpo(pg) and "1 veículo independente" in corpo(pg)
        if os.environ.get("FOTO"):
            pg.set_viewport_size({"width": 390, "height": 900}); assert pg.evaluate("document.querySelector('.apurEdBody').scrollWidth <= document.querySelector('.apurEdBody').clientWidth + 1"); pg.locator("details.apurEd").screenshot(path=os.environ["FOTO"])
        pg.locator(".apurEd [data-retirar]").last.click(); pg.wait_for_function("!document.querySelector('.apurEdBody').textContent.includes('seria C')")
        br.close()


def test_recusa_diferencial_sem_prova_desligada_e_nao_instalada():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg)
        pg.select_option(".apurEd [name=tipo]", "diferencial"); assert "não tem prova guardada" in corpo(pg) and pg.is_disabled(".apurEd form button[type=submit]")
        pg.select_option(".apurEd [name=tipo]", "busca_cobertura"); pg.fill(".apurEd [name=descricao]", "recusar isto"); pg.click(".apurEd form button[type=submit]")
        pg.wait_for_function("document.querySelector('.apurAviso').textContent.includes('Não foi salvo')"); assert pg.is_enabled(".apurEd form button[type=submit]")
        br.close()
        for modo, frase in (("desligada", "não usa estas regras"), (None, "ainda não foram instaladas")):
            br, pg = abrir(p); tela(pg, modo); assert frase in corpo(pg); br.close()


def andamento(**k):
    return {"marco_id": "m1", "processo": "830.123/2020", "varios_processos": False, "tipo": "publicacao", "andamento": "Exigência <b>publicada</b>", "data": "2026-12-20", "url": "https://sei.anm.gov.br/a", "url_origem": "ato",
            "prazo": "2027-02-18", "so_sinaliza": False, "conferencia": "sem_conferencia", **k}


def test_chega_com_o_ultimo_andamento_sem_presumir_vigencia():
    with sync_playwright() as p:
        br, pg = abrir(p); v = lambda n: pg.input_value(f".apurEd [name={n}]")
        tela(pg, andamentos={"processos": [andamento()], "anotado": {"situacao": "Em análise"}})
        assert pg.text_content(".apurEd summary") == "Ineditismo e situação atual"
        assert (v("processo"), v("url"), v("data"), v("descricao"), v("prazo")) == ("830.123/2020", "https://sei.anm.gov.br/a", "2026-12-20", "Exigência <b>publicada</b>", "2027-02-18")
        assert v("fonte") == v("vigencia") == v("provisoria") == v("mudou") == "" and pg.locator(".apurEdBody b").count() == 0
        assert "Não confirma que a decisão está em vigor" in corpo(pg) and "conferir a situação atual do processo" in corpo(pg) and "Situação anotada no caso: Em análise" in corpo(pg)
        pg.click(".apurEd form button[type=submit]"); assert [r["nome"] for r in pg.evaluate("window.__rpc")] == ["apuracao_editorial_abrir"]      # sem a resposta da pessoa, nada é gravado
        if os.environ.get("FOTO_AND"):
            pg.set_viewport_size({"width": 390, "height": 900}); assert pg.evaluate("document.querySelector('.apurEdBody').scrollWidth <= document.querySelector('.apurEdBody').clientWidth + 1"); pg.locator("details.apurEd").screenshot(path=os.environ["FOTO_AND"])
        br.close()


def test_varios_andamentos_pagina_geral_e_ja_conferido():
    with sync_playwright() as p:
        br, pg = abrir(p); v = lambda n: pg.input_value(f".apurEd [name={n}]")
        tela(pg, andamentos={"processos": [andamento(processo=None, varios_processos=True, andamento=None, prazo=None), andamento(url="https://dados.anm.gov.br/", url_origem="fonte", conferencia="andamento_novo")], "anotado": {}})
        assert v("processo") == "" and "Processo não confirmado" in corpo(pg) and "nada guardado diz a qual" in corpo(pg) and "Mais novo que a última conferência" in corpo(pg)       # com dois, a pessoa escolhe
        pg.click("[data-usar='1']"); assert v("processo") == "830.123/2020" and v("url") == "" and "Abrir a página geral da fonte" in corpo(pg)   # página geral não vale como link da consulta
        pg.click("[data-usar='0']"); assert v("processo") == "" and v("descricao") == "Publicação" and v("prazo") == ""
        br.close()
        br, pg = abrir(p); tela(pg, andamentos={"processos": [andamento(conferencia="ja_conferido")], "anotado": {}})
        assert pg.locator("[data-usar]").count() == 0 and pg.input_value(".apurEd [name=processo]") == ""; br.close()


def test_um_andamento_por_processo_e_busca_no_diario_oficial():
    with sync_playwright() as p:
        br, pg = abrir(p)
        muitos = [andamento(processo=f"830.12{i}/2020", url="https://dados.anm.gov.br/", url_origem="fonte", fora_da_lista=i == 1, atribuicao="nao_confirmada" if i == 1 else "confirmada") for i in range(7)]
        tela(pg, andamentos={"processos": muitos, "anotado": {}})
        assert pg.locator(".apurAnd [data-usar]").count() == 7 and "Mais 2 processos" in corpo(pg) and corpo(pg).count("Processo não confirmado (o ato cita 830.121/2020)") == 1 and "não está na lista de processos do caso" in corpo(pg)
        dou = pg.locator(".apurAnd a", has_text="Buscar no Diário Oficial da União")
        assert dou.count() == 7 and dou.first.get_attribute("href") == "https://www.in.gov.br/consulta/-/buscar/dou?q=%22830.120%2F2020%22&s=todos&exactDate=personalizado&sortType=0&publishFrom=20-12-2026&publishTo=20-12-2026"
        pg.click("[data-usar='2']"); assert pg.input_value(".apurEd [name=processo]") == "830.122/2020" and pg.input_value(".apurEd [name=url]") == ""      # endereço de busca não vira link da consulta
        pg.click("[data-usar='1']"); assert pg.input_value(".apurEd [name=processo]") == ""                                  # não confirmado: a pessoa informa o processo
        if os.environ.get("FOTO_VAR"):
            pg.locator("details.apurEd").screenshot(path=os.environ["FOTO_VAR"])
        br.close()
        br, pg = abrir(p); tela(pg, andamentos={"processos": [andamento(processo="1.217.836", url="https://tce.mg.gov.br/", url_origem="fonte")], "anotado": {}})
        assert "Diário Oficial da União" not in corpo(pg); br.close()                              # só processo da ANM
