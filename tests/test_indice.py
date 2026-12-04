from bict_kb.base import carregar
from bict_kb.historico import validar_historico
from bict_kb.indice import calcular_indice, calcular_indices, estados_dos_nos, mapear_semestres
from conftest import BASE, EXEMPLOS

B = carregar(BASE)
DISC, ARESTAS = B.disciplinas, B.arestas_para_grafo()


def reg(cod, per, sit, idd="Dteste01"):
    return {"id_discente": idd, "codigo_disciplina": cod, "periodo_letivo": per, "situacao": sit}


def calc(regs, arestas=ARESTAS, disc=DISC):
    return calcular_indice("Dteste01", regs, disc, arestas, "v-teste")


def test_mapeamento_de_semestres():
    assert mapear_semestres(["2025.1", "2025.2", "2026.1"]) == {"2025.1": 1, "2025.2": 2, "2026.1": 3}
    # período especial soma ao regular anterior; lacuna de calendário não conta
    assert mapear_semestres(["2025.1", "2025.3", "2026.2"]) == {"2025.1": 1, "2025.3": 1, "2026.2": 2}
    assert mapear_semestres(["2025.0", "2025.1"]) == {"2025.0": 1, "2025.1": 1}


def test_trajetoria_ideal_100():
    regs = [reg(c, "2025.1", "APROVADO") for c in ("FIC101", "FIC102", "FIC103", "FIC104")]
    regs += [reg(c, "2025.2", "APROVADO") for c in ("FIC201", "FIC202", "FIC203", "FIC204")]
    r = calc(regs)
    assert [p.indice for p in r.periodos] == [100.0, 100.0] and r.indice_atual == 100.0
    assert all(not p.violacoes_ordem and not p.atrasadas for p in r.periodos)


def test_caso_do_documento_aed_sem_logica():
    """Matrícula em AED (FIC201) sem Lógica (FIC101) aprovada: violação de ordem no semestre 1."""
    r = calc([reg("FIC201", "2025.1", "REPROVADO"), reg("FIC101", "2025.2", "APROVADO")])
    p1 = r.periodos[0]
    assert p1.indice == 0.0 and p1.esperadas == 4
    assert [(v.disciplina, v.base_faltante, v.tipo) for v in p1.violacoes_ordem] == [("FIC201", "FIC101", "aconselhada")]
    assert r.periodos[1].indice == 12.5   # 1 de 8


def test_cursar_junto_tambem_viola():
    r = calc([reg("FIC101", "2025.1", "APROVADO"), reg("FIC201", "2025.1", "APROVADO")])
    assert len(r.periodos[0].violacoes_ordem) == 1


def test_relacao_proposta_nao_gera_violacao():
    # FIC102 -> FIC204 é conceitual/proposta na base fictícia
    r = calc([reg("FIC204", "2025.1", "APROVADO")])
    assert r.periodos[0].violacoes_ordem == []
    assert r.periodos[0].adiantadas == ["FIC204"]


def test_ajuste_docente_confirmando_passa_a_gerar_violacao():
    arestas = [dict(a, status_docente="confirmada") if (a["origem"], a["destino"]) == ("FIC102", "FIC204") else a
               for a in ARESTAS]
    r = calc([reg("FIC204", "2025.1", "APROVADO")], arestas)
    assert [v.base_faltante for v in r.periodos[0].violacoes_ordem] == ["FIC102"]


def test_dados_inconsistentes_viram_avisos_e_nao_quebram():
    regs = [reg("FIC101", "2025.1", "APROVADO"), reg("FIC101", "2025.2", "APROVADO"),
            reg("FIC102", "2025.1", "CURSANDO"), reg("BICT999", "2025.1", "APROVADO"),
            reg("FIC103", "2025.2", "CURSANDO")]
    r = calc(regs)
    assert sorted(a.codigo for a in r.avisos) == ["APROVACAO_REPETIDA", "CURSANDO_ANTIGO",
                                                   "DISCIPLINA_FORA_DA_BASE"]
    assert r.periodos[0].cumpridas_esperadas == 1   # FIC102 "cursando" antigo não conta


def test_cursou_de_novo_depois_de_aprovado():
    r = calc([reg("FIC101", "2025.1", "APROVADO"), reg("FIC101", "2025.2", "REPROVADO")])
    assert [a.codigo for a in r.avisos] == ["CURSOU_APOS_APROVACAO"]
    assert r.periodos[1].cumpridas_esperadas == 1   # a aprovação anterior continua valendo


def test_cancelado_e_trancado_nao_cumprem():
    r = calc([reg("FIC101", "2025.1", "TRANCADO"), reg("FIC102", "2025.1", "CANCELADO")])
    assert r.periodos[0].indice == 0.0


def test_dispensa_cumpre_e_nao_viola():
    r = calc([reg("FIC101", "2025.1", "DISPENSADO"), reg("FIC201", "2025.1", "DISPENSADO")])
    assert r.periodos[0].violacoes_ordem == [] and r.periodos[0].cumpridas_esperadas == 1


def test_sem_registros_na_base():
    r = calc([reg("XYZ", "2025.1", "APROVADO")])
    assert r.indice_atual is None and r.periodos == []
    assert {a.codigo for a in r.avisos} == {"DISCIPLINA_FORA_DA_BASE", "SEM_REGISTROS_NA_BASE"}


def test_base_sem_periodo_aconselhado():
    disc = {c: dict(d, periodo_aconselhado=None) for c, d in DISC.items()}
    r = calc([reg("FIC101", "2025.1", "APROVADO")], disc=disc)
    assert r.periodos[0].indice is None and any(a.codigo == "BASE_SEM_SEQUENCIA" for a in r.avisos)


def test_disciplina_inativa_sai_do_calculo():
    disc = dict(DISC, FIC104=dict(DISC["FIC104"], ativo=False))
    r = calc([reg(c, "2025.1", "APROVADO") for c in ("FIC101", "FIC102", "FIC103")], disc=disc)
    assert r.periodos[0].indice == 100.0 and r.periodos[0].esperadas == 3


def test_deterministico():
    regs = [reg("FIC201", "2025.1", "REPROVADO"), reg("FIC101", "2025.2", "APROVADO")]
    assert calc(regs).model_dump() == calc(list(reversed(regs))).model_dump()


def test_varios_discentes_do_arquivo_de_exemplo():
    r = validar_historico((EXEMPLOS / "valido.csv").read_bytes(), set(DISC))
    ind = {i.id_discente: i for i in calcular_indices(r.registros, DISC, ARESTAS)}
    assert set(ind) == {"D3f9a1c0b2e7d", "D8b21e4fa90c3", "D0c7d55e1a8b4"}
    assert ind["D3f9a1c0b2e7d"].indice_atual == 50.0
    assert ind["D8b21e4fa90c3"].periodos[0].violacoes_ordem[0].disciplina == "FIC201"


def test_estados_dos_nos():
    regs = [reg("FIC101", "2025.1", "APROVADO"), reg("FIC203", "2025.2", "CURSANDO")]
    e = {x.codigo: x for x in estados_dos_nos(regs, DISC, ARESTAS)}
    assert e["FIC101"].status == "concluido"
    assert e["FIC201"].status == "disponivel"                    # base FIC101 cumprida
    assert e["FIC203"].status == "cursando" and e["FIC203"].alerta_defasagem   # falta FIC103 (confirmada)
    assert [b.origem for b in e["FIC203"].bases_faltantes] == ["FIC103"]
    assert e["FIC202"].status == "bloqueado"                     # falta FIC102
    assert e["FIC204"].status == "disponivel"                    # só relações propostas apontam para ela
