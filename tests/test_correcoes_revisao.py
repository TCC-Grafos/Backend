"""Regressões dos 4 pontos da revisão da primeira entrega."""
import json
from datetime import date

import pytest

from bict_kb.base import carregar, data_valida, gerar_sql
from bict_kb.csvutil import ler_csv
from bict_kb.grafo import montar_grafo
from bict_kb.historico import validar_historico
from bict_kb.politica import ESTADOS_QUE_INFLUENCIAM, influencia
from conftest import BASE, acrescentar

CAB = "id_discente,codigo_disciplina,periodo_letivo,situacao,nota\n"


def codigos(r):
    return [(o.linha, o.codigo) for o in r.erros]


# ----------------------------------------------------- 1. leitura do CSV
class TestColunasEquivalentes:
    def test_codigo_e_codigo_disciplina_com_valores_diferentes(self):
        r = validar_historico(b"id_discente,codigo_disciplina,codigo,periodo_letivo,situacao\n"
                              b"Dabcd1234,FIC101,FIC999,2025.1,APROVADO\n", {"FIC101"})
        assert r.status == "invalido" and r.registros == []
        assert codigos(r) == [(1, "COLUNA_DUPLICADA")]
        assert "codigo_disciplina" in r.erros[0].mensagem and "'codigo'" in r.erros[0].mensagem

    def test_mesmo_com_valores_iguais_recusa(self):
        r = validar_historico(b"id_discente,codigo_disciplina,codigo,periodo_letivo,situacao\n"
                              b"Dabcd1234,FIC101,FIC101,2025.1,APROVADO\n", {"FIC101"})
        assert codigos(r) == [(1, "COLUNA_DUPLICADA")]

    @pytest.mark.parametrize("cab", [
        "id_discente,codigo_disciplina,periodo_letivo,Situação,status",
        "id_discente,codigo_disciplina,periodo_letivo,situacao,nota,Média Final",
        "id_discente,codigo_disciplina,periodo_letivo,Período,situacao",
        "id_discente,ID Discente,codigo_disciplina,periodo_letivo,situacao",
    ])
    def test_outros_apelidos_e_grafias(self, cab):
        r = validar_historico((cab + "\n").encode(), set())
        assert [o.codigo for o in r.erros] == ["COLUNA_DUPLICADA"]

    def test_coluna_sem_nome_no_meio(self):
        r = validar_historico(b"id_discente,,codigo_disciplina,periodo_letivo,situacao\n"
                              b"Dabcd1234,X,FIC101,2025.1,CURSANDO\n", set())
        assert codigos(r) == [(1, "COLUNA_DUPLICADA")]

    def test_base_tambem_recusa(self, base_copia):
        arq = base_copia / "disciplinas.csv"
        linhas = arq.read_text(encoding="utf-8").splitlines()
        linhas[0] = linhas[0] + ",Código"
        linhas[1:] = [x + ",OUTRO" for x in linhas[1:]]
        arq.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        b = carregar(base_copia)
        assert not b.ok and any("mesmo campo" in p.mensagem for p in b.erros)


class TestCamposExtras:
    def test_valor_excedente_e_erro_da_linha(self):
        r = validar_historico((CAB + "Dabcd1234,FIC101,2025.1,APROVADO,8,EXCEDENTE\n"
                                     "Dabcd1234,FIC102,2025.1,APROVADO,8\n").encode(), set())
        assert r.status == "invalido" and codigos(r) == [(2, "CAMPOS_EXTRAS")]
        assert "EXCEDENTE" in r.erros[0].mensagem

    def test_celulas_vazias_sobrando_sao_toleradas(self):
        r = validar_historico((CAB + "Dabcd1234,FIC101,2025.1,APROVADO,8,,\n").encode(), set())
        assert r.status == "valido"

    def test_base_linha_com_excedente(self, base_copia):
        acrescentar(base_copia / "topicos.csv", "FIC101.extra,FIC101,Algo,SOBRANDO")
        b = carregar(base_copia)
        assert not b.ok and any("SOBRANDO" in p.mensagem for p in b.erros)

    def test_leitor_informa_linha(self):
        leitura = ler_csv("a,b\n1,2\n3,4,5\n")
        assert [(p.codigo, p.linha) for p in leitura.problemas] == [("CAMPOS_EXTRAS", 3)]


# ----------------------------------------------------- 2. datas completas
@pytest.mark.parametrize("texto,ok", [("2026-02-31", False), ("2025-02-29", False), ("2024-02-29", True),
                                      ("2026-13-01", False), ("2026-04-31", False), ("2026-11-15", True),
                                      ("15/11/2026", False), ("2026-1-5", False)])
def test_data_valida(texto, ok):
    assert data_valida(texto) is ok


def test_relato_com_data_inexistente(base_copia):
    acrescentar(base_copia / "relatos.csv",
                "R090,1,FIC201,X,,,FIC101,ajudou,,,,coberto,,2025.2,2026-02-31")
    b = carregar(base_copia, hoje=date(2026, 11, 24))
    assert any("2026-02-31" in p.mensagem for p in b.erros)


def test_relato_com_data_futura(base_copia):
    acrescentar(base_copia / "relatos.csv",
                "R091,1,FIC201,X,,,FIC101,ajudou,,,,coberto,,2025.2,2027-01-10")
    b = carregar(base_copia, hoje=date(2026, 11, 24))
    assert any("futuro" in p.mensagem for p in b.erros)


# ----------------------------------------------------- 3. estados das relações
def _aresta(**kw):
    a = {"origem": "A", "destino": "B", "tipo": "aconselhada", "fonte": "ppc", "peso_base": 0.5,
         "status_base": "proposta", "topicos": [], "observacao": None, "ativa": True}
    a.update(kw)
    return a


DISC = [{"codigo": c, "nome": c, "nucleo": "basico", "periodo_aconselhado": 1, "carga_horaria": 60, "ativo": True}
        for c in "AB"]


def test_politica_padrao_so_confirmada():
    assert ESTADOS_QUE_INFLUENCIAM == {"confirmada"}
    assert influencia(_aresta(status_base="confirmada"))
    for e in ("proposta", "divergente", "descartada"):
        assert not influencia(_aresta(status_base=e))
    assert not influencia(_aresta(status_base="confirmada", ativa=False))
    assert influencia(_aresta(status_base="proposta", status_docente="confirmada"))   # docente prevalece
    assert not influencia(_aresta(status_base="confirmada", status_docente="descartada"))


@pytest.mark.parametrize("estado,no_aluno", [("confirmada", True), ("proposta", False),
                                             ("divergente", False), ("descartada", False)])
def test_grafo_do_aluno_so_exporta_quem_influencia(estado, no_aluno):
    g_aluno = montar_grafo(DISC, [_aresta(status_base=estado)], modo="aluno")
    g_rev = montar_grafo(DISC, [_aresta(status_base=estado)], modo="revisao")
    assert (len(g_aluno["edges"]) == 1) is no_aluno
    assert len(g_rev["edges"]) == 1
    assert g_rev["edges"][0]["data"]["influencia_calculos"] is no_aluno


def test_base_ficticia_no_modo_aluno():
    b = carregar(BASE)
    g = montar_grafo(b.disciplinas_para_grafo(), b.arestas_para_grafo(), modo="aluno")
    assert {e["data"]["status_validacao"] for e in g["edges"]} == {"confirmada"}
    assert len(g["edges"]) == sum(1 for d in b.dependencias if d["status_validacao"] == "confirmada")


# ----------------------------------------------------- 4. recarga x ajustes docentes (texto do SQL)
def test_sql_da_recarga_nunca_escreve_colunas_docentes():
    sql = gerar_sql(carregar(BASE), "v1.0")
    for col in ("peso_docente", "status_docente", "ajustado_por", "ajustado_em", "justificativa_ajuste"):
        assert col not in sql
    assert "SET ativa = FALSE" in sql          # relação removida não é apagada


def test_assinatura_independe_de_ordem_e_separador(base_copia):
    arq = base_copia / "disciplinas.csv"
    linhas = arq.read_text(encoding="utf-8").splitlines()
    import csv, io
    rows = list(csv.reader(io.StringIO("\n".join(linhas))))
    out = io.StringIO()
    csv.writer(out, delimiter=";").writerows([rows[0]] + list(reversed(rows[1:])))
    arq.write_text(out.getvalue(), encoding="utf-8")
    assert carregar(base_copia).assinatura() == carregar(BASE).assinatura()


def test_assinatura_muda_com_conteudo(base_copia):
    acrescentar(base_copia / "topicos.csv", "FIC101.novo,FIC101,Tópico novo")
    assert carregar(base_copia).assinatura() != carregar(BASE).assinatura()


def test_snapshot_da_versao_e_json_valido():
    sql = gerar_sql(carregar(BASE), "v1.0")
    assert "INSERT INTO versao_base" in sql and "ON CONFLICT (sha256) DO NOTHING" in sql
    with pytest.raises(ValueError):
        gerar_sql(carregar(BASE), "rótulo com espaço")
    json.dumps(montar_grafo([], []))  # grafo vazio também serializa
