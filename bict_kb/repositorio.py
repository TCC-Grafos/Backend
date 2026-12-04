"""Acesso ao PostgreSQL.

Recebe uma conexão no estilo psycopg 3 com `row_factory=dict_row` e `autocommit=True`:

    import psycopg
    from psycopg.rows import dict_row
    conn = psycopg.connect(url, autocommit=True, row_factory=dict_row)
    repo = Repositorio(conn)

Toda escrita com mais de um comando roda dentro de `conn.transaction()`.
Os testes usam um adaptador que executa as mesmas consultas via `psql` (tests/psql_conn.py).
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

from .base import Base, gerar_sql
from .historico import ResultadoImportacao
from .politica import ESTADOS


class ErroVersao(Exception):
    pass


def _num(v):
    return float(v) if isinstance(v, (Decimal, int, float)) else v


def _ts(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


class Repositorio:
    def __init__(self, conn):
        self.c = conn

    def _todos(self, sql, params=()):
        return list(self.c.execute(sql, params).fetchall())

    def _um(self, sql, params=()):
        return self.c.execute(sql, params).fetchone()

    # ---------------------------------------------------------- esquema e base
    def aplicar_schema(self, caminho: str | Path | None = None) -> None:
        caminho = caminho or Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
        self.c.execute(Path(caminho).read_text(encoding="utf-8"))

    def aplicar_base(self, base: Base, rotulo: str, descricao: str | None = None) -> dict:
        """Carrega a base e registra a versão. Devolve a versão com `nova` = True/False."""
        sha = base.assinatura()
        existente = self._um("SELECT rotulo, sha256 FROM versao_base WHERE rotulo = %s", (rotulo,))
        if existente and existente["sha256"] != sha:
            raise ErroVersao(f"O rótulo {rotulo!r} já foi usado para outro conteúdo de base. Use um rótulo novo.")
        ja_tinha = self._um("SELECT 1 AS x FROM versao_base WHERE sha256 = %s", (sha,)) is not None
        script = gerar_sql(base, rotulo, descricao)
        with self.c.transaction():
            self.c.execute(script)
        v = self.versao_por_sha(sha)
        v["nova"] = not ja_tinha
        return v

    def _versao(self, row):
        if not row:
            return None
        return {"id": row["id"], "rotulo": row["rotulo"], "sha256": row["sha256"], "descricao": row["descricao"],
                "resumo": row["resumo"], "criada_em": _ts(row["criada_em"]), "aplicada_em": _ts(row["aplicada_em"])}

    def versao_por_sha(self, sha: str) -> dict | None:
        return self._versao(self._um(
            "SELECT id, rotulo, sha256, descricao, resumo, criada_em, aplicada_em FROM versao_base WHERE sha256 = %s",
            (sha,)))

    def versoes(self) -> list[dict]:
        rows = self._todos("SELECT id, rotulo, sha256, descricao, resumo, criada_em, aplicada_em "
                           "FROM versao_base ORDER BY id")
        return [self._versao(r) for r in rows]

    def versao_atual(self) -> dict | None:
        return self._versao(self._um("SELECT id, rotulo, sha256, descricao, resumo, criada_em, aplicada_em "
                                     "FROM versao_base ORDER BY aplicada_em DESC, id DESC LIMIT 1"))

    def snapshot(self, rotulo: str) -> dict | None:
        row = self._um("SELECT snapshot FROM versao_base WHERE rotulo = %s", (rotulo,))
        return row["snapshot"] if row else None

    # ---------------------------------------------------------- leitura do grafo
    def disciplinas(self) -> dict[str, dict]:
        rows = self._todos("SELECT codigo, nome, carga_horaria, nucleo, periodo_aconselhado, ativo "
                           "FROM disciplina ORDER BY codigo")
        return {r["codigo"]: dict(r) for r in rows}

    def arestas(self) -> list[dict]:
        rows = self._todos(
            "SELECT id, origem, destino, tipo, fonte, observacao, ativa, peso_base, status_base, peso_docente, "
            "status_docente, ajustado_por, ajustado_em, justificativa_ajuste, topicos "
            "FROM dependencia_efetiva ORDER BY origem, destino, tipo")
        out = []
        for r in rows:
            a = dict(r)
            a["peso_base"], a["peso_docente"] = _num(a["peso_base"]), _num(a["peso_docente"])
            a["ajustado_em"] = _ts(a["ajustado_em"])
            a["topicos"] = list(a["topicos"] or [])
            out.append(a)
        return out

    def aresta(self, id_: int) -> dict | None:
        return next((a for a in self.arestas() if a["id"] == id_), None)

    def relatos_por_par(self) -> dict[tuple[str, str], list[str]]:
        rows = self._todos("SELECT disciplina_anterior AS o, disciplina_cursada AS d, id FROM relato "
                           "WHERE disciplina_anterior IS NOT NULL ORDER BY id")
        par: dict[tuple[str, str], list[str]] = {}
        for r in rows:
            par.setdefault((r["o"], r["d"]), []).append(r["id"])
        return par

    # ---------------------------------------------------------- ajuste docente (RF07)
    def ajustar_dependencia(self, id_: int, ajustado_por: str, peso: float | None = None,
                            status: str | None = None, justificativa: str | None = None) -> dict | None:
        if peso is None and status is None:
            raise ValueError("informe peso e/ou status")
        if peso is not None and not 0 <= peso <= 1:
            raise ValueError("peso deve estar entre 0 e 1")
        if status is not None and status not in ESTADOS:
            raise ValueError(f"status inválido: {status!r}")
        row = self._um(
            "UPDATE dependencia SET peso_docente = COALESCE(%s, peso_docente), "
            "status_docente = COALESCE(%s::status_validacao_t, status_docente), ajustado_por = %s, "
            "ajustado_em = now(), justificativa_ajuste = %s WHERE id = %s RETURNING id",
            (peso, status, ajustado_por, justificativa, id_))
        return self.aresta(id_) if row else None

    def remover_ajuste(self, id_: int) -> dict | None:
        row = self._um("UPDATE dependencia SET peso_docente = NULL, status_docente = NULL, ajustado_por = NULL, "
                       "ajustado_em = NULL, justificativa_ajuste = NULL WHERE id = %s RETURNING id", (id_,))
        return self.aresta(id_) if row else None

    # ---------------------------------------------------------- histórico
    def gravar_historico(self, resultado: ResultadoImportacao, lote: str | None = None) -> str:
        if resultado.status == "invalido":
            raise ValueError("resultado inválido não pode ser gravado")
        lote = lote or str(uuid.uuid4())
        with self.c.transaction():
            for r in resultado.registros:
                self.c.execute(
                    "INSERT INTO historico_item (lote_importacao, id_discente, codigo_disciplina, periodo_letivo, "
                    "situacao, nota, frequencia) VALUES (%s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (id_discente, codigo_disciplina, periodo_letivo) DO UPDATE SET "
                    "situacao = EXCLUDED.situacao, nota = EXCLUDED.nota, frequencia = EXCLUDED.frequencia, "
                    "lote_importacao = EXCLUDED.lote_importacao, importado_em = now()",
                    (lote, r.id_discente, r.codigo_disciplina, r.periodo_letivo, r.situacao, r.nota, r.frequencia))
        return lote

    def historico(self, id_discente: str) -> list[dict]:
        rows = self._todos("SELECT id_discente, codigo_disciplina, periodo_letivo, situacao::TEXT AS situacao, "
                           "nota, frequencia FROM historico_item WHERE id_discente = %s "
                           "ORDER BY periodo_letivo, codigo_disciplina", (id_discente,))
        return [{**r, "nota": _num(r["nota"]), "frequencia": _num(r["frequencia"])} for r in rows]
