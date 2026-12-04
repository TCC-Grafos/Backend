"""Política de uso dos estados das relações (decisão da etapa 2).

Uma relação só INFLUENCIA cálculos voltados ao aluno (estado dos nós, violações de ordem no índice,
alertas de defasagem – RF05 – e, na próxima etapa, recomendações – RF06) quando:

    ativa = TRUE   (ainda existe na versão atual da base)
    E estado efetivo = 'confirmada'   (estado do docente, se houver; senão o da base)

| estado      | grafo do aluno | grafo de revisão | influencia cálculos |
|-------------|----------------|------------------|---------------------|
| confirmada  | sim            | sim              | sim                 |
| proposta    | não            | sim (tracejada)  | não                 |
| divergente  | não            | sim (destaque)   | não – resolver antes|
| descartada  | não            | sim (apagada)    | não                 |

Motivo: o documento exige decisões determinísticas e confiáveis (RNF01). Relação que ainda não foi
validada por ementa/docente não pode bloquear disciplina nem gerar alerta para o aluno.
Para mudar a política, mude só ESTADOS_QUE_INFLUENCIAM – testes e API seguem daqui.
"""
from __future__ import annotations

ESTADOS = ("proposta", "confirmada", "divergente", "descartada")
ESTADOS_QUE_INFLUENCIAM: frozenset[str] = frozenset({"confirmada"})


def estado_efetivo(aresta: dict) -> str:
    return aresta.get("status_docente") or aresta["status_base"]


def peso_efetivo(aresta: dict) -> float:
    p = aresta.get("peso_docente")
    return float(p if p is not None else aresta["peso_base"])


def influencia(aresta: dict) -> bool:
    return bool(aresta.get("ativa", True)) and estado_efetivo(aresta) in ESTADOS_QUE_INFLUENCIAM
