"""Monta o grafo (nós e arestas) no formato servido pela API e salvo nas versões da base.

Formato de entrada (o mesmo vindo dos CSVs ou do banco):
  disciplina: {codigo, nome, carga_horaria, nucleo, periodo_aconselhado, ativo}
  aresta:     {id?, origem, destino, tipo, fonte, peso_base, status_base, peso_docente?, status_docente?,
               ajustado_por?, ajustado_em?, topicos, observacao, ativa}
  relatos_por_par: {(origem, destino): [ids de relatos]}
"""
from __future__ import annotations

from typing import Iterable, Literal

import networkx as nx

from .politica import estado_efetivo, influencia, peso_efetivo

Modo = Literal["aluno", "revisao"]


def chave_aresta(a: dict) -> str:
    return f"{a['origem']}->{a['destino']}:{a['tipo']}"


def montar_grafo(disciplinas: Iterable[dict], arestas: Iterable[dict],
                 relatos_por_par: dict[tuple[str, str], list[str]] | None = None,
                 modo: Modo = "aluno") -> dict:
    relatos_por_par = relatos_por_par or {}
    disciplinas = list(disciplinas)
    ativos = {d["codigo"] for d in disciplinas if d.get("ativo", True)}
    nos = []
    for d in disciplinas:
        if modo == "aluno" and d["codigo"] not in ativos:
            continue
        dado = {"id": d["codigo"], "label": d["nome"], "nucleo": d["nucleo"],
                "periodo_aconselhado": d["periodo_aconselhado"], "carga_horaria": d["carga_horaria"]}
        if modo == "revisao":
            dado["ativo"] = d["codigo"] in ativos
        nos.append({"data": dado})

    ids_nos = {n["data"]["id"] for n in nos}
    lista = []
    for a in arestas:
        if a["origem"] not in ids_nos or a["destino"] not in ids_nos:
            continue
        inf = influencia(a)
        if modo == "aluno" and not inf:
            continue
        ajuste = None
        if a.get("peso_docente") is not None or a.get("status_docente"):
            ajuste = {"por": a.get("ajustado_por"), "em": a.get("ajustado_em"),
                      "peso_base": float(a["peso_base"]), "status_base": a["status_base"]}
        lista.append({"data": {
            "id": chave_aresta(a),
            "db_id": a.get("id"),
            "source": a["origem"], "target": a["destino"], "tipo": a["tipo"],
            "peso": peso_efetivo(a), "status_validacao": estado_efetivo(a),
            "ativa": bool(a.get("ativa", True)), "influencia_calculos": inf,
            "origem_relacao": {                       # painel "de onde vem esta relação" (Raí)
                "fonte": a["fonte"], "topicos": list(a.get("topicos") or []),
                "observacao": a.get("observacao"),
                "relatos": list(relatos_por_par.get((a["origem"], a["destino"]), [])),
                "ajuste_docente": ajuste,
            },
        }})
    return {"versao_formato": "2.0", "modo": modo, "nodes": nos, "edges": lista}


def digrafo_influente(arestas: Iterable[dict]) -> nx.DiGraph:
    """Só as relações que influenciam cálculos (ver politica.py)."""
    g = nx.DiGraph()
    for a in arestas:
        if influencia(a):
            g.add_edge(a["origem"], a["destino"], tipo=a["tipo"], peso=peso_efetivo(a))
    return g
