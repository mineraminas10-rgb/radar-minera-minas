"""Coletor único: aciona cada carta separadamente.

A carta diz qual módulo coletar (M6, M8, M9A), se está ativa, em que dias roda e com quais parâmetros
(seção `execucao`). Este arquivo só lê a carta e chama o main.py do módulo em um processo separado:
os módulos têm arquivos com o mesmo nome (signals.py, scoring.py...) e não podem dividir um processo.

Comandos (a partir da raiz do repositório):
    python coletores/coletor.py planejar --empresas MINERAMINAS [--data AAAA-MM-DD]
        Lista, em JSON, as combinações empresa x carta que rodam na data (padrão: hoje em Brasília).
        Com GITHUB_OUTPUT definido, grava também `matriz=<json>` para o workflow.
    python coletores/coletor.py modulo --carta outorgas-agua [--empresa MINERAMINAS] [--campo pasta]
        Mostra um dado técnico do módulo da carta (pasta, pacotes_sistema, testes) para o workflow.
    python coletores/coletor.py rodar --carta outorgas-agua [--empresa MINERAMINAS] [--ambiente piloto]
                                      [--ajustes '{"limite": 3}'] [--simular]
        Valida as cartas, monta a linha de comando a partir da carta e roda o módulo.
        --simular só mostra o que rodaria, sem chamar nada.
        Com RADAR_REGRAS_ORIGEM=supabase, se a empresa tem regra homologada e ligada para o módulo, coleta por ela no
        lugar da carta (o caso novo nasce vinculado à regra). Sem regra, ou com a variável em `carta`, nada muda.

    python coletores/coletor.py planejar-regras [--empresas minera-minas] [--data AAAA-MM-DD]
    python coletores/coletor.py rodar-regras [--empresas ...] [--regra CHAVE] [--captura ID] [--simular]
                                             [--incluir-em-homologacao]
        Caminho novo, orientado pelas carteiras: empresas, carteiras, regras e fontes vêm do Supabase
        (comum/orquestrador.py). Só roda com RADAR_REGRAS_ORIGEM=supabase; planejar e --simular são livres.
        --incluir-em-homologacao traz também regras desligadas, e só vale com --simular.

    python coletores/coletor.py enriquecer --empresas minera-minas [--desde AAAA-MM-DD] [--limite 50] [--gravar]
        Monta o dossiê dos eventos criados ou com prova nova desde a data (padrão: ontem). Usa só o que já está no banco:
        não acessa fonte e não usa IA. Sem --gravar, só mostra. Com --gravar exige RADAR_REGRAS_ORIGEM=supabase.

Cartas da empresa: cartas/<empresa em minúsculas>/ se ela tiver cartas de coleta (schema radar-carta/1 com
seção execucao); senão a carta-base (cartas/base). As cartas editoriais (cartas/mineraminas/) não contam.
`planejar` não acessa rede nem banco. `rodar` só lê o banco com RADAR_REGRAS_ORIGEM=supabase; os comandos de regras sempre leem.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
COMUM = os.path.join(AQUI, "comum")
DIR_CARTAS = os.path.join(RAIZ, "cartas")
if COMUM not in sys.path:
    sys.path.insert(0, COMUM)

from registro_modulos import DIAS_SEMANA, MODULOS, erros_execucao  # noqa: E402

BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019


class ErroColetor(RuntimeError):
    pass


def _tem_cartas_de_coleta(diretorio: str) -> bool:
    """A pasta tem ao menos uma carta de coleta (schema radar-carta/1 com seção execucao)?

    As cartas editoriais (radar-carta-editorial/1, ex.: cartas/mineraminas/) não acionam coleta e não contam."""
    for nome in os.listdir(diretorio):
        if not nome.endswith(".json"):
            continue
        try:
            with open(os.path.join(diretorio, nome), encoding="utf-8") as f:
                carta = json.load(f)
        except (OSError, ValueError):
            return True  # carta quebrada: deixa a validação bloquear, em vez de cair na carta-base sem avisar
        if isinstance(carta, dict) and carta.get("schema") == "radar-carta/1" and "execucao" in carta:
            return True
    return False


def pasta_cartas(empresa: Optional[str]) -> str:
    """Pasta de cartas de coleta da empresa, ou a carta-base quando a empresa ainda não tem as suas."""
    if empresa:
        propria = os.path.join(DIR_CARTAS, empresa.strip().lower())
        if os.path.isdir(propria) and _tem_cartas_de_coleta(propria):
            return propria
    return os.path.join(DIR_CARTAS, "base")


def ler_carta(diretorio: str, tema: str) -> dict:
    caminho = os.path.join(diretorio, f"{tema}.json")
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ErroColetor(f"carta {tema!r} não encontrada em {diretorio}") from None
    except ValueError as e:
        raise ErroColetor(f"carta {tema!r} com JSON inválido: {e}") from None


def cartas_de_coleta(diretorio: str) -> Dict[str, dict]:
    """Cartas da pasta que têm seção `execucao` (as que acionam um módulo)."""
    saida = {}
    for nome in sorted(os.listdir(diretorio)):
        if nome.endswith(".json"):
            carta = ler_carta(diretorio, nome[:-5])
            if isinstance(carta.get("execucao"), dict):
                saida[carta.get("tema") or nome[:-5]] = carta
    return saida


def hoje_brasilia() -> date:
    return datetime.now(BRASILIA).date()


def planejar(empresas: List[str], dia: date) -> List[dict]:
    """Combinações empresa x carta que rodam em `dia`. Carta inválida interrompe o plano todo."""
    sigla_dia = DIAS_SEMANA[dia.weekday()]
    matriz = []
    for empresa in empresas:
        diretorio = pasta_cartas(empresa)
        for tema, carta in cartas_de_coleta(diretorio).items():
            erros = erros_execucao(tema, carta)
            if erros:
                raise ErroColetor("; ".join(erros))
            ex = carta["execucao"]
            if not ex["ativa"] or sigla_dia not in ex["dias_semana"]:
                continue
            matriz.append({
                "empresa": empresa,
                "carta": tema,
                "modulo": ex["modulo"],
                "timeout_minutos": ex["timeout_minutos"],
            })
    return matriz


def linha_de_comando(carta: dict, ambiente: str, ajustes: Optional[dict] = None) -> List[str]:
    """Argumentos do main.py do módulo a partir da carta (e de ajustes manuais, se houver)."""
    ex = carta["execucao"]
    mod = MODULOS[ex["modulo"]]
    valores = dict(ex.get("parametros") or {})
    for k, v in (ajustes or {}).items():
        if k not in mod["parametros"] and k not in mod["chaves"]:
            raise ErroColetor(f"ajuste {k!r} não existe para {ex['modulo']} "
                              f"(aceitos: {sorted(mod['parametros']) + sorted(mod['chaves'])})")
        valores[k] = v
    args = ["--ambiente", ambiente] + list(mod["argumentos_fixos"])
    for k in sorted(valores):
        v = valores[k]
        if k in mod["chaves"]:
            if v is True or str(v).lower() in ("sim", "true"):
                args.append(mod["chaves"][k])
            continue
        if v is None or v == "":
            continue
        opcao, tipo = mod["parametros"][k]
        try:
            v = tipo(v)
        except (TypeError, ValueError):
            raise ErroColetor(f"{k}: valor {v!r} não é {tipo.__name__}") from None
        args += [opcao, str(v)]
    return args


def _validar_cartas(diretorio: str) -> None:
    import validar_cartas
    erros = validar_cartas.validar(diretorio)
    if erros:
        raise ErroColetor("cartas bloqueadas: " + "; ".join(erros))


def _banco():
    from supabase import create_client
    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])


def pela_regra_da_carteira(modulo: str, ambiente: str, dia: date, sb=None) -> Optional[int]:
    """Com RADAR_REGRAS_ORIGEM=supabase e regra homologada e ligada para o módulo nesta empresa, a rodada diária coleta por
    ela, no lugar da carta: o caso novo nasce com carteira, regra e versão. As duas coletas nunca rodam juntas, porque a
    carta criaria o caso sem vínculo e a regra, que preserva o que já existe, não o completaria depois.
    None = não há regra: vale a carta. Regra ligada com defeito avisa e também deixa a carta coletar, para não perder fato."""
    empresa_id = os.environ.get("RADAR_EMPRESA_ID")
    if origem_das_regras() != "supabase" or not empresa_id:
        return None
    import orquestrador
    import regras_config
    sb = sb or _banco()
    c = regras_config.carregar(sb, [empresa_id])
    regras = [r for r in c.regras if r.adaptador == modulo]
    if not regras:
        for i in c.invalidas:
            print(f"::warning::[coletor] {modulo} segue pela carta; regra com defeito: {i.get('rotulo') or i.get('empresa')}: {'; '.join(i['erros'])}")
        return None
    print(f"[coletor] {modulo}: coleta pela regra da carteira, no lugar da carta: " + ", ".join(r.rotulo for r in regras))
    saida = orquestrador.rodar(sb, dia, ambiente, linha_de_comando, [empresa_id], chamar=subprocess.run, adaptador=modulo)
    print(json.dumps({k: saida[k] for k in ("manifesto", "resultados")}, ensure_ascii=False, indent=2, default=str))
    return 1 if any(r["status"] == "falha" for r in saida["resultados"]) else 0


def rodar(tema: str, empresa: Optional[str], ambiente: str, ajustes: Optional[dict], simular: bool, sb=None) -> int:
    diretorio = pasta_cartas(empresa)
    _validar_cartas(diretorio)
    carta = ler_carta(diretorio, tema)
    erros = erros_execucao(tema, carta)
    if erros:
        raise ErroColetor("; ".join(erros))
    ex = carta["execucao"]
    if not ex["ativa"]:
        print(f"[coletor] carta {tema} está inativa: nada a coletar.")
        return 0
    if not simular and not ajustes:     # rodada com ajustes é pedido pontual de uma pessoa sobre a carta
        codigo = pela_regra_da_carteira(ex["modulo"], ambiente, hoje_brasilia(), sb)
        if codigo is not None:
            return codigo
    mod = MODULOS[ex["modulo"]]
    pasta = os.path.join(AQUI, mod["pasta"])
    args = linha_de_comando(carta, ambiente, ajustes)
    env = dict(os.environ, RADAR_CARTAS_DIR=diretorio, PYTHONUNBUFFERED="1")
    passos = []
    if mod["preparar"]:
        passos.append((list(mod["preparar"]), dict(env, **mod["preparar_env"])))
    passos.append(([sys.executable, mod.get("programa", "main.py")] + args, env))
    print(f"[coletor] empresa={empresa or '-'} carta={tema} módulo={ex['modulo']} cartas={diretorio}")
    for cmd, env_passo in passos:
        if cmd[0] == "python":
            cmd = [sys.executable] + cmd[1:]
        print(f"[coletor] {mod['pasta']}$ python {' '.join(cmd[1:])}", flush=True)
        if simular:
            continue
        r = subprocess.run(cmd, cwd=pasta, env=env_passo)
        if r.returncode != 0:
            print(f"[coletor] carta {tema}: passo falhou (código {r.returncode}).")
            return r.returncode
    return 0


def origem_das_regras() -> str:
    """carta (padrão, comportamento atual) ou supabase (regras das carteiras). Voltar atrás é trocar a variável."""
    v = (os.environ.get("RADAR_REGRAS_ORIGEM") or "carta").strip().lower()
    if v not in ("carta", "supabase"):
        raise ErroColetor(f"RADAR_REGRAS_ORIGEM={v!r} (aceitos: carta, supabase)")
    return v


def comando_regras(a, sb=None) -> int:
    import orquestrador
    if a.comando == "rodar-regras" and not a.simular and origem_das_regras() != "supabase":
        raise ErroColetor("a coleta pelas regras das carteiras está desligada (RADAR_REGRAS_ORIGEM=carta); "
                          "use --simular ou ligue a origem supabase depois da homologação")
    if sb is None:
        sb = _banco()
    dia = date.fromisoformat(a.data) if a.data else hoje_brasilia()
    empresas = [e for e in a.empresas.replace(",", " ").split() if e] or None
    status = ("em_homologacao", "rascunho") if a.incluir_em_homologacao else ()
    if a.comando == "planejar-regras":
        conjunto = orquestrador.conjunto_do_dia(sb, dia, empresas, status)
        decisoes = []
        if a.agora and not status:  # a matriz só traz o que está na vez; sem isto, o dia inteiro
            conjunto.regras, decisoes = orquestrador.agendar(sb, conjunto, datetime.now(timezone.utc), a.forcar)
        saida = {**orquestrador.plano(conjunto), "agenda": decisoes}
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                f.write(f"matriz={json.dumps(saida['capturas'], ensure_ascii=False)}\n")
        falhou = False
    else:
        saida = orquestrador.rodar(sb, dia, a.ambiente, linha_de_comando, empresas, a.captura, a.regra, a.simular, status,
                                   agora=None if a.data else datetime.now(timezone.utc), forcar=a.forcar)
        falhou = any(r["status"] == "falha" for r in saida["resultados"])
    print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
    for i in saida["invalidas"]:  # configuração inválida nunca passa em silêncio
        print(f"::warning::[regras] {i.get('rotulo') or i.get('empresa')}: {'; '.join(i['erros'])}")
    return 1 if falhou or saida["invalidas"] else 0


def comando_enriquecer(a, sb=None) -> int:
    import enriquecimento
    if a.gravar and origem_das_regras() != "supabase":
        raise ErroColetor("gravar dossiês exige RADAR_REGRAS_ORIGEM=supabase")
    if sb is None:
        sb = _banco()
    desde = date.fromisoformat(a.desde) if a.desde else hoje_brasilia() - timedelta(days=1)
    pedidas = {e.lower() for e in a.empresas.replace(",", " ").split()}
    empresas = [e for e in sb.table("empresas").select("*").eq("ativa", True).execute().data if {str(e["id"]), e["slug"]} & pedidas]
    if not empresas:
        raise ErroColetor("nenhuma empresa ativa com esse nome")
    saida = [enriquecimento.rodar(sb, e, desde, a.limite, a.gravar) for e in empresas]
    print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
    return 1 if any(x["erros"] for x in saida) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Coletor único: aciona cada carta separadamente.")
    sub = ap.add_subparsers(dest="comando", required=True)
    p = sub.add_parser("planejar")
    p.add_argument("--empresas", required=True, help="siglas separadas por vírgula ou espaço (ex.: MINERAMINAS)")
    p.add_argument("--data", default=None, help="AAAA-MM-DD (padrão: hoje em Brasília)")
    m = sub.add_parser("modulo")
    m.add_argument("--carta", required=True)
    m.add_argument("--empresa", default=None)
    m.add_argument("--campo", default="pasta", choices=["pasta", "pacotes_sistema", "testes", "modulo"])
    r = sub.add_parser("rodar")
    r.add_argument("--carta", required=True)
    r.add_argument("--empresa", default=None)
    r.add_argument("--ambiente", default="piloto", choices=["piloto", "homologacao", "producao"])
    r.add_argument("--ajustes", default="", help='JSON com parâmetros desta rodada, ex.: {"limite": 3}')
    r.add_argument("--simular", action="store_true", help="só mostra o que rodaria")
    for nome in ("planejar-regras", "rodar-regras"):
        q = sub.add_parser(nome)
        q.add_argument("--empresas", default="", help="ids ou slugs (vazio = todas as empresas ativas)")
        q.add_argument("--data", default=None)
        q.add_argument("--forcar", action="store_true", help="lê de novo a fonte que já foi lida nesta ronda")
        if nome == "planejar-regras":
            q.add_argument("--agora", action="store_true", help="só as regras cuja ronda está aberta neste momento")
        q.add_argument("--incluir-em-homologacao", action="store_true", help="traz regras desligadas; só para simular")
        if nome == "rodar-regras":
            q.add_argument("--ambiente", default="piloto", choices=["piloto", "homologacao", "producao"])
            q.add_argument("--captura", default=None, help="só a captura com este identificador (ver planejar-regras)")
            q.add_argument("--regra", default=None, help="só a regra com esta chave ou id")
            q.add_argument("--simular", action="store_true", help="lê e avalia, mas não grava")
    q = sub.add_parser("enriquecer")
    q.add_argument("--empresas", required=True, help="ids ou slugs")
    q.add_argument("--desde", default=None, help="AAAA-MM-DD (padrão: ontem)")
    q.add_argument("--limite", type=int, default=50)
    q.add_argument("--gravar", action="store_true", help="grava versões novas do dossiê; sem isto só mostra")
    a = ap.parse_args(argv)
    try:
        if a.comando == "enriquecer":
            return comando_enriquecer(a)
        if a.comando in ("planejar-regras", "rodar-regras"):
            return comando_regras(a)
        if a.comando == "planejar":
            empresas = [e for e in a.empresas.replace(",", " ").split() if e]
            dia = date.fromisoformat(a.data) if a.data else hoje_brasilia()
            matriz = planejar(empresas, dia)
            texto = json.dumps(matriz, ensure_ascii=False)
            print(texto)
            if os.environ.get("GITHUB_OUTPUT"):
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
                    f.write(f"matriz={texto}\n")
            return 0
        if a.comando == "modulo":
            carta = ler_carta(pasta_cartas(a.empresa), a.carta)
            erros = erros_execucao(a.carta, carta)
            if erros:
                raise ErroColetor("; ".join(erros))
            nome = carta["execucao"]["modulo"]
            valor = nome if a.campo == "modulo" else MODULOS[nome][a.campo]
            print(" ".join(valor) if isinstance(valor, list) else valor)
            return 0
        ajustes = json.loads(a.ajustes) if a.ajustes.strip() else None
        if ajustes is not None and not isinstance(ajustes, dict):
            raise ErroColetor("--ajustes precisa ser um objeto JSON")
        return rodar(a.carta, a.empresa, a.ambiente, ajustes, a.simular)
    except (ErroColetor, ValueError) as e:
        print(f"[coletor] BLOQUEADO: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
