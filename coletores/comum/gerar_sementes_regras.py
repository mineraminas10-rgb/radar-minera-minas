"""Gera o SQL que cadastra regras (regras_evento) a partir de cartas/regras/<empresa>.json.

    python coletores/comum/gerar_sementes_regras.py            escreve supabase/migrations_pendentes/*_sementes_*.sql
    python coletores/comum/gerar_sementes_regras.py --conferir só diz se os arquivos estão em dia (código 1 se não)
    ... --entrada <arquivo.json ou pasta> --saida <pasta>      para sementes guardadas fora deste repositório público

O arquivo pode trazer também `lote` (data no nome do SQL; padrão 20261226), `carteiras_novas` (entram inativas) e
`temas` (entram como rascunho; exigem 20261227_metas_temas_dossies.sql).

Toda regra é validada antes (regras_config.erros_config) e entra desabilitada, como rascunho. A carteira é achada
pelo nome dentro da empresa, e a fonte pelo identificador ou pelo endereço: se algo não existir, o SQL para sem
gravar nada. Rodar o SQL duas vezes não duplica nem altera o que já está lá. Não acessa rede nem banco.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(AQUI))
sys.path.insert(0, AQUI)

import regras_config  # noqa: E402

DIR_REGRAS = os.path.join(RAIZ, "cartas", "regras")
DIR_SQL = os.path.join(RAIZ, "supabase", "migrations_pendentes")
DIR_REGUAS = os.path.join(RAIZ, "cartas", "reguas")
LOTE_PADRAO = "20261226"
ESPACO = uuid.uuid5(uuid.NAMESPACE_URL, "radar-regra/1")


def configuracao(regra: dict) -> dict:
    """Config da regra. Com `carta_base`, copia os valores vigentes da carta (paridade com o que roda hoje)."""
    if "config" in regra:
        return regra["config"]
    carta = regras_config.carta_base(regra["carta_base"])
    cfg = {"schema": regras_config.SCHEMA, "chave": regra["chave"], "adaptador": regra["adaptador"],
           "descricao": regra["descricao"]}
    if "filtro" in carta:
        return {**cfg, "filtro": carta["filtro"]}
    ex = carta["execucao"]
    cfg["execucao"] = {k: ex[k] for k in ("dias_semana", "timeout_minutos", "parametros")}
    if regra.get("parametros"):     # parâmetros do módulo que a carteira define diferente da carta
        cfg["execucao"]["parametros"] = {**ex["parametros"], **regra["parametros"]}
    cfg["modulos"] = carta["modulos"]
    if regra.get("regua"):      # a régua de criticidade vai inteira dentro da regra da carteira
        with open(os.path.join(DIR_REGUAS, f"{regra['regua']}.json"), encoding="utf-8") as f:
            par = json.load(f)
        cfg["modulos"][regra["adaptador"]]["criticidade"] = {
            "versao_regra": par["versao_regra"], "versao_parametros": par["versao_parametros"], "parametros": par}
    for caminho, valor in (regra.get("ajustes_do_modulo") or {}).items():     # bloco do módulo que só esta carteira usa
        alvo, partes = cfg["modulos"][regra["adaptador"]], caminho.split(".")
        for parte in partes[:-1]:
            alvo = alvo[parte]
        alvo[partes[-1]] = valor
    if regra.get("temas"):      # temas já cadastrados na carteira que esta regra cobre
        cfg["temas"] = regra["temas"]
    if regra.get("usa_filtro"):
        cfg["usa_filtro"] = regra["usa_filtro"]
    return cfg


def _txt(v) -> str:
    return "null" if v is None else "'" + str(v).replace("'", "''") + "'"


def _json(v) -> str:
    return _txt(json.dumps(v, ensure_ascii=False, sort_keys=True)) + "::jsonb"


def _id(*partes) -> str:
    return str(uuid.uuid5(ESPACO, "|".join(partes)))


def linhas(dados: dict) -> tuple:
    """(fontes novas, regras) prontas para o SQL; erro de configuração interrompe a geração."""
    emp, fontes, regras = dados["empresa"], [], []
    for apelido, f in (dados.get("fontes_novas") or {}).items():
        carteiras = sorted({r["carteira"] for r in dados["regras"] if r.get("fonte_nova") == apelido})
        fontes.append({"id": _id(emp, "fonte", f["url_base"]), "carteiras": carteiras, **f})
    por_apelido = dict(zip(dados.get("fontes_novas") or {}, fontes))
    for r in dados["regras"]:
        cfg = configuracao(r)
        erros = regras_config.erros_config(cfg)
        if regras_config.tipo_evento_da_config(cfg, r["tipo_evento"]) != r["tipo_evento"]:
            erros.append("tipo_evento diferente do que a configuração grava")
        if erros:
            raise SystemExit(f"{emp}/{cfg.get('chave')}: " + "; ".join(erros))
        regras.append({"id": _id(emp, r["carteira"], cfg["chave"], str(r.get("versao", 1))), "versao": r.get("versao", 1), "nome": r["nome"], "carteira": r["carteira"],
                       "fonte": r.get("fonte") or por_apelido[r["fonte_nova"]]["id"], "tipo_evento": r["tipo_evento"], "config": cfg})
    return fontes, regras


def temas(dados: dict) -> list:
    """Temas e subtemas, pai antes do filho. Tema citado por regra precisa existir na mesma carteira."""
    lista, chaves = dados.get("temas") or [], set()
    for t in lista:
        onde = (t["carteira"], t["chave"])
        crit = t.get("criterios") or {}
        if onde in chaves or not regras_config._RE_CHAVE.match(t["chave"]) or set(crit) - {"termos", "modulos", "tipos_evento"}:
            raise SystemExit(f"tema inválido ou repetido: {onde}")
        if not any(crit.values()) or not 1 <= t["prioridade"] <= 5:
            raise SystemExit(f"tema {onde}: precisa de critério e de prioridade entre 1 e 5")
        if t.get("pai") and (t["carteira"], t["pai"]) not in chaves:
            raise SystemExit(f"tema {onde}: o pai {t['pai']!r} precisa vir antes, na mesma carteira")
        chaves.add(onde)
    if lista:
        for r in dados["regras"]:
            faltam = [c for c in configuracao(r).get("temas") or [] if (r["carteira"], c) not in chaves]
            if faltam:
                raise SystemExit(f"regra {r['nome']}: temas não cadastrados {faltam}")
    return lista


def nome_base(dados: dict) -> str:
    sufixo = "_" + dados["sufixo"] if dados.get("sufixo") else ""
    return f"{dados.get('lote', LOTE_PADRAO)}_sementes_regras_" + dados["empresa"].replace("-", "_") + sufixo


def sql(dados: dict, arquivo: str) -> str:
    emp = dados["empresa"]
    fontes, regras = linhas(dados)
    lote = dados.get("cadastro") or dados.get("lote", LOTE_PADRAO)     # `cadastro`: data real, quando o número do arquivo é outro
    s = [f"-- Gerado por coletores/comum/gerar_sementes_regras.py a partir de cartas/regras/{arquivo}. Não editar à mão.",
         f"-- Cadastra {len(regras)} regra(s) de {emp}, todas desabilitadas (rascunho). Exige 20261226_regras_por_carteira.sql.",
         "begin;", "do $semente$", "declare v_emp uuid; v_cart uuid; v_fonte uuid;", "begin",
         f"  select id into strict v_emp from public.empresas where slug = {_txt(emp)};"]
    for c in dados.get("carteiras_novas") or []:
        s += ["  insert into public.carteiras (id, nome, descricao, ativa, empresa_id)",
              f"  select {_txt(_id(emp, 'carteira', c['nome']))}, {_txt(c['nome'])}, {_txt(c['descricao'])}, false, v_emp",
              f"  where not exists (select 1 from public.carteiras where empresa_id = v_emp and nome = {_txt(c['nome'])});"]
    for f in fontes:
        s += [f"  insert into public.sources (id, nome, url_base, metodo_captura, categoria, escopo, ativa, empresa_id, observacoes)",
              f"  values ({_txt(f['id'])}, {_txt(f['nome'])}, {_txt(f['url_base'])}, {_txt(f['metodo_captura'])}, {_txt(f['categoria'])},",
              f"          {_txt(f['escopo'])}, false, v_emp, 'Fonte de regra em rascunho: ativar só na homologação.')",
              "  on conflict (id) do nothing;"]
        for c in f["carteiras"]:
            s += [f"  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = {_txt(c)};",
                  "  insert into public.carteira_fontes (carteira_id, source_id, finalidade, empresa_id, usar_varredura_inicial)",
                  f"  values (v_cart, {_txt(f['id'])}, 'coleta', v_emp, false) on conflict do nothing;"]
    for r in regras:
        s += [f"  -- {r['carteira']}: {r['nome']}",
              f"  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = {_txt(r['carteira'])};",
              f"  select id into strict v_fonte from public.sources where empresa_id = v_emp and id = {_txt(r['fonte'])};",
              "  insert into public.regras_evento (id, nome, fonte_id, carteira_id, tipo_evento, versao, ativo, status_homologacao, config_json, observacoes)",
              f"  values ({_txt(r['id'])}, {_txt(r['nome'])}, v_fonte, v_cart, {_txt(r['tipo_evento'])}, {r['versao']}, false, 'rascunho',",
              f"          {_json(r['config'])},", f"          {_txt('Cadastro inicial de ' + '/'.join((lote[6:8], lote[4:6], lote[:4])) + '.')})", "  on conflict (id) do nothing;"]
    for t in temas(dados):
        pai = f"(select id from public.carteira_temas where carteira_id = v_cart and chave = {_txt(t['pai'])})" if t.get("pai") else "null"
        s += [f"  select id into strict v_cart from public.carteiras where empresa_id = v_emp and nome = {_txt(t['carteira'])};",
              "  insert into public.carteira_temas (empresa_id, carteira_id, tema_pai_id, chave, nome, descricao, prioridade, situacao, criterios,",
              "                                     meta_eventos_janela, participacao_desejada, intervalo_maximo_horas)",
              f"  values (v_emp, v_cart, {pai}, {_txt(t['chave'])}, {_txt(t['nome'])}, {_txt(t.get('descricao'))}, {t['prioridade']}, 'rascunho',",
              f"          {_json(t['criterios'])}, {t.get('meta_eventos_janela', 'null')}, {t.get('participacao_desejada', 'null')}, {t.get('intervalo_maximo_horas', 72)})",
              "  on conflict (carteira_id, chave) do nothing;"]
    return "\n".join(s + ["end $semente$;", "commit;", ""])


def sql_rollback(dados: dict, arquivo: str) -> str:
    fontes, regras = linhas(dados)
    ids = ", ".join(_txt(r["id"]) for r in regras)
    s = [f"-- Desfaz {nome_base(dados)}.sql. Não apaga regra que já gerou evento, nota ou foi ativada.",
         "begin;", "do $semente$", "begin",
         f"  if exists (select 1 from public.regras_evento where id in ({ids}) and ativo)",
         f"     or exists (select 1 from public.events where regra_evento_id in ({ids}))",
         f"     or exists (select 1 from public.event_scores where regra_evento_id in ({ids})) then",
         "    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';", "  end if;",
         f"  delete from public.regras_evento where id in ({ids});"]
    for f in fontes:
        s += [f"  delete from public.carteira_fontes where source_id = {_txt(f['id'])};",
              f"  delete from public.sources where id = {_txt(f['id'])} and ativa is false;"]
    for t in reversed(temas(dados)):   # filho antes do pai; tema já ativado fica
        s += [f"  delete from public.carteira_temas t using public.carteiras c, public.empresas e where c.id = t.carteira_id and e.id = c.empresa_id",
              f"    and e.slug = {_txt(dados['empresa'])} and c.nome = {_txt(t['carteira'])} and t.chave = {_txt(t['chave'])} and t.situacao = 'rascunho' and t.versao = 1;"]
    for c in dados.get("carteiras_novas") or []:
        s += [f"  delete from public.carteiras where id = {_txt(_id(dados['empresa'], 'carteira', c['nome']))} and ativa is false;"]
    return "\n".join(s + ["end $semente$;", "commit;", ""])


def arquivos(entrada: str = DIR_REGRAS) -> dict:
    saida = {}
    for caminho in sorted(glob.glob(os.path.join(entrada, "*.json"))) if os.path.isdir(entrada) else [entrada]:
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
        nome = os.path.basename(caminho)
        base = nome_base(dados)
        saida[f"{base}.sql"] = sql(dados, nome)
        saida[f"{base}_rollback.sql"] = sql_rollback(dados, nome)
    return saida


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gera o SQL das regras a partir de cartas/regras.")
    ap.add_argument("--conferir", action="store_true")
    ap.add_argument("--entrada", default=DIR_REGRAS, help="arquivo ou pasta de sementes")
    ap.add_argument("--saida", default=DIR_SQL, help="pasta dos arquivos SQL")
    a = ap.parse_args(argv)
    atrasados = []
    for nome, texto in arquivos(a.entrada).items():
        caminho = os.path.join(a.saida, nome)
        atual = open(caminho, encoding="utf-8").read() if os.path.exists(caminho) else None
        if atual == texto:
            continue
        atrasados.append(nome)
        if not a.conferir:
            with open(caminho, "w", encoding="utf-8") as f:
                f.write(texto)
            print(f"escrito {nome} ({len(texto)} caracteres)")
    if a.conferir and atrasados:
        print("desatualizados: " + ", ".join(atrasados))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
