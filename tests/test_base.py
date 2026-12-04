import json

from bict_kb.base import carregar, cruzar_relatos, importar
from conftest import BASE, acrescentar


def test_base_ficticia_carrega_sem_erros():
    b = carregar(BASE)
    assert b.ok, b.erros
    assert len(b.disciplinas) == 12 and len(b.dependencias) == 12 and len(b.relatos) == 7


def test_importar_gera_saidas(tmp_path):
    b = importar(BASE, tmp_path, rotulo="v1.0")
    assert b.ok
    g = json.loads((tmp_path / "grafo.json").read_text())
    assert g["modo"] == "revisao" and len(g["edges"]) == 12   # revisão mostra todos os estados
    ids = {n["data"]["id"] for n in g["nodes"]}
    assert all(e["data"]["source"] in ids and e["data"]["target"] in ids for e in g["edges"])
    sql = (tmp_path / "carga_v1.0.sql").read_text()
    assert sql.count("INSERT INTO disciplina") == 12 and "INSERT INTO versao_base" in sql


def test_cruzamento_acha_par_sem_aresta_e_lacuna():
    c = cruzar_relatos(carregar(BASE))
    assert {"par": ("FIC202", "FIC302"), "relatos": ["R006"]} in c["sem_aresta"]
    assert [r["id"] for r in c["lacunas"]] == ["R004"]
    assert c["grupos"]["G-recursao"] == ["R001", "R002"]


def test_ciclo_na_sequencia_aconselhada_e_erro(base_copia):
    acrescentar(base_copia / "dependencias.csv", "FIC201,FIC101,aconselhada,0.5,ppc,proposta,,")
    b = carregar(base_copia)
    assert any("ciclo" in p.mensagem for p in b.erros)


def test_ciclo_so_conceitual_e_aviso(base_copia):
    acrescentar(base_copia / "dependencias.csv", "FIC301,FIC201,conceitual,0.2,docente,proposta,,")
    b = carregar(base_copia)
    assert b.ok
    assert any("ciclo envolvendo dependência conceitual" in p.mensagem for p in b.avisos)


def test_ordem_contra_periodo_aconselhado_gera_aviso(base_copia):
    acrescentar(base_copia / "dependencias.csv", "FIC302,FIC204,aconselhada,0.5,ppc,proposta,,")
    b = carregar(base_copia)
    assert b.ok and any("conflita com a sequência" in p.mensagem for p in b.avisos)


def test_topico_de_outra_disciplina_e_erro(base_copia):
    acrescentar(base_copia / "dependencias.csv", "FIC102,FIC304,conceitual,0.5,ementa,proposta,FIC101.recursao,")
    assert any("não pertence" in p.mensagem for p in carregar(base_copia).erros)


def test_referencias_invalidas(base_copia):
    acrescentar(base_copia / "dependencias.csv", "FIC999,FIC101,conceitual,0.5,ementa,proposta,,")
    acrescentar(base_copia / "dependencias.csv", "FIC101,FIC201,conceitual,1.5,ementa,proposta,,")
    acrescentar(base_copia / "relatos.csv", "R099,1,FIC201,Algo,,,FIC201,ajudou,,,,coberto,,2025.2,2026-11-15")
    msgs = [p.mensagem for p in carregar(base_copia).erros]
    assert any("origem inexistente" in m for m in msgs)
    assert any("peso" in m for m in msgs)
    assert any("igual à cursada" in m for m in msgs)


def test_erro_impede_gerar_carga(base_copia, tmp_path):
    acrescentar(base_copia / "disciplinas.csv", "FIC101,Duplicada,60,basico,1,,")
    saida = tmp_path / "out"
    b = importar(base_copia, saida)
    assert not b.ok
    assert (saida / "relatorio.md").exists() and not list(saida.glob("carga_*.sql"))


def test_relatos_sao_opcionais(base_copia):
    (base_copia / "relatos.csv").unlink()
    b = carregar(base_copia)
    assert b.ok and b.relatos == []


def test_vocabulario_do_questionario_nos_relatos(base_copia):
    b = carregar(BASE)
    r1 = next(r for r in b.relatos if r["id"] == "R001")
    assert r1["situacao"] == "exercicios_atividades" and r1["como_lidou"] == ["estudo_proprio", "internet"]
    acrescentar(base_copia / "relatos.csv",
                "R098,1,FIC201,X,na_prova,,FIC101,ajudou,,,,coberto,,2025.2,2026-11-15")
    acrescentar(base_copia / "relatos.csv",
                "R099,1,FIC201,X,provas_avaliacoes,,FIC101,ajudou,monitoria|chorei,,,coberto,,2025.2,2026-11-15")
    msgs = [p.mensagem for p in carregar(base_copia).erros]
    assert any("situacao inválida" in m for m in msgs) and any("chorei" in m for m in msgs)
