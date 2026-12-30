"""Painel ADMIN > Piloto IA: coluna de atualidade e prompt V6 (texto na carteira). Supabase simulado, sem rede e sem IA."""
from playwright.sync_api import sync_playwright
from test_operacao_assistida import abrir, execs, preparar

ATUALIDADE = """() => {
  const antes = sb.functions.invoke;
  sb.functions.invoke = async (nome, o) => {
    const r = await antes(nome, o);
    if (o.body.acao === 'elegibilidade') r.data.itens.forEach((x, i) => {
      x.atualidade = [{classe:'fato_novo', data_fato:'2026-12-17', dias:12}, {classe:'desdobramento', data_fato:'2026-12-01', dias:28, data_anterior:'2024-05-02'}, {classe:'historico', data_fato:'2024-02-01', dias:1062}, null][i];
      if (i === 2) { x.elegivel = false; x.motivos_dispensa = ['fato_historico']; } });
    return r; };
}"""


def test_mostra_a_classe_e_barra_o_historico():
    with sync_playwright() as p:
        br, pg = abrir(p); preparar(pg, total=4, eleg=4)
        pg.evaluate(ATUALIDADE); pg.evaluate("adminPiloto()"); pg.wait_for_timeout(200)
        linhas = pg.evaluate("[...document.querySelectorAll('input[data-pil]')].map(i => [i.dataset.pil.slice(-1), i.disabled, i.closest('tr').textContent, i.closest('tr').cells.length])")
        por = {n: (travado, txt, cols) for n, travado, txt, cols in linhas}
        assert 'Fato novo' in por['0'][1] and '17/12/2026' in por['0'][1] and not por['0'][0]
        assert 'Desdobramento' in por['1'][1] and 'anterior em 02/05/2024' in por['1'][1] and not por['1'][0]
        assert por['2'][0] and 'Histórico' in por['2'][1] and 'mais antigo que a janela da carteira' in por['2'][1]
        assert {c for _, _, c in por.values()} == {6}
        br.close()


def test_pede_a_v6_e_nao_manda_texto():
    with sync_playwright() as p:
        br, pg = abrir(p); preparar(pg, total=3, eleg=3, marca=False)
        for i in range(3):
            pg.evaluate(f"document.querySelectorAll('input[data-pil]')[{i}].click()")
        pg.check('#pilOk'); pg.fill('#pilDigite', 'CONFIRMO'); pg.click('#pilRodar'); pg.wait_for_timeout(600)
        corpos = [c['body'] for c in execs(pg)]
        assert len(corpos) == 3 and all(b['prompt'].endswith('_ANALISE_EDITORIAL_V6') for b in corpos)
        assert all('payload' not in b and 'pre_ia' not in b and 'instructions' not in b for b in corpos)
        br.close()
