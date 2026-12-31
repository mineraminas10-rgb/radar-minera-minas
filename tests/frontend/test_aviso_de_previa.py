"""Descarte com aviso de regra em prévia: aparece separado no card e tem filtro próprio. Supabase simulado, sem rede."""
from playwright.sync_api import sync_playwright
from test_fila_editorial import FINAL, abrir, carregar

MOTIVO = "Sem vínculo minerário: nenhum produto identificado. Regra M8-PRODUTO-V1.3."
PREVIA = " Prévia: com a regra de causa desconhecida ligada, iria para apuração (efeito: mortandade de peixes (indício fraco))."


def test_aviso_separado_e_filtro_da_revisao_dos_descartes():
    with sync_playwright() as p:
        br, pg = abrir(p)
        carregar(pg, [dict(k=1, titulo="Com aviso", score=FINAL(0)), dict(k=2, titulo="Sem aviso", score=FINAL(0))], master=True)
        pg.evaluate("""([m, x]) => { filaData.forEach(i => { const c = i.event.titulo_fato.includes('Com aviso');
            i.event.status_editorial = 'descartado'; i.event.status_enriquecimento = m + (c ? x : ''); }); }""", [MOTIVO, PREVIA])
        ver = lambda: pg.evaluate("filaData.filter(passaFiltro).map(i => i.event.titulo_fato)")
        assert ver() == []                                       # descartado continua fora da fila comum
        pg.evaluate("document.getElementById('fStatus').value = 'descartado'"); assert len(ver()) == 2
        pg.evaluate("document.getElementById('fStatus').value = 'descartado_previa'"); assert len(ver()) == 1 and "Com aviso" in ver()[0]
        r = pg.evaluate("filaData.map(i => [motivoSaidaDaFila(i.event).texto, avisoDePrevia(i.event)])")
        assert all(m == MOTIVO for m, _ in r) and sorted(bool(a) for _, a in r) == [False, True]
        pg.evaluate("renderFila()"); t = pg.text_content("#filaWrap") if pg.query_selector("#filaWrap") else pg.text_content("body")
        assert "Regra em prévia:" in t and "indício fraco" in t and "O caso continua descartado." in t
        pg.evaluate("filaData.forEach(i => { i.event.status_editorial = 'em_apuracao'; })"); assert ver() == []   # devolvido à apuração, o aviso some
        br.close()
