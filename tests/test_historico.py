from datetime import date

import pytest

from bict_kb.anonimizar import anonimizar, pseudonimo
from bict_kb.base import carregar
from bict_kb.historico import gerar_sql_historico, validar_historico
from conftest import BASE, EXEMPLOS

CODIGOS = set(carregar(BASE).disciplinas)
HOJE = date(2026, 11, 16)


def validar(nome_ou_bytes):
    dados = nome_ou_bytes if isinstance(nome_ou_bytes, bytes) else (EXEMPLOS / nome_ou_bytes).read_bytes()
    return validar_historico(dados, CODIGOS, hoje=HOJE)


def codigos(ocorrencias):
    return [o.codigo for o in ocorrencias]


def test_valido():
    r = validar("valido.csv")
    assert r.status == "valido"
    assert r.resumo.linhas_validas == 12 and r.resumo.discentes == 3
    assert all(x.na_base for x in r.registros)


def test_excel_ptbr_normaliza_tudo():
    r = validar("excel_ptbr.csv")
    assert r.status == "valido_com_avisos"
    a, b, c, d = r.registros
    assert (a.codigo_disciplina, a.periodo_letivo, a.situacao, a.nota, a.frequencia) == \
           ("FIC101", "2025.1", "APROVADO", 8.5, 92.0)
    assert b.situacao == "REPROVADO_FALTA" and c.situacao == "CURSANDO"
    assert not d.na_base and r.resumo.disciplinas_fora_da_base == ["BICT0999"]


def test_avisos_nao_bloqueiam():
    r = validar("com_avisos.csv")
    assert r.status == "valido_com_avisos" and len(r.registros) == 5
    assert codigos(r.avisos) == ["COLUNA_IGNORADA", "NOTA_AUSENTE", "APROVADO_REPETIDO", "NOTA_IGNORADA",
                                 "FREQUENCIA_INCOERENTE", "DISCIPLINA_FORA_DA_BASE"]
    assert r.registros[2].nota is None  # nota de TRANCADO descartada


def test_erros_por_linha_tudo_ou_nada():
    r = validar("invalido_linhas.csv")
    assert r.status == "invalido" and r.registros == []
    assert [(o.linha, o.codigo) for o in r.erros] == [
        (2, "NOTA_INVALIDA"), (3, "ID_PARECE_MATRICULA"), (4, "PERIODO_INVALIDO"), (5, "SITUACAO_INVALIDA"),
        (6, "FREQUENCIA_INVALIDA"), (7, "CAMPO_OBRIGATORIO"), (9, "DUPLICADO")]


def test_dado_pessoal_rejeita_arquivo_inteiro():
    r = validar("invalido_dados_pessoais.csv")
    assert r.status == "invalido" and codigos(r.erros) == ["COLUNA_PROIBIDA"]
    assert "matricula" in r.erros[0].coluna and "nome" in r.erros[0].coluna
    assert r.resumo.linhas_lidas == 0  # nem chegou a ler as linhas


def test_coluna_obrigatoria_ausente():
    r = validar("invalido_sem_coluna.csv")
    assert sorted(o.coluna for o in r.erros) == ["periodo_letivo", "situacao"]


@pytest.mark.parametrize("conteudo,codigo", [
    (b"", "ARQUIVO_VAZIO"),
    (b"id_discente,codigo_disciplina,periodo_letivo,situacao\n", "ARQUIVO_VAZIO"),
    (b"\xff\xfe\x00\x81\x8d", "ENCODING"),  # bytes que não são UTF-8 nem cp1252
])
def test_arquivos_degenerados(conteudo, codigo):
    assert codigos(validar(conteudo).erros)[0] == codigo


def test_ano_no_futuro():
    r = validar(b"id_discente,codigo_disciplina,periodo_letivo,situacao\nDabcd1234,FIC101,2031.1,CURSANDO\n")
    assert codigos(r.erros) == ["PERIODO_INVALIDO"]


def test_sem_base_nao_avisa_fora_da_base():
    r = validar_historico((EXEMPLOS / "valido.csv").read_bytes(), set(), hoje=HOJE)
    assert r.status == "valido"


def test_sql_historico():
    sql = gerar_sql_historico(validar("valido.csv"), "00000000-0000-0000-0000-000000000001")
    assert sql.count("INSERT INTO historico_item") == 12
    with pytest.raises(ValueError):
        gerar_sql_historico(validar("invalido_linhas.csv"), "x")


def test_anonimizacao(tmp_path):
    saida = tmp_path / "anon.csv"
    anonimizar(str(EXEMPLOS / "matriculas_para_anonimizar.csv"), str(saida), "sal-de-teste-com-16+")
    texto = saida.read_text()
    assert "2021000001" not in texto and "Pessoa" not in texto
    assert pseudonimo("2021000001", "sal-de-teste-com-16+") in texto
    assert pseudonimo("2021000001", "a" * 16) != pseudonimo("2021000001", "b" * 16)
    r = validar(saida.read_bytes())  # o arquivo anonimizado passa no contrato
    assert r.status == "valido" and r.resumo.discentes == 2
