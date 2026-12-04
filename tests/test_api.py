"""Testes HTTP da API. Requerem fastapi, httpx, psycopg e BICT_TEST_DATABASE_URL (banco descartável).

    pip install -r requirements.txt
    BICT_TEST_DATABASE_URL=postgresql://usuario@localhost/bict_teste pytest tests/test_api.py
"""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402

from bict_kb.base import carregar  # noqa: E402
from conftest import BASE, EXEMPLOS  # noqa: E402


@pytest.fixture
def cliente(repo, monkeypatch):
    from conftest import URL_TESTE
    monkeypatch.setenv("DATABASE_URL", URL_TESTE)
    repo.aplicar_base(carregar(BASE), "v1.0", "base fictícia de teste")
    from bict_kb.api import criar_app
    return TestClient(criar_app())


def enviar(cliente, rota, arquivo):
    return cliente.post(rota, files={"arquivo": (arquivo, (EXEMPLOS / arquivo).read_bytes(), "text/csv")})


def test_saude_e_versoes(cliente):
    assert cliente.get("/api/saude").json() == {"ok": True, "versao_base": "v1.0"}
    assert [v["rotulo"] for v in cliente.get("/api/base/versoes").json()] == ["v1.0"]
    assert cliente.get("/api/base/versoes/v1.0/grafo").status_code == 200
    assert cliente.get("/api/base/versoes/nao-existe/grafo").status_code == 404


def test_grafo_modos(cliente):
    aluno = cliente.get("/api/grafo").json()
    revisao = cliente.get("/api/grafo?modo=revisao").json()
    assert {e["data"]["status_validacao"] for e in aluno["edges"]} == {"confirmada"}
    assert len(revisao["edges"]) == 12 > len(aluno["edges"])
    assert cliente.get("/api/grafo?modo=outro").status_code == 422


def test_importacao(cliente):
    r = enviar(cliente, "/api/historico/importar", "invalido_linhas.csv")
    assert r.status_code == 422 and r.json()["status"] == "invalido"
    r = enviar(cliente, "/api/historico/importar", "valido.csv")
    assert r.status_code == 200 and r.json()["resultado"]["resumo"]["discentes"] == 3
    assert enviar(cliente, "/api/historico/validar", "com_avisos.csv").json()["status"] == "valido_com_avisos"


def test_colunas_equivalentes_pela_api(cliente):
    r = cliente.post("/api/historico/validar", files={"arquivo": ("x.csv", b"id_discente,codigo_disciplina,codigo,"
                     b"periodo_letivo,situacao\nDabcd1234,FIC101,FIC999,2025.1,APROVADO\n", "text/csv")})
    assert r.json()["erros"][0]["codigo"] == "COLUNA_DUPLICADA"


def test_indice_e_grafo_do_discente(cliente):
    enviar(cliente, "/api/historico/importar", "valido.csv")
    ind = cliente.get("/api/discentes/D8b21e4fa90c3/indice").json()
    assert ind["versao_base"] == "v1.0" and ind["periodos"][0]["violacoes_ordem"][0]["disciplina"] == "FIC201"
    g = cliente.get("/api/discentes/D8b21e4fa90c3/grafo").json()
    assert {n["data"]["id"]: n["data"]["status"] for n in g["nodes"]}["FIC202"] == "bloqueado"
    assert cliente.get("/api/discentes/Dnaoexiste/indice").status_code == 404
    assert cliente.get("/api/discentes/a/indice").status_code == 422
    prev = enviar(cliente, "/api/indice/calcular", "valido.csv").json()
    assert len(prev["indices"]) == 3


def test_ajuste_docente(cliente):
    rev = cliente.get("/api/grafo?modo=revisao").json()
    i = next(e["data"]["db_id"] for e in rev["edges"] if e["data"]["id"] == "FIC102->FIC204:conceitual")
    r = cliente.patch(f"/api/dependencias/{i}/ajuste", json={"ajustado_por": "Profa. Alana", "status": "confirmada"})
    assert r.status_code == 200 and r.json()["status_docente"] == "confirmada"
    assert any(e["data"]["db_id"] == i for e in cliente.get("/api/grafo").json()["edges"])
    assert cliente.patch(f"/api/dependencias/{i}/ajuste", json={"ajustado_por": "X1", "peso": 2}).status_code == 422
    assert cliente.patch(f"/api/dependencias/{i}/ajuste", json={"ajustado_por": "Prof"}).status_code == 422
    assert cliente.patch("/api/dependencias/99999/ajuste", json={"ajustado_por": "Prof", "peso": 0.5}).status_code == 404
    assert cliente.delete(f"/api/dependencias/{i}/ajuste").json()["status_docente"] is None
