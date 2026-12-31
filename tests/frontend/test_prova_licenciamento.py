"""Card da fila: marcação da prova do impacto no licenciamento. Supabase simulado, sem rede e sem IA."""
import os
from playwright.sync_api import sync_playwright
from test_fila_editorial import FINAL, abrir, carregar

DOCS = [{"id": "d1", "url": "https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/a.pdf", "tipo": "parecer_tecnico", "data_documento": "2026-11-19"},
        {"id": "d2", "url": "https://sistemas.meioambiente.mg.gov.br/licenciamento/uploads/b.pdf", "tipo": "certificado_de_licenca", "data_documento": None}]
RPC = """([docs, homologada]) => {
  window.__rpc = []; window.__marcas = [];
  const nota = () => { const m = window.__marcas.some(x => x.ocorrencia === 'constatado');
    return { situacao: m ? 'comprovado' : 'a_apurar', pontos: m ? 65 : 0, prioridade: m ? 'B' : 'D', pontos_do_grau: m ? 65 : 0, ajuste: 0, regra_homologada: homologada, gravada: m && homologada, motivo: homologada ? undefined : 'prévia: a regra desta carteira ainda não foi homologada' }; };
  sb.rpc = async (nome, args) => { window.__rpc.push({ nome, args });
    if (docs === null) return { data: null, error: { code: 'PGRST202', message: 'x' } };
    if (nome === 'licenciamento_prova_registrar') { if (args.p_trecho.includes('recusar')) return { data: null, error: { message: 'este documento não serve de prova' } };
      window.__marcas.push({ id: 'm1', documento_id: args.p_documento_id, pagina: args.p_pagina, trecho: args.p_trecho, ocorrencia: args.p_ocorrencia, do_empreendimento: args.p_do_empreendimento, novidade: args.p_novidade, tipo: args.p_tipo, grau: args.p_grau }); return { data: { id: 'm1', nota: nota() }, error: null }; }
    if (nome === 'licenciamento_prova_retirar') { window.__marcas = []; return { data: { nota: nota() }, error: null }; }
    if (nome === 'licenciamento_nota_aplicar') return { data: nota(), error: null };
    return { data: { documentos: docs, marcacoes: window.__marcas, nota: nota() }, error: null }; };
}"""


def tela(pg, docs=DOCS, homologada=False, master=True, tipo="licenca_ambiental_mineracao"):
    carregar(pg, [dict(k=1, titulo='Anex', score=FINAL(70)), dict(k=2, titulo='Outro', score=FINAL(60))], master=master)
    pg.evaluate("t => { filaData.find(x => x.event.titulo_fato === 'Anex').event.tipo_evento = t; renderFila(); }", tipo)
    pg.evaluate(RPC, [docs, homologada])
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
