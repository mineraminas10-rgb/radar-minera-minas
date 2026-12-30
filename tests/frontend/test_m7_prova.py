"""Painel ADMIN > Piloto IA: registro da prova do item do Copam (M7). Supabase simulado, sem rede e sem IA."""
from playwright.sync_api import sync_playwright
from test_operacao_assistida import abrir, execs, preparar

M7 = """(docs) => {
  window.__evs[0].modulo = 'M7_copam_cmi'; window.__rpc = [];
  const antes = sb.functions.invoke;
  sb.functions.invoke = async (nome, o) => { const r = await antes(nome, o);
    if (o.body.acao === 'elegibilidade') Object.assign(r.data.itens.find(x => x.event_id === window.__evs[0].id), window.__provado
      ? { elegivel: true, motivos_dispensa: [] } : { elegivel: false, motivos_dispensa: ['bloqueado_por_falta_de_documento'] });
    return r; };
  sb.rpc = async (nome, args) => { window.__rpc.push({ nome, args });
    if (nome === 'm7_documentos_do_item') return docs === null ? { data: null, error: { code: 'PGRST202', message: 'x' } } : { data: docs, error: null };
    if (args.p_identificacao.includes('8513')) return { data: null, error: { message: 'o trecho de identificação não cita o processo 116/2024' } };
    window.__provado = true; return { data: 'ev-1', error: null }; };
}"""
DOC = [{"id": "d1", "url": "https://sistemas.meioambiente.mg.gov.br/reunioes/uploads/a.pdf", "tipo": "documento_item_pauta", "data_documento": None, "provas": 0}]


def tela(pg, docs):
    preparar(pg, total=3, eleg=3); pg.evaluate(M7, docs); pg.evaluate("adminPiloto()"); pg.wait_for_selector("[data-m7prova]"); pg.click("[data-m7prova]")


def test_registra_a_prova_e_so_entao_o_item_fica_selecionavel():
    with sync_playwright() as p:
        br, pg = abrir(p); tela(pg, DOC); pg.wait_for_selector("form [name=trecho]")
        assert pg.locator("[data-m7prova]").count() == 1        # só o item do Copam sem prova
        assert pg.get_attribute("form [name=abrir]", "href") == DOC[0]["url"]
        trava = "document.querySelector('input[data-pil=\"' + window.__evs[0].id + '\"]').disabled"
        assert pg.evaluate(trava) is True
        pg.fill("[name=data]", "2026-11-11"); pg.fill("[name=pagina]", "p. 1"); pg.fill("[name=ident]", "PA SLA 8513/2026")
        pg.fill("[name=trecho]", "Licenciamento Ambiental 116/2024 Sugestão de Deferimento"); pg.click("form:has([name=trecho]) button[type=submit]"); pg.wait_for_timeout(100)
        assert "não cita o processo 116/2024" in pg.text_content("form:has([name=trecho]) [role=status]") and pg.evaluate(trava) is True
        pg.fill("[name=ident]", "PA SLA: 116/2024"); pg.click("form:has([name=trecho]) button[type=submit]"); pg.wait_for_function("!document.querySelector('[data-m7prova]')")
        assert pg.evaluate(trava) is False
        enviado = pg.evaluate("window.__rpc.at(-1)")
        assert enviado["nome"] == "m7_prova_do_item_registrar" and enviado["args"]["p_campo"] == "parecer_item_material" and enviado["args"]["p_data_documento"] == "2026-11-11"
        assert execs(pg) == []                                  # registrar prova nunca chama a IA
        br.close()


def test_sem_documento_ou_sem_instalacao_diz_o_motivo():
    for docs, frase in (([], "Só a pauta não prova"), (None, "ainda não foi instalado")):
        with sync_playwright() as p:
            br, pg = abrir(p); tela(pg, docs); pg.wait_for_timeout(100)
            assert frase in pg.evaluate("document.querySelector('[data-m7prova]').parentElement.textContent")
            br.close()
