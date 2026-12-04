"""Integração com PostgreSQL (repositório + serviço). Requer BICT_TEST_DATABASE_URL (banco descartável)."""
import subprocess

import pytest

from bict_kb import servico
from bict_kb.base import carregar
from bict_kb.repositorio import ErroVersao
from conftest import BASE, EXEMPLOS, RAIZ, URL_TESTE, acrescentar


def _id(repo, o, d):
    return next(a["id"] for a in repo.arestas() if (a["origem"], a["destino"]) == (o, d))


# ------------------------------------------------------------ versionamento
def test_primeira_versao_e_idempotencia(repo):
    b = carregar(BASE)
    v = repo.aplicar_base(b, "v1.0", "primeira base")
    assert v["nova"] and v["rotulo"] == "v1.0" and v["sha256"] == b.assinatura()
    assert repo.aplicar_base(b, "v1.0")["nova"] is False
    repo.aplicar_schema()                                     # schema reaplicado não estraga nada
    assert len(repo.versoes()) == 1 and len(repo.arestas()) == 12 and len(repo.disciplinas()) == 12
    snap = repo.snapshot("v1.0")
    assert snap["modo"] == "revisao" and len(snap["edges"]) == 12


def test_rotulo_reusado_com_outro_conteudo_e_recusado(repo, base_copia):
    repo.aplicar_base(carregar(BASE), "v1.0")
    acrescentar(base_copia / "topicos.csv", "FIC101.novo,FIC101,Tópico novo")
    with pytest.raises(ErroVersao):
        repo.aplicar_base(carregar(base_copia), "v1.0")
    v = repo.aplicar_base(carregar(base_copia), "v1.1")
    assert v["nova"] and [x["rotulo"] for x in repo.versoes()] == ["v1.0", "v1.1"]
    assert repo.versao_atual()["rotulo"] == "v1.1"
    repo.aplicar_base(carregar(BASE), "qualquer")            # conteúdo antigo: reusa v1.0 e volta a ser atual
    assert repo.versao_atual()["rotulo"] == "v1.0" and len(repo.versoes()) == 2


# ------------------------------------------------------------ recarga x ajuste docente
def test_ajuste_docente_sobrevive_a_recarga(repo, base_copia):
    repo.aplicar_base(carregar(BASE), "v1.0")
    i = _id(repo, "FIC102", "FIC204")
    servico.ajustar(repo, i, "Profa. Alana", peso=0.9, status="confirmada", justificativa="ementa de Física I")
    # nova versão da base muda o peso de base dessa relação
    deps = (base_copia / "dependencias.csv").read_text(encoding="utf-8").replace(
        "FIC102,FIC204,conceitual,0.70", "FIC102,FIC204,conceitual,0.30")
    (base_copia / "dependencias.csv").write_text(deps, encoding="utf-8")
    repo.aplicar_base(carregar(base_copia), "v1.1")
    a = repo.aresta(i)
    assert (a["peso_base"], a["status_base"]) == (0.3, "proposta")          # base atualizou
    assert (a["peso_docente"], a["status_docente"]) == (0.9, "confirmada")  # ajuste preservado
    assert a["ajustado_por"] == "Profa. Alana"
    e = next(x for x in servico.grafo(repo, "aluno")["edges"] if x["data"]["db_id"] == i)["data"]
    assert e["peso"] == 0.9 and e["status_validacao"] == "confirmada"
    assert e["origem_relacao"]["ajuste_docente"]["peso_base"] == 0.3
    servico.remover_ajuste(repo, i)
    assert repo.aresta(i)["status_docente"] is None
    assert all(x["data"]["db_id"] != i for x in servico.grafo(repo, "aluno")["edges"])


def test_relacao_removida_fica_inativa_e_mantem_ajuste(repo, base_copia):
    repo.aplicar_base(carregar(BASE), "v1.0")
    i = _id(repo, "FIC101", "FIC201")
    servico.ajustar(repo, i, "Coordenação", peso=1.0)
    linhas = [x for x in (base_copia / "dependencias.csv").read_text(encoding="utf-8").splitlines()
              if not x.startswith("FIC101,FIC201,")]
    (base_copia / "dependencias.csv").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    repo.aplicar_base(carregar(base_copia), "v1.1")
    a = repo.aresta(i)
    assert a["ativa"] is False and a["peso_docente"] == 1.0
    assert all(x["data"]["db_id"] != i for x in servico.grafo(repo, "aluno")["edges"])
    assert any(x["data"]["db_id"] == i and not x["data"]["ativa"] for x in servico.grafo(repo, "revisao")["edges"])
    repo.aplicar_base(carregar(BASE), "v1.0")                 # voltou para o CSV: reativa
    assert repo.aresta(i)["ativa"] is True


def test_ajuste_invalido(repo):
    repo.aplicar_base(carregar(BASE), "v1.0")
    i = _id(repo, "FIC101", "FIC201")
    with pytest.raises(servico.ErroEntrada):
        servico.ajustar(repo, i, "Prof", peso=1.5)
    with pytest.raises(servico.ErroEntrada):
        servico.ajustar(repo, i, "Prof")
    with pytest.raises(servico.ErroEntrada):
        servico.ajustar(repo, i, "Prof", status="aprovada")
    with pytest.raises(servico.NaoEncontrado):
        servico.ajustar(repo, 99999, "Prof", peso=0.5)


# ------------------------------------------------------------ histórico e índice
def test_importar_invalido_nao_grava(repo):
    repo.aplicar_base(carregar(BASE), "v1.0")
    r, lote = servico.importar(repo, (EXEMPLOS / "invalido_linhas.csv").read_bytes())
    assert lote is None and r.status == "invalido"
    with pytest.raises(servico.NaoEncontrado):
        servico.indice_discente(repo, "D3f9a1c0b2e7d")


def test_importar_e_calcular(repo):
    repo.aplicar_base(carregar(BASE), "v1.0")
    r, lote = servico.importar(repo, (EXEMPLOS / "valido.csv").read_bytes())
    assert lote and r.status == "valido"
    servico.importar(repo, (EXEMPLOS / "valido.csv").read_bytes())          # reimportar não duplica
    assert len(repo.historico("D3f9a1c0b2e7d")) == 5
    ind = servico.indice_discente(repo, "D8b21e4fa90c3")
    assert ind.versao_base == "v1.0" and ind.periodos[0].violacoes_ordem[0].base_faltante == "FIC101"
    # mesmo resultado calculado direto do arquivo, sem banco
    _, indices = servico.calcular_upload(repo, (EXEMPLOS / "valido.csv").read_bytes())
    assert next(x for x in indices if x.id_discente == "D8b21e4fa90c3").model_dump() == ind.model_dump()


def test_grafo_do_discente(repo):
    repo.aplicar_base(carregar(BASE), "v1.0")
    servico.importar(repo, (EXEMPLOS / "valido.csv").read_bytes())
    g = servico.grafo_discente(repo, "D8b21e4fa90c3")
    st = {n["data"]["id"]: n["data"]["status"] for n in g["nodes"]}
    assert st["FIC101"] == "concluido" and st["FIC201"] == "cursando" and st["FIC202"] == "bloqueado"
    assert g["id_discente"] == "D8b21e4fa90c3" and g["versao_base"] == "v1.0"
    with pytest.raises(servico.ErroEntrada):
        servico.grafo_discente(repo, "x'; DROP TABLE disciplina;--")


def test_migracao_do_esquema_1_0(repo):
    """Banco criado com o esquema 1.0 (primeira entrega) migra para o 2.0 sem perder dados."""
    subprocess.run(["psql", URL_TESTE, "-qX", "-c", "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"],
                   check=True, capture_output=True)
    v1 = (RAIZ / "tests" / "dados_v1" / "schema_v1.sql")
    subprocess.run(["psql", URL_TESTE, "-qX", "-v", "ON_ERROR_STOP=1", "-f", str(v1)], check=True,
                   capture_output=True)
    subprocess.run(["psql", URL_TESTE, "-qX", "-v", "ON_ERROR_STOP=1", "-c",
                    "INSERT INTO disciplina (codigo,nome,carga_horaria,nucleo) VALUES ('FIC101','x',60,'basico'),"
                    "('FIC201','y',60,'diretivo'); INSERT INTO dependencia (origem,destino,tipo,fonte) "
                    "VALUES ('FIC101','FIC201','aconselhada','ppc');"], check=True, capture_output=True)
    repo.aplicar_schema()
    repo.aplicar_base(carregar(BASE), "v1.0")
    assert len(repo.arestas()) == 12 and repo.versao_atual()["rotulo"] == "v1.0"
