"""Cliente mínimo com a forma do supabase-py, falando com o Postgres temporário do teste como service_role.
Cada execute() é uma transação própria, como em produção: é o que faz valer a gravação atômica da RPC."""
import os
from types import SimpleNamespace

import psycopg2
from psycopg2 import sql
from psycopg2.extras import Json, RealDictCursor, register_uuid

psycopg2.extensions.register_adapter(dict, Json)
psycopg2.extensions.register_type(psycopg2.extensions.new_type((1700,), "NUM", lambda v, c: None if v is None else float(v)))


def conectar():
    c = psycopg2.connect(host=os.environ["PGHOST"], port=os.environ["PGPORT"], user="postgres", dbname="postgres")
    return c


class Banco:
    def __init__(self):
        self.c = conectar()
        self.antes_da_rpc = {}       # nome -> função chamada logo antes: simula concorrência

    def rodar(self, consulta, valores=(), papel=None):
        with self.c, self.c.cursor(cursor_factory=RealDictCursor) as k:
            if papel:
                k.execute(f"set local role {papel}")
            k.execute(consulta, valores)
            linhas = [dict(x) for x in k.fetchall()] if k.description else []
        for x in linhas:             # o PostgREST devolve tudo como JSON
            for n, v in x.items():
                if hasattr(v, "isoformat"):
                    x[n] = v.isoformat()
        return linhas

    def um(self, consulta, *valores):
        r = self.rodar(consulta, valores)
        return next(iter(r[0].values())) if r else None

    def table(self, nome):
        return Consulta(self, nome)

    def rpc(self, nome, args):
        def execute():
            if nome in self.antes_da_rpc:
                self.antes_da_rpc.pop(nome)()
            v, tipos = {}, {"p_evidencias": "::uuid[]", "p_snapshot": "::uuid[]", "p_resultado": "::jsonb"}
            for k, x in args.items():
                v[k] = x
            chamada = ", ".join(f"{k} => %({k})s{tipos.get(k, '')}" for k in v)
            uuids = {k: x for k, x in v.items()}
            for k in ("p_execucao", "p_reserva", "p_empresa"):
                if k in uuids:
                    chamada = chamada.replace(f"%({k})s", f"%({k})s::uuid")
            return SimpleNamespace(data=self.rodar(f"select public.{nome}({chamada}) as r", uuids, "service_role")[0]["r"])
        return SimpleNamespace(execute=execute)


class Consulta:
    def __init__(self, b, tabela):
        self.b, self.t, self.op, self.onde, self.val, self.fim = b, sql.Identifier("public", tabela), "select", [], [], ""
        self.cols, self.ordem = "*", []

    def select(self, cols="*", **_):
        self.cols = cols
        return self

    def _dado(self, op, linha, conflito=None):
        self.op, self.linha, self.conflito = op, linha, conflito
        return self

    def insert(self, linha): return self._dado("insert", linha)
    def update(self, linha): return self._dado("update", linha)
    def upsert(self, linha, on_conflict=None): return self._dado("upsert", linha, on_conflict)

    def _cond(self, col, oper, v):
        self.onde.append(sql.SQL("{} " + oper).format(sql.Identifier(col)))
        self.val.append(v)
        return self

    def eq(self, c, v): return self._cond(c, "::text = %s" , str(v).lower() if isinstance(v, bool) else str(v))
    def neq(self, c, v): return self._cond(c, "::text is distinct from %s", str(v))
    def like(self, c, v): return self._cond(c, "like %s", v)
    def in_(self, c, v): return self._cond(c, "::text = any(%s)", [str(x) for x in v])
    def contains(self, c, v): return self._cond(c, "@> %s::uuid[]", v)

    def order(self, c, desc=False):
        self.ordem.append(sql.SQL("{} " + ("desc" if desc else "asc")).format(sql.Identifier(c)))
        return self

    def limit(self, n):
        self.fim = f" limit {int(n)}"
        return self

    def range(self, a, z):
        self.fim = f" limit {z - a + 1} offset {a}"
        return self

    def execute(self):
        onde = sql.SQL(" where ") + sql.SQL(" and ").join(self.onde) if self.onde else sql.SQL("")
        if self.op == "select":
            cols = sql.SQL("*") if self.cols == "*" else sql.SQL(", ").join(sql.Identifier(c.strip()) for c in self.cols.split(","))
            q = sql.SQL("select {} from {}").format(cols, self.t) + onde
            if self.ordem:
                q += sql.SQL(" order by ") + sql.SQL(", ").join(self.ordem)
            q, v = q + sql.SQL(self.fim), self.val
        else:
            nomes = list(self.linha)
            v = [self.linha[n] for n in nomes]
            ids = [sql.Identifier(n) for n in nomes]
            if self.op == "update":
                q = sql.SQL("update {} set {}").format(self.t, sql.SQL(", ").join(sql.SQL("{} = %s").format(i) for i in ids)) + onde
                v += self.val
            else:
                q = sql.SQL("insert into {} ({}) values ({})").format(self.t, sql.SQL(", ").join(ids), sql.SQL(", ").join([sql.SQL("%s")] * len(ids)))
                if self.op == "upsert":
                    q += sql.SQL(" on conflict ({}) do update set {}").format(sql.SQL(", ").join(sql.Identifier(c.strip()) for c in self.conflito.split(",")),
                                                                             sql.SQL(", ").join(sql.SQL("{0} = excluded.{0}").format(i) for i in ids))
            q += sql.SQL(" returning *")
        return SimpleNamespace(data=self.b.rodar(q, v, "service_role"))
