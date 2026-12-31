"""Banco em memória para testes: guarda, filtra e devolve linhas como o cliente do Supabase. Não é usado na coleta."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

UNICAS = {"events": [("empresa_id", "id_evento")], "documentos": [("empresa_id", "url", "hash_documento")]}

# Listas fechadas do banco real: valor fora delas é recusado lá (22P02), então aqui também.
LISTAS = {
    ("events", "modulo"): {None, "M1_licenciamento", "M2_intervencao", "M3_autos_infracao", "M4_tacs", "M5_audiencias_eia_rima", "M6_outorgas", "M7_copam_cmi",
                           "M8_varredura_final", "M9A_anm_movimentacoes", "M8_acidentes_ambientais"},
    ("events", "status_editorial"): {"novo", "em_apuracao", "pronto_para_publicar", "publicado", "arquivado", "descartado", "rascunho", "pendente", "liberado_para_pre_release"},
    ("evidencias", "tipo_afirmacao"): {"fato", "alegacao_empresa", "entendimento_orgao", "decisao", "inferencia", "nao_localizado"},
}


class Consulta:
    def __init__(self, banco, tabela):
        self.banco, self.tabela, self.filtros, self.faixa, self.ordem = banco, tabela, [], None, None
        self.acao, self.dados, self.conflito = "select", None, None

    def select(self, *_, **__):
        return self

    def eq(self, c, v):
        self.filtros.append(lambda x: x.get(c) == v)
        return self

    def neq(self, c, v):
        self.filtros.append(lambda x: x.get(c) != v)
        return self

    def is_(self, c, _nulo):
        self.filtros.append(lambda x: x.get(c) is None)
        return self

    def in_(self, c, vs):
        self.filtros.append(lambda x: x.get(c) in vs)
        return self

    def gte(self, c, v):
        self.filtros.append(lambda x: x.get(c) is not None and str(x[c]) >= str(v))
        return self

    def like(self, c, molde):
        partes = [p for p in molde.split("%") if p]
        self.filtros.append(lambda x: all(p in str(x.get(c) or "") for p in partes))
        return self

    def order(self, c, desc=False):
        self.ordem = (c, desc)
        return self

    def limit(self, n):
        self.faixa = (0, n - 1)
        return self

    def range(self, a, b):
        self.faixa = (a, b)
        return self

    def insert(self, d):
        self.acao, self.dados = "insert", d
        return self

    def update(self, d):
        self.acao, self.dados = "update", d
        return self

    def upsert(self, d, on_conflict=None):
        self.acao, self.dados, self.conflito = "upsert", d, on_conflict
        return self

    def _incluir(self, linhas, d):
        for (tabela, coluna), aceitos in LISTAS.items():
            if tabela == self.tabela and coluna in d and d[coluna] not in aceitos:
                raise RuntimeError(f"22P02: {coluna} não aceita {d[coluna]!r}")
        for chave in UNICAS.get(self.tabela, []):
            if any(all(x.get(c) == d.get(c) for c in chave) for x in linhas):
                raise RuntimeError(f"duplicate key em {self.tabela}")
        nova = {"id": str(uuid.uuid4()), "created_at": datetime.now(timezone.utc).isoformat(), **d}
        linhas.append(nova)
        self.banco.gravadas.append((self.tabela, nova))
        return nova

    def execute(self):
        linhas = self.banco.tabelas.setdefault(self.tabela, [])
        achadas = [x for x in linhas if all(f(x) for f in self.filtros)]
        if self.acao == "insert":
            lote = self.dados if isinstance(self.dados, list) else [self.dados]
            achadas = [self._incluir(linhas, d) for d in lote]
        elif self.acao == "update":
            for x in achadas:
                self.banco.alteradas.append((self.tabela, x["id"], dict(self.dados)))
                x.update(self.dados)
        elif self.acao == "upsert":
            chave = (self.conflito or "id").split(",")
            igual = next((x for x in linhas if all(x.get(c) == self.dados.get(c) for c in chave)), None)
            if igual:
                igual.update(self.dados)
            achadas = [igual or self._incluir(linhas, self.dados)]
        else:
            if self.ordem:
                achadas.sort(key=lambda x: str(x.get(self.ordem[0]) or ""), reverse=self.ordem[1])
            if self.faixa:
                achadas = achadas[self.faixa[0]:self.faixa[1] + 1]
        return SimpleNamespace(data=[dict(x) for x in achadas])


class Banco:
    def __init__(self, **tabelas):
        self.tabelas = {t: [dict(x) for x in ls] for t, ls in tabelas.items()}
        self.gravadas, self.alteradas, self.funcoes = [], [], {}

    def table(self, nome):
        return Consulta(self, nome)

    def rpc(self, nome, parametros=None):
        if nome not in self.funcoes:
            raise RuntimeError(f"PGRST202: Could not find the function {nome}")
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=self.funcoes[nome](**(parametros or {}))))

    def linhas(self, nome):
        return self.tabelas.get(nome, [])
