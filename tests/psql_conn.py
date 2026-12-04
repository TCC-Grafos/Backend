"""Conexão de teste que imita a interface usada do psycopg 3 executando via `psql`.

Existe porque o ambiente de desenvolvimento original não tinha o driver instalado. Permite testar
o Repositorio com as MESMAS consultas SQL contra um PostgreSQL real. Em produção usa-se psycopg.
Limitações: cada execute é uma sessão separada (transaction() não agrupa comandos).
"""
from __future__ import annotations

import contextlib
import json
import re
import subprocess
import uuid


def _literal(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, uuid.UUID):
        v = str(v)
    if isinstance(v, (list, tuple)):
        return "ARRAY[" + ", ".join(_literal(x) for x in v) + "]"
    if isinstance(v, dict):
        v = json.dumps(v)
    return "'" + str(v).replace("'", "''") + "'"


def interpolar(sql: str, params) -> str:
    params = list(params or ())
    partes = re.split(r"(%%|%s)", sql)
    out = []
    for p in partes:
        if p == "%%":
            out.append("%")
        elif p == "%s":
            out.append(_literal(params.pop(0)))
        else:
            out.append(p)
    if params:
        raise ValueError("parâmetros sobrando")
    return "".join(out)


class _Cursor:
    def __init__(self, linhas):
        self._linhas = linhas

    def fetchall(self):
        return self._linhas

    def fetchone(self):
        return self._linhas[0] if self._linhas else None


class PsqlConn:
    def __init__(self, url: str):
        self.url = url

    def _psql(self, sql: str) -> str:
        r = subprocess.run(["psql", self.url, "-v", "ON_ERROR_STOP=1", "-qtAX", "--single-transaction"],
                           input=sql, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
        return r.stdout

    def execute(self, sql: str, params=None):
        texto = interpolar(sql, params) if params else sql
        s = texto.strip().rstrip(";")
        inicio = s.split(None, 1)[0].upper() if s else ""
        if inicio in ("SELECT", "WITH") and ";" not in s:
            out = self._psql(f"SELECT COALESCE(json_agg(t), '[]') FROM ({s}) t;")
            return _Cursor(json.loads(out.strip() or "[]"))
        if re.search(r"\bRETURNING\b", s, re.I) and ";" not in s:
            out = self._psql(f"WITH t AS ({s}) SELECT COALESCE(json_agg(t), '[]') FROM t;")
            return _Cursor(json.loads(out.strip() or "[]"))
        self._psql(texto)
        return _Cursor([])

    def transaction(self):
        return contextlib.nullcontext()
