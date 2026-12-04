"""Regras dos endpoints, sem dependência de HTTP (testáveis direto contra o banco).

A api.py só traduz: ErroEntrada -> 422, NaoEncontrado -> 404, resultado inválido -> 422 com o corpo.
"""
from __future__ import annotations

import re

from .grafo import montar_grafo
from .historico import ResultadoImportacao, validar_historico
from .indice import IndiceDiscente, calcular_indice, calcular_indices, estados_dos_nos
from .politica import ESTADOS

RE_ID_DISCENTE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


class ErroEntrada(Exception):
    pass


class NaoEncontrado(Exception):
    pass


def versao_atual(repo) -> str | None:
    v = repo.versao_atual()
    return v["rotulo"] if v else None


def grafo(repo, modo: str = "aluno") -> dict:
    if modo not in ("aluno", "revisao"):
        raise ErroEntrada("modo deve ser 'aluno' ou 'revisao'")
    g = montar_grafo(repo.disciplinas().values(), repo.arestas(), repo.relatos_por_par(), modo)
    g["versao_base"] = versao_atual(repo)
    return g


def grafo_da_versao(repo, rotulo: str) -> dict:
    snap = repo.snapshot(rotulo)
    if snap is None:
        raise NaoEncontrado(f"versão {rotulo!r} não encontrada")
    return snap


def validar(repo, conteudo: bytes) -> ResultadoImportacao:
    return validar_historico(conteudo, set(repo.disciplinas()))


def importar(repo, conteudo: bytes) -> tuple[ResultadoImportacao, str | None]:
    """Devolve (resultado, lote). lote = None quando inválido (nada foi gravado)."""
    r = validar(repo, conteudo)
    if r.status == "invalido":
        return r, None
    return r, repo.gravar_historico(r)


def calcular_upload(repo, conteudo: bytes) -> tuple[ResultadoImportacao, list[IndiceDiscente]]:
    disc = repo.disciplinas()
    r = validar_historico(conteudo, set(disc))
    if r.status == "invalido":
        return r, []
    return r, calcular_indices(r.registros, disc, repo.arestas(), versao_atual(repo))


def _historico(repo, id_discente: str) -> list[dict]:
    if not RE_ID_DISCENTE.match(id_discente):
        raise ErroEntrada("id_discente inválido")
    regs = repo.historico(id_discente)
    if not regs:
        raise NaoEncontrado("discente sem histórico importado")
    return regs


def indice_discente(repo, id_discente: str) -> IndiceDiscente:
    regs = _historico(repo, id_discente)
    return calcular_indice(id_discente, regs, repo.disciplinas(), repo.arestas(), versao_atual(repo))


def grafo_discente(repo, id_discente: str) -> dict:
    """Grafo do aluno com estado de cada nó: concluido | cursando | bloqueado | disponivel."""
    regs = _historico(repo, id_discente)
    disc, arestas = repo.disciplinas(), repo.arestas()
    g = montar_grafo(disc.values(), arestas, repo.relatos_por_par(), "aluno")
    estados = {e.codigo: e for e in estados_dos_nos(regs, disc, arestas)}
    for n in g["nodes"]:
        e = estados.get(n["data"]["id"])
        if e:
            n["data"].update(status=e.status, alerta_defasagem=e.alerta_defasagem,
                             bases_faltantes=[b.model_dump() for b in e.bases_faltantes],
                             registros=[x.model_dump() for x in e.registros])
    g["versao_base"] = versao_atual(repo)
    g["id_discente"] = id_discente
    return g


def ajustar(repo, id_: int, ajustado_por: str, peso=None, status=None, justificativa=None) -> dict:
    if peso is None and status is None:
        raise ErroEntrada("informe peso e/ou status")
    if peso is not None and not 0 <= peso <= 1:
        raise ErroEntrada("peso deve estar entre 0 e 1")
    if status is not None and status not in ESTADOS:
        raise ErroEntrada(f"status inválido: {status!r}")
    if not ajustado_por or len(ajustado_por.strip()) < 2:
        raise ErroEntrada("ajustado_por é obrigatório")
    a = repo.ajustar_dependencia(id_, ajustado_por.strip(), peso, status, justificativa)
    if a is None:
        raise NaoEncontrado("relação não encontrada")
    return a


def remover_ajuste(repo, id_: int) -> dict:
    a = repo.remover_ajuste(id_)
    if a is None:
        raise NaoEncontrado("relação não encontrada")
    return a
