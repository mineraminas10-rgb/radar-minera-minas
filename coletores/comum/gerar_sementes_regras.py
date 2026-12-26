"""Gera o SQL que cadastra regras (regras_evento) a partir de cartas/regras/<empresa>.json.

    python coletores/comum/gerar_sementes_regras.py            escreve supabase/migrations_pendentes/*_sementes_*.sql
    python coletores/comum/gerar_sementes_regras.py --conferir só diz se os arquivos estão em dia (código 1 se não)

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
PREFIXO = "20261226_sementes_regras_"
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
    cfg["modulos"] = carta["modulos"]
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
        regras.append({"id": _id(emp, r["carteira"], cfg["chave"], "1"), "nome": r["nome"], "carteira": r["carteira"],
                       "fonte": r.get("fonte") or por_apelido[r["fonte_nova"]]["id"], "tipo_evento": r["tipo_evento"], "config": cfg})
    return fontes, regras


def sql(dados: dict, arquivo: str) -> str:
    emp = dados["empresa"]
    fontes, regras = linhas(dados)
    s = [f"-- Gerado por coletores/comum/gerar_sementes_regras.py a partir de cartas/regras/{arquivo}. Não editar à mão.",
         f"-- Cadastra {len(regras)} regra(s) de {emp}, todas desabilitadas (rascunho). Exige 20261226_regras_por_carteira.sql.",
         "begin;", "do $semente$", "declare v_emp uuid; v_cart uuid; v_fonte uuid;", "begin",
         f"  select id into strict v_emp from public.empresas where slug = {_txt(emp)};"]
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
              f"  values ({_txt(r['id'])}, {_txt(r['nome'])}, v_fonte, v_cart, {_txt(r['tipo_evento'])}, 1, false, 'rascunho',",
              f"          {_json(r['config'])},", "          'Cadastro inicial de 26/12/2026.')", "  on conflict (id) do nothing;"]
    return "\n".join(s + ["end $semente$;", "commit;", ""])


def sql_rollback(dados: dict, arquivo: str) -> str:
    fontes, regras = linhas(dados)
    ids = ", ".join(_txt(r["id"]) for r in regras)
    s = [f"-- Desfaz {PREFIXO}{dados['empresa'].replace('-', '_')}.sql. Não apaga regra que já gerou evento, nota ou foi ativada.",
         "begin;", "do $semente$", "begin",
         f"  if exists (select 1 from public.regras_evento where id in ({ids}) and ativo)",
         f"     or exists (select 1 from public.events where regra_evento_id in ({ids}))",
         f"     or exists (select 1 from public.event_scores where regra_evento_id in ({ids})) then",
         "    raise exception 'rollback_recusado: há regra ativa ou já usada; suspenda a regra em vez de apagar';", "  end if;",
         f"  delete from public.regras_evento where id in ({ids});"]
    for f in fontes:
        s += [f"  delete from public.carteira_fontes where source_id = {_txt(f['id'])};",
              f"  delete from public.sources where id = {_txt(f['id'])} and ativa is false;"]
    return "\n".join(s + ["end $semente$;", "commit;", ""])


def arquivos() -> dict:
    saida = {}
    for caminho in sorted(glob.glob(os.path.join(DIR_REGRAS, "*.json"))):
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
        nome = os.path.basename(caminho)
        base = PREFIXO + dados["empresa"].replace("-", "_")
        saida[f"{base}.sql"] = sql(dados, nome)
        saida[f"{base}_rollback.sql"] = sql_rollback(dados, nome)
    return saida


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Gera o SQL das regras a partir de cartas/regras.")
    ap.add_argument("--conferir", action="store_true")
    a = ap.parse_args(argv)
    atrasados = []
    for nome, texto in arquivos().items():
        caminho = os.path.join(DIR_SQL, nome)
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
