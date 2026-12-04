"""Índice de Aderência Curricular por período (RF03) e estado dos nós do aluno (RF04/RF05).

Definição (determinística – RNF01; detalhada em docs/indice_aderencia.md):

  k = k-ésimo semestre REGULAR (.1 ou .2) em que o discente tem registro.
      Períodos especiais (.0, .3, .4) somam ao semestre regular anterior (ou ao 1º, se vierem antes dele).
  E(k) = disciplinas ativas da base com periodo_aconselhado <= k            (o que a sequência espera)
  C(k) = disciplinas APROVADO/DISPENSADO em semestre <= k                    (o que o discente cumpriu)

  Índice(k) = 100 * |C(k) ∩ E(k)| / |E(k)|

Além do número, cada período traz o que o explica: atrasadas (E−C), adiantadas, e violações de
ordem — disciplina cursada no semestre k sem que uma base dela, por relação que INFLUENCIA
(politica.py: ativa e confirmada), estivesse cumprida em semestre anterior a k.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Literal, Optional

from pydantic import BaseModel

from .grafo import digrafo_influente
from .politica import ESTADOS_QUE_INFLUENCIAM

CUMPRE = {"APROVADO", "DISPENSADO"}
REGULARES = {"1", "2"}
REGRA_PERIODO = ("k = ordinal dos semestres regulares (.1/.2) com registro; "
                 "períodos .0/.3/.4 somam ao semestre regular anterior")

StatusNo = Literal["concluido", "cursando", "bloqueado", "disponivel"]


# ------------------------------------------------------------------ modelos
class AvisoIndice(BaseModel):
    codigo: str
    mensagem: str
    disciplina: Optional[str] = None
    periodo_letivo: Optional[str] = None


class Violacao(BaseModel):
    disciplina: str          # cursada no semestre k
    base_faltante: str       # não estava cumprida antes de k
    tipo: str
    peso: float


class Cursada(BaseModel):
    codigo: str
    periodo_letivo: str
    situacao: str


class IndicePeriodo(BaseModel):
    k: int
    periodos_letivos: list[str]
    indice: Optional[float]          # None quando nenhuma disciplina é esperada até k
    esperadas: int
    cumpridas_esperadas: int
    atrasadas: list[str]
    adiantadas: list[str]
    cursadas: list[Cursada]
    violacoes_ordem: list[Violacao]


class IndiceDiscente(BaseModel):
    id_discente: str
    versao_base: Optional[str] = None
    parametros: dict
    indice_atual: Optional[float]
    periodos: list[IndicePeriodo]
    avisos: list[AvisoIndice]


class BaseFaltante(BaseModel):
    origem: str
    tipo: str
    peso: float


class EstadoNo(BaseModel):
    codigo: str
    status: StatusNo
    bases_faltantes: list[BaseFaltante]   # explica "bloqueado" e o alerta de defasagem (RF05)
    alerta_defasagem: bool                # cursando sem as bases confirmadas
    registros: list[Cursada]


# ------------------------------------------------------------------ utilitários
def _chave_periodo(p: str) -> tuple[int, int]:
    ano, s = p.split(".")
    return int(ano), int(s)


def _get(r, campo):
    return r[campo] if isinstance(r, dict) else getattr(r, campo)


def mapear_semestres(periodos: Iterable[str]) -> dict[str, int]:
    k, mapa = 0, {}
    for p in sorted(set(periodos), key=_chave_periodo):
        if p.split(".")[1] in REGULARES:
            k += 1
        mapa[p] = max(k, 1)
    return mapa


def _preparar(registros, disciplinas: dict[str, dict], avisos: list[AvisoIndice]):
    """Filtra para a base ativa e resolve inconsistências, registrando avisos (nunca falha)."""
    ativos = {c for c, d in disciplinas.items() if d.get("ativo", True)}
    fora, regs = set(), []
    for r in registros:
        cod = _get(r, "codigo_disciplina")
        if cod not in ativos:
            fora.add(cod)
            continue
        regs.append({"codigo": cod, "periodo": _get(r, "periodo_letivo"), "situacao": _get(r, "situacao")})
    for cod in sorted(fora):
        avisos.append(AvisoIndice(codigo="DISCIPLINA_FORA_DA_BASE", disciplina=cod,
                                  mensagem=f"{cod} não está na base ativa: ignorada no cálculo."))
    regs.sort(key=lambda x: _chave_periodo(x["periodo"]))
    ultimo = regs[-1]["periodo"] if regs else None
    cumprida_em: dict[str, str] = {}
    for x in regs:
        if x["situacao"] in CUMPRE:
            if x["codigo"] in cumprida_em:
                avisos.append(AvisoIndice(codigo="APROVACAO_REPETIDA", disciplina=x["codigo"],
                                          periodo_letivo=x["periodo"],
                                          mensagem=f"{x['codigo']} já cumprida em {cumprida_em[x['codigo']]}; "
                                                   "vale a primeira."))
            else:
                cumprida_em[x["codigo"]] = x["periodo"]
        elif x["codigo"] in cumprida_em and x["situacao"] != "CANCELADO":
            avisos.append(AvisoIndice(codigo="CURSOU_APOS_APROVACAO", disciplina=x["codigo"],
                                      periodo_letivo=x["periodo"],
                                      mensagem=f"{x['codigo']} aparece como {x['situacao']} depois de cumprida."))
        if x["situacao"] == "CURSANDO" and x["periodo"] != ultimo:
            avisos.append(AvisoIndice(codigo="CURSANDO_ANTIGO", disciplina=x["codigo"], periodo_letivo=x["periodo"],
                                      mensagem=f"{x['codigo']} consta como CURSANDO em {x['periodo']}, que não é o "
                                               "período mais recente: tratada como não cumprida."))
    return regs, cumprida_em


# ------------------------------------------------------------------ índice
def calcular_indice(id_discente: str, registros, disciplinas: dict[str, dict], arestas: list[dict],
                    versao_base: str | None = None) -> IndiceDiscente:
    avisos: list[AvisoIndice] = []
    regs, cumprida_em = _preparar(registros, disciplinas, avisos)
    parametros = {"regra_periodo": REGRA_PERIODO, "situacoes_que_cumprem": sorted(CUMPRE),
                  "estados_que_influenciam": sorted(ESTADOS_QUE_INFLUENCIAM)}
    if not regs:
        avisos.append(AvisoIndice(codigo="SEM_REGISTROS_NA_BASE",
                                  mensagem="Nenhum registro do discente corresponde a disciplinas da base."))
        return IndiceDiscente(id_discente=id_discente, versao_base=versao_base, parametros=parametros,
                              indice_atual=None, periodos=[], avisos=avisos)

    sem = mapear_semestres(x["periodo"] for x in regs)
    k_cumprida = {c: sem[p] for c, p in cumprida_em.items()}
    acons = {c: d["periodo_aconselhado"] for c, d in disciplinas.items()
             if d.get("ativo", True) and d.get("periodo_aconselhado")}
    if not acons:
        avisos.append(AvisoIndice(codigo="BASE_SEM_SEQUENCIA",
                                  mensagem="Nenhuma disciplina da base tem período aconselhado: índice indefinido."))
    g = digrafo_influente(arestas)

    por_k: dict[int, list[dict]] = defaultdict(list)
    for x in regs:
        por_k[sem[x["periodo"]]].append(x)

    periodos = []
    for k in range(1, max(sem.values()) + 1):
        esperadas = {c for c, p in acons.items() if p <= k}
        cumpridas = {c for c, kk in k_cumprida.items() if kk <= k}
        ok = esperadas & cumpridas
        indice = round(100 * len(ok) / len(esperadas), 1) if esperadas else None
        adiantadas = sorted(c for c, kk in k_cumprida.items() if kk == k and acons.get(c, 0) > k)
        viol = []
        for x in por_k.get(k, []):
            if x["situacao"] in ("CANCELADO", "DISPENSADO") or x["codigo"] not in g:
                continue
            for base in g.predecessors(x["codigo"]):
                if k_cumprida.get(base, 10 ** 6) >= k:
                    e = g.edges[base, x["codigo"]]
                    viol.append(Violacao(disciplina=x["codigo"], base_faltante=base, tipo=e["tipo"], peso=e["peso"]))
        periodos.append(IndicePeriodo(
            k=k, periodos_letivos=sorted({x["periodo"] for x in por_k.get(k, [])}, key=_chave_periodo),
            indice=indice, esperadas=len(esperadas), cumpridas_esperadas=len(ok),
            atrasadas=sorted(esperadas - cumpridas), adiantadas=adiantadas,
            cursadas=[Cursada(codigo=x["codigo"], periodo_letivo=x["periodo"], situacao=x["situacao"])
                      for x in por_k.get(k, [])],
            violacoes_ordem=sorted(viol, key=lambda v: (v.disciplina, v.base_faltante)),
        ))
    return IndiceDiscente(id_discente=id_discente, versao_base=versao_base, parametros=parametros,
                          indice_atual=periodos[-1].indice if periodos else None, periodos=periodos, avisos=avisos)


def calcular_indices(registros, disciplinas, arestas, versao_base=None) -> list[IndiceDiscente]:
    """Agrupa por discente (para o upload com vários alunos)."""
    grupos = defaultdict(list)
    for r in registros:
        grupos[_get(r, "id_discente")].append(r)
    return [calcular_indice(i, rs, disciplinas, arestas, versao_base) for i, rs in sorted(grupos.items())]


# ------------------------------------------------------------------ estados dos nós
def estados_dos_nos(registros, disciplinas: dict[str, dict], arestas: list[dict]) -> list[EstadoNo]:
    avisos: list[AvisoIndice] = []
    regs, cumprida_em = _preparar(registros, disciplinas, avisos)
    ultimo = regs[-1]["periodo"] if regs else None
    cursando = {x["codigo"] for x in regs if x["situacao"] == "CURSANDO" and x["periodo"] == ultimo}
    g = digrafo_influente(arestas)
    por_cod = defaultdict(list)
    for x in regs:
        por_cod[x["codigo"]].append(Cursada(codigo=x["codigo"], periodo_letivo=x["periodo"], situacao=x["situacao"]))

    saida = []
    for cod, d in disciplinas.items():
        if not d.get("ativo", True):
            continue
        faltam = []
        if cod in g:
            for base in sorted(g.predecessors(cod)):
                if base not in cumprida_em:
                    e = g.edges[base, cod]
                    faltam.append(BaseFaltante(origem=base, tipo=e["tipo"], peso=e["peso"]))
        if cod in cumprida_em:
            status, faltam_vis = "concluido", []
        elif cod in cursando:
            status, faltam_vis = "cursando", faltam
        elif faltam:
            status, faltam_vis = "bloqueado", faltam
        else:
            status, faltam_vis = "disponivel", []
        saida.append(EstadoNo(codigo=cod, status=status, bases_faltantes=faltam_vis,
                              alerta_defasagem=(status == "cursando" and bool(faltam)),
                              registros=por_cod.get(cod, [])))
    return saida
