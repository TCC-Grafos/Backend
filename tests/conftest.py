import shutil
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
BASE = RAIZ / "dados" / "base"
EXEMPLOS = RAIZ / "dados" / "exemplos_historico"


@pytest.fixture
def base_copia(tmp_path):
    """Cópia editável dos CSVs da base fictícia."""
    destino = tmp_path / "base"
    shutil.copytree(BASE, destino)
    return destino


def acrescentar(arq: Path, linha: str):
    with open(arq, "a", encoding="utf-8") as f:
        f.write(linha.rstrip("\n") + "\n")


# ---------------------------------------------------------------- banco de teste
import os
import subprocess

URL_TESTE = os.environ.get("BICT_TEST_DATABASE_URL")


def _limpar_banco(url):
    subprocess.run(["psql", url, "-qX", "-v", "ON_ERROR_STOP=1", "-c",
                    "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"], check=True, capture_output=True)


def conectar(url):
    """psycopg de verdade se estiver instalado; senão o adaptador via psql (tests/psql_conn.py)."""
    try:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(url, autocommit=True, row_factory=dict_row)
    except ImportError:
        from psql_conn import PsqlConn
        return PsqlConn(url)


@pytest.fixture
def repo():
    """Banco DESCARTÁVEL: o schema public é apagado a cada teste."""
    if not URL_TESTE:
        pytest.skip("BICT_TEST_DATABASE_URL não definido")
    from bict_kb.repositorio import Repositorio
    _limpar_banco(URL_TESTE)
    conn = conectar(URL_TESTE)
    r = Repositorio(conn)
    r.aplicar_schema()
    yield r
    if hasattr(conn, "close"):
        conn.close()
