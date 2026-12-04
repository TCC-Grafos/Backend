"""Importação e versionamento da base de conhecimento curricular.

Lê os quatro CSVs de `dados/base/`, valida tudo e gera:

  * carga_<rotulo>.sql – script idempotente que atualiza o banco e registra a versão
  * grafo.json         – grafo no formato da API (modo revisão: todas as relações com seu estado)
  * relatorio.md       – cruzamento relatos x arestas (lacunas e divergências)

Regras da recarga (ver docs/versionamento_e_recarga.md):
  * a carga escreve SÓ os valores de base (peso, status_validacao, fonte, observação);
    os ajustes docentes (peso_docente, status_docente) NUNCA são tocados;
  * relação que saiu do CSV não é apagada: vira `ativa = FALSE` (mantém o ajuste docente e o histórico);
  * cada conteúdo distinto de base gera UMA versão (identificada pelo SHA-256 do conteúdo).
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import networkx as nx

from .csvutil import ler_arquivo
from .grafo import montar_grafo

NUCLEOS = {"basico", "diretivo", "livre", "segundo_ciclo"}
TIPOS_DEP = {"prerequisito_formal", "aconselhada", "conceitual"}
TIPOS_ORDEM = {"prerequisito_formal", "aconselhada"}  # não podem formar ciclo
FONTES = {"ppc", "ementa", "relato", "docente"}
STATUS_VALID = {"proposta", "confirmada", "divergente", "descartada"}
PAPEIS = {"ajudou", "teria_ajudado"}
COBERTURAS = {"coberto", "parcial", "nao_coberto", "nao_avaliado"}
# Vocabulários alinhados ao questionário (Google Forms), seção 4 — "Conhecimentos anteriores":
#   situacao   <- afirmações L1 (primeiras aulas), L3 (exercícios/atividades), L4 (provas/avaliações)
#   como_lidou <- "O que você fez para lidar com essa falta de conhecimento?"
SITUACOES_RELATO = {"primeiras_aulas", "exercicios_atividades", "provas_avaliacoes", "outra"}
COMO_LIDOU = {
    "estudo_proprio": "Estudei por conta própria", "colegas": "Ajuda de colegas",
    "professor": "Ajuda do(a) professor(a)", "monitoria": "Monitoria", "internet": "Internet",
    "ia": "Ferramentas de IA", "curso_externo": "Curso/aulas externas",
    "sem_acao": "Continuei sem ação específica", "trancou_cancelou": "Tranquei/cancelei",
    "reprovou": "Não consegui concluir / reprovei", "outro": "Outro",
}

RE_CODIGO = re.compile(r"^[A-Za-z0-9._-]{2,20}$")
RE_PERIODO = re.compile(r"^\d{4}\.[0-4]$")
RE_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RE_ROTULO = re.compile(r"^[A-Za-z0-9._-]{1,40}$")

COLUNAS = {
    "disciplinas": ["codigo", "nome", "carga_horaria", "nucleo", "periodo_aconselhado", "ementa", "fonte_ementa"],
    "topicos": ["id", "disciplina_codigo", "descricao"],
    "dependencias": ["origem", "destino", "tipo", "peso", "fonte", "status_validacao", "topicos", "observacao"],
    "relatos": ["id", "rodada", "disciplina_cursada", "conteudo_faltante", "situacao", "situacao_detalhe",
                "disciplina_anterior", "papel", "como_lidou", "grupo", "topico_id", "cobertura_ementa",
                "divergencia", "periodo_letivo", "coletado_em"],
}
OBRIGATORIAS = {
    "disciplinas": ["codigo", "nome", "carga_horaria", "nucleo"],
    "topicos": ["id", "disciplina_codigo", "descricao"],
    "dependencias": ["origem", "destino", "tipo", "fonte"],
    "relatos": ["id", "disciplina_cursada", "conteudo_faltante"],
}


@dataclass
class Problema:
    arquivo: str
    linha: int | None
    mensagem: str

    def __str__(self) -> str:
        onde = f"{self.arquivo}:{self.linha}" if self.linha else self.arquivo
        return f"[{onde}] {self.mensagem}"


@dataclass
class Base:
    disciplinas: dict[str, dict] = field(default_factory=dict)
    topicos: dict[str, dict] = field(default_factory=dict)
    dependencias: list[dict] = field(default_factory=list)
    relatos: list[dict] = field(default_factory=list)
    erros: list[Problema] = field(default_factory=list)
    avisos: list[Problema] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.erros

    # ---------------------------------------------------------- visões derivadas
    def disciplinas_para_grafo(self) -> list[dict]:
        return [{**d, "ativo": True} for d in self.disciplinas.values()]

    def arestas_para_grafo(self) -> list[dict]:
        """Arestas no formato canônico (valores de base, sem ajuste docente)."""
        return [{"origem": x["origem"], "destino": x["destino"], "tipo": x["tipo"], "fonte": x["fonte"],
                 "peso_base": x["peso"], "status_base": x["status_validacao"], "topicos": x["topicos"],
                 "observacao": x["observacao"], "ativa": True} for x in self.dependencias]

    def relatos_por_par(self) -> dict[tuple[str, str], list[str]]:
        par = defaultdict(list)
        for r in self.relatos:
            if r["disciplina_anterior"]:
                par[(r["disciplina_anterior"], r["disciplina_cursada"])].append(r["id"])
        return dict(par)

    def grafo(self, tipos: set[str] | None = None) -> nx.MultiDiGraph:
        g = nx.MultiDiGraph()
        for cod, d in self.disciplinas.items():
            g.add_node(cod, **d)
        for dep in self.dependencias:
            if tipos is None or dep["tipo"] in tipos:
                g.add_edge(dep["origem"], dep["destino"], key=dep["tipo"], **dep)
        return g

    def assinatura(self) -> str:
        """SHA-256 do conteúdo canônico da base (independe de ordem de linhas, separador e encoding)."""
        conteudo = {
            "disciplinas": sorted(self.disciplinas.values(), key=lambda d: d["codigo"]),
            "topicos": sorted(self.topicos.values(), key=lambda t: t["id"]),
            "dependencias": sorted(self.dependencias, key=lambda x: (x["origem"], x["destino"], x["tipo"])),
            "relatos": sorted(self.relatos, key=lambda r: r["id"]),
        }
        canon = json.dumps(conteudo, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canon.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------- leitura
def _ler(pasta: Path, nome: str, base: Base) -> list[tuple[int, dict]]:
    arq = pasta / f"{nome}.csv"
    if not arq.exists():
        if nome == "relatos":  # relatos são opcionais na carga inicial
            base.avisos.append(Problema(arq.name, None, "arquivo ausente – nenhum relato importado"))
            return []
        base.erros.append(Problema(arq.name, None, "arquivo obrigatório ausente"))
        return []
    leitura = ler_arquivo(arq)
    if not leitura.cabecalho_ok:
        for p in leitura.problemas:
            base.erros.append(Problema(arq.name, p.linha, p.mensagem))
        return []
    cab = leitura.cabecalho
    faltando = [c for c in OBRIGATORIAS[nome] if c not in cab]
    if faltando:
        base.erros.append(Problema(arq.name, 1, f"colunas obrigatórias ausentes: {', '.join(faltando)}"))
        return []
    extras = [c for c in cab if c not in COLUNAS[nome]]
    if extras:
        base.avisos.append(Problema(arq.name, 1, f"colunas ignoradas: {', '.join(extras)}"))
    ruins = {p.linha for p in leitura.problemas if p.codigo == "CAMPOS_EXTRAS"}
    for p in leitura.problemas:
        if p.codigo == "CAMPOS_EXTRAS":
            base.erros.append(Problema(arq.name, p.linha, p.mensagem))
    saida = []
    for n, ln in leitura.linhas:
        if n in ruins:
            continue
        for c in COLUNAS[nome]:
            ln.setdefault(c, "")
        saida.append((n, ln))
    return saida


def _vazio_none(v: str) -> str | None:
    return v if v != "" else None


def data_valida(texto: str) -> bool:
    """Formato AAAA-MM-DD E data existente no calendário (2026-02-31 é inválida)."""
    if not RE_DATA.match(texto):
        return False
    try:
        date.fromisoformat(texto)
        return True
    except ValueError:
        return False


def carregar(pasta: str | Path, hoje: date | None = None) -> Base:
    pasta = Path(pasta)
    hoje = hoje or date.today()
    b = Base()

    # --- disciplinas
    for n, ln in _ler(pasta, "disciplinas", b):
        arq = "disciplinas.csv"
        cod = ln["codigo"]
        if not RE_CODIGO.match(cod):
            b.erros.append(Problema(arq, n, f"código inválido: {cod!r}")); continue
        if cod in b.disciplinas:
            b.erros.append(Problema(arq, n, f"código duplicado: {cod}")); continue
        if not ln["nome"]:
            b.erros.append(Problema(arq, n, "nome vazio")); continue
        try:
            ch = int(ln["carga_horaria"]); assert ch > 0
        except (ValueError, AssertionError):
            b.erros.append(Problema(arq, n, f"carga_horaria inválida: {ln['carga_horaria']!r}")); continue
        if ln["nucleo"] not in NUCLEOS:
            b.erros.append(Problema(arq, n, f"nucleo inválido: {ln['nucleo']!r} (use {sorted(NUCLEOS)})")); continue
        per = None
        if ln["periodo_aconselhado"]:
            try:
                per = int(ln["periodo_aconselhado"]); assert 1 <= per <= 12
            except (ValueError, AssertionError):
                b.erros.append(Problema(arq, n, f"periodo_aconselhado inválido: {ln['periodo_aconselhado']!r}")); continue
        if not ln["ementa"]:
            b.avisos.append(Problema(arq, n, f"{cod} sem ementa – não dá para cruzar relatos com ela"))
        b.disciplinas[cod] = {
            "codigo": cod, "nome": ln["nome"], "carga_horaria": ch, "nucleo": ln["nucleo"],
            "periodo_aconselhado": per, "ementa": _vazio_none(ln["ementa"]),
            "fonte_ementa": _vazio_none(ln["fonte_ementa"]),
        }

    if not b.disciplinas and not b.erros:
        b.erros.append(Problema("disciplinas.csv", None, "nenhuma disciplina na base"))

    # --- tópicos
    for n, ln in _ler(pasta, "topicos", b):
        arq = "topicos.csv"
        tid, disc = ln["id"], ln["disciplina_codigo"]
        if tid in b.topicos:
            b.erros.append(Problema(arq, n, f"id duplicado: {tid}")); continue
        if disc not in b.disciplinas:
            b.erros.append(Problema(arq, n, f"disciplina inexistente: {disc}")); continue
        if not ln["descricao"]:
            b.erros.append(Problema(arq, n, "descricao vazia")); continue
        b.topicos[tid] = {"id": tid, "disciplina_codigo": disc, "descricao": ln["descricao"]}

    # --- dependências
    vistos = set()
    for n, ln in _ler(pasta, "dependencias", b):
        arq = "dependencias.csv"
        o, d, t = ln["origem"], ln["destino"], ln["tipo"]
        ruim = False
        for papel, cod in (("origem", o), ("destino", d)):
            if cod not in b.disciplinas:
                b.erros.append(Problema(arq, n, f"{papel} inexistente: {cod}")); ruim = True
        if ruim:
            continue
        if o == d:
            b.erros.append(Problema(arq, n, f"aresta de {o} para ela mesma")); continue
        if t not in TIPOS_DEP:
            b.erros.append(Problema(arq, n, f"tipo inválido: {t!r} (use {sorted(TIPOS_DEP)})")); continue
        if ln["fonte"] not in FONTES:
            b.erros.append(Problema(arq, n, f"fonte inválida: {ln['fonte']!r} (use {sorted(FONTES)})")); continue
        status = ln["status_validacao"] or "proposta"
        if status not in STATUS_VALID:
            b.erros.append(Problema(arq, n, f"status_validacao inválido: {status!r}")); continue
        try:
            peso = float((ln["peso"] or "0.5").replace(",", ".")); assert 0 <= peso <= 1
        except (ValueError, AssertionError):
            b.erros.append(Problema(arq, n, f"peso deve estar entre 0 e 1: {ln['peso']!r}")); continue
        if (o, d, t) in vistos:
            b.erros.append(Problema(arq, n, f"aresta duplicada {o}->{d} ({t})")); continue
        vistos.add((o, d, t))
        tops = [x.strip() for x in ln["topicos"].split("|") if x.strip()]
        tops_ok = []
        for tp in tops:
            if tp not in b.topicos:
                b.erros.append(Problema(arq, n, f"tópico inexistente: {tp}")); ruim = True
            elif b.topicos[tp]["disciplina_codigo"] != o:
                b.erros.append(Problema(arq, n, f"tópico {tp} não pertence à disciplina de origem {o}")); ruim = True
            else:
                tops_ok.append(tp)
        if ruim:
            continue
        po, pd = b.disciplinas[o]["periodo_aconselhado"], b.disciplinas[d]["periodo_aconselhado"]
        if t in TIPOS_ORDEM and po and pd and po >= pd:
            b.avisos.append(Problema(arq, n, f"{o} (período {po}) é base de {d} (período {pd}) – "
                                             "ordem conflita com a sequência aconselhada"))
        b.dependencias.append({
            "origem": o, "destino": d, "tipo": t, "peso": round(peso, 2), "fonte": ln["fonte"],
            "status_validacao": status, "topicos": tops_ok, "observacao": _vazio_none(ln["observacao"]),
        })

    # ciclos
    g_ordem = nx.DiGraph([(x["origem"], x["destino"]) for x in b.dependencias if x["tipo"] in TIPOS_ORDEM])
    for ciclo in nx.simple_cycles(g_ordem):
        b.erros.append(Problema("dependencias.csv", None,
                                "ciclo em pré-requisito/sequência aconselhada: " + " -> ".join(ciclo + [ciclo[0]])))
    g_todas = nx.DiGraph([(x["origem"], x["destino"]) for x in b.dependencias])
    for ciclo in nx.simple_cycles(g_todas):
        if not all(g_ordem.has_edge(a, c) for a, c in zip(ciclo, ciclo[1:] + ciclo[:1])):
            b.avisos.append(Problema("dependencias.csv", None,
                                     "ciclo envolvendo dependência conceitual: " + " -> ".join(ciclo + [ciclo[0]])))

    # --- relatos
    ids = set()
    for n, ln in _ler(pasta, "relatos", b):
        arq = "relatos.csv"
        rid = ln["id"]
        if rid in ids:
            b.erros.append(Problema(arq, n, f"id duplicado: {rid}")); continue
        if ln["disciplina_cursada"] not in b.disciplinas:
            b.erros.append(Problema(arq, n, f"disciplina_cursada inexistente: {ln['disciplina_cursada']}")); continue
        ant = _vazio_none(ln["disciplina_anterior"])
        if ant and ant not in b.disciplinas:
            b.erros.append(Problema(arq, n, f"disciplina_anterior inexistente: {ant}")); continue
        if ant == ln["disciplina_cursada"]:
            b.erros.append(Problema(arq, n, "disciplina_anterior igual à cursada")); continue
        if not ln["conteudo_faltante"]:
            b.erros.append(Problema(arq, n, "conteudo_faltante vazio")); continue
        papel = _vazio_none(ln["papel"])
        if papel and papel not in PAPEIS:
            b.erros.append(Problema(arq, n, f"papel inválido: {papel!r} (use {sorted(PAPEIS)})")); continue
        if ant and not papel:
            b.avisos.append(Problema(arq, n, f"{rid}: disciplina_anterior informada sem papel (ajudou/teria_ajudado)"))
        sit = _vazio_none(ln["situacao"])
        if sit and sit not in SITUACOES_RELATO:
            b.erros.append(Problema(arq, n, f"situacao inválida: {sit!r} (use {sorted(SITUACOES_RELATO)})")); continue
        lidou = [x.strip() for x in ln["como_lidou"].split("|") if x.strip()]
        invalidos = [x for x in lidou if x not in COMO_LIDOU]
        if invalidos:
            b.erros.append(Problema(arq, n, f"como_lidou inválido: {', '.join(invalidos)} (use {sorted(COMO_LIDOU)})"))
            continue
        cob = ln["cobertura_ementa"] or "nao_avaliado"
        if cob not in COBERTURAS:
            b.erros.append(Problema(arq, n, f"cobertura_ementa inválida: {cob!r}")); continue
        top = _vazio_none(ln["topico_id"])
        if top and top not in b.topicos:
            b.erros.append(Problema(arq, n, f"topico_id inexistente: {top}")); continue
        if top and ant and b.topicos[top]["disciplina_codigo"] != ant:
            b.avisos.append(Problema(arq, n, f"{rid}: tópico {top} não é da disciplina_anterior {ant}"))
        per = _vazio_none(ln["periodo_letivo"])
        if per and not RE_PERIODO.match(per):
            b.erros.append(Problema(arq, n, f"periodo_letivo inválido: {per!r} (use AAAA.S)")); continue
        data = _vazio_none(ln["coletado_em"])
        if data and not data_valida(data):
            b.erros.append(Problema(arq, n, f"coletado_em inválido: {data!r} (use uma data existente, AAAA-MM-DD)"))
            continue
        if data and date.fromisoformat(data) > hoje:
            b.erros.append(Problema(arq, n, f"coletado_em no futuro: {data}")); continue
        try:
            rodada = int(ln["rodada"] or 1); assert rodada >= 1
        except (ValueError, AssertionError):
            b.erros.append(Problema(arq, n, f"rodada inválida: {ln['rodada']!r}")); continue
        ids.add(rid)
        b.relatos.append({
            "id": rid, "rodada": rodada, "disciplina_cursada": ln["disciplina_cursada"],
            "conteudo_faltante": ln["conteudo_faltante"], "situacao": sit,
            "situacao_detalhe": _vazio_none(ln["situacao_detalhe"]),
            "disciplina_anterior": ant, "papel": papel, "como_lidou": lidou,
            "grupo": _vazio_none(ln["grupo"]),
            "topico_id": top, "cobertura_ementa": cob, "divergencia": _vazio_none(ln["divergencia"]),
            "periodo_letivo": per, "coletado_em": data,
        })
    return b


# ------------------------------------------------------------- cruzamento
def cruzar_relatos(b: Base) -> dict:
    """Cruza pares (anterior -> cursada) citados nos relatos com as arestas da base."""
    arestas = defaultdict(list)
    for dep in b.dependencias:
        arestas[(dep["origem"], dep["destino"])].append(dep)
    por_par = defaultdict(list)
    for r in b.relatos:
        if r["disciplina_anterior"]:
            por_par[(r["disciplina_anterior"], r["disciplina_cursada"])].append(r)

    sem_aresta, apoiadas = [], []
    for par, rs in sorted(por_par.items()):
        if par in arestas:
            apoiadas.append({"par": par, "relatos": [r["id"] for r in rs],
                             "tipos": [d["tipo"] for d in arestas[par]],
                             "estados": [d["status_validacao"] for d in arestas[par]]})
        else:
            sem_aresta.append({"par": par, "relatos": [r["id"] for r in rs]})
    sem_relato = sorted(p for p in arestas if p not in por_par)
    lacunas = [r for r in b.relatos if r["cobertura_ementa"] in ("parcial", "nao_coberto")]
    divergencias = [r for r in b.relatos if r["divergencia"]]
    nao_avaliados = [r["id"] for r in b.relatos if r["cobertura_ementa"] == "nao_avaliado"]
    grupos = defaultdict(list)
    for r in b.relatos:
        grupos[r["grupo"] or "(sem grupo)"].append(r["id"])
    return {"sem_aresta": sem_aresta, "apoiadas": apoiadas, "sem_relato": sem_relato,
            "lacunas": lacunas, "divergencias": divergencias, "nao_avaliados": nao_avaliados,
            "grupos": dict(sorted(grupos.items()))}


# ------------------------------------------------------------------ SQL
def _sql(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "NULL" if not v else "ARRAY[" + ", ".join(_sql(x) for x in v) + "]::TEXT[]"
    return "'" + str(v).replace("'", "''") + "'"


def gerar_sql(b: Base, rotulo: str, descricao: str | None = None) -> str:
    """Script idempotente (sem BEGIN/COMMIT: quem executa abre a transação).

    Reexecutar o mesmo conteúdo não cria versão nova nem altera ajustes docentes.
    """
    if not b.ok:
        raise ValueError("base com erros não gera carga")
    if not RE_ROTULO.match(rotulo):
        raise ValueError(f"rótulo inválido: {rotulo!r} (letras, números, ponto, _ ou -)")
    out = ["-- Gerado por bict_kb.base – não editar à mão; edite os CSVs e rode de novo.",
           f"-- Versão {rotulo} | sha256 {b.assinatura()}", ""]

    # disciplinas: upsert + desativa as que saíram do CSV
    for d in b.disciplinas.values():
        out.append(
            "INSERT INTO disciplina (codigo, nome, carga_horaria, nucleo, periodo_aconselhado, ementa, fonte_ementa, ativo) "
            f"VALUES ({_sql(d['codigo'])}, {_sql(d['nome'])}, {d['carga_horaria']}, {_sql(d['nucleo'])}, "
            f"{_sql(d['periodo_aconselhado'])}, {_sql(d['ementa'])}, {_sql(d['fonte_ementa'])}, TRUE) "
            "ON CONFLICT (codigo) DO UPDATE SET nome=EXCLUDED.nome, carga_horaria=EXCLUDED.carga_horaria, "
            "nucleo=EXCLUDED.nucleo, periodo_aconselhado=EXCLUDED.periodo_aconselhado, ementa=EXCLUDED.ementa, "
            "fonte_ementa=EXCLUDED.fonte_ementa, ativo=TRUE, atualizado_em=now();")
    cods = ", ".join(_sql(c) for c in b.disciplinas)
    out.append(f"UPDATE disciplina SET ativo = FALSE, atualizado_em = now() WHERE ativo AND codigo NOT IN ({cods});")
    out.append("")

    for t in b.topicos.values():
        out.append(
            f"INSERT INTO topico (id, disciplina_codigo, descricao) VALUES ({_sql(t['id'])}, "
            f"{_sql(t['disciplina_codigo'])}, {_sql(t['descricao'])}) "
            "ON CONFLICT (id) DO UPDATE SET disciplina_codigo=EXCLUDED.disciplina_codigo, descricao=EXCLUDED.descricao;")
    out.append("")

    # dependências: SÓ colunas de base. peso_docente/status_docente/ajustado_* nunca aparecem aqui.
    for dep in b.dependencias:
        out.append(
            "INSERT INTO dependencia (origem, destino, tipo, peso, fonte, status_validacao, observacao, ativa) "
            f"VALUES ({_sql(dep['origem'])}, {_sql(dep['destino'])}, {_sql(dep['tipo'])}, {dep['peso']}, "
            f"{_sql(dep['fonte'])}, {_sql(dep['status_validacao'])}, {_sql(dep['observacao'])}, TRUE) "
            "ON CONFLICT (origem, destino, tipo) DO UPDATE SET peso=EXCLUDED.peso, fonte=EXCLUDED.fonte, "
            "status_validacao=EXCLUDED.status_validacao, observacao=EXCLUDED.observacao, ativa=TRUE, "
            "atualizado_em=now();")
        sel = (f"(SELECT id FROM dependencia WHERE origem={_sql(dep['origem'])} AND destino={_sql(dep['destino'])} "
               f"AND tipo={_sql(dep['tipo'])})")
        out.append(f"DELETE FROM dependencia_topico WHERE dependencia_id = {sel};")
        for tp in dep["topicos"]:
            out.append(f"INSERT INTO dependencia_topico (dependencia_id, topico_id) VALUES ({sel}, {_sql(tp)});")
    if b.dependencias:
        chaves = ", ".join(f"({_sql(x['origem'])}, {_sql(x['destino'])}, {_sql(x['tipo'])}::tipo_dependencia_t)"
                           for x in b.dependencias)
        out.append("UPDATE dependencia SET ativa = FALSE, atualizado_em = now() "
                   f"WHERE ativa AND (origem, destino, tipo) NOT IN ({chaves});")
    else:
        out.append("UPDATE dependencia SET ativa = FALSE, atualizado_em = now() WHERE ativa;")
    out.append("")

    cols = ["id", "rodada", "disciplina_cursada", "conteudo_faltante", "situacao", "situacao_detalhe",
            "disciplina_anterior", "papel", "como_lidou", "grupo", "topico_id", "cobertura_ementa", "divergencia",
            "periodo_letivo", "coletado_em"]
    upd = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols[1:])
    for r in b.relatos:
        vals = ", ".join(_sql(r[c]) for c in cols)
        out.append(f"INSERT INTO relato ({', '.join(cols)}) VALUES ({vals}) ON CONFLICT (id) DO UPDATE SET {upd};")
    out.append("")

    # versão: mesmo conteúdo => mesma versão (DO NOTHING). Rótulo repetido com conteúdo novo => erro (UNIQUE).
    snapshot = json.dumps(montar_grafo(b.disciplinas_para_grafo(), b.arestas_para_grafo(),
                                       b.relatos_por_par(), modo="revisao"), ensure_ascii=False)
    resumo = json.dumps({"disciplinas": len(b.disciplinas), "topicos": len(b.topicos),
                         "dependencias": len(b.dependencias), "relatos": len(b.relatos),
                         "estados": dict(Counter(x["status_validacao"] for x in b.dependencias))},
                        ensure_ascii=False)
    out.append("INSERT INTO versao_base (rotulo, sha256, descricao, resumo, snapshot) VALUES "
               f"({_sql(rotulo)}, {_sql(b.assinatura())}, {_sql(descricao)}, {_sql(resumo)}::jsonb, "
               f"{_sql(snapshot)}::jsonb) ON CONFLICT (sha256) DO NOTHING;")
    out.append(f"UPDATE versao_base SET aplicada_em = clock_timestamp() WHERE sha256 = {_sql(b.assinatura())};")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ relatório
def gerar_relatorio(b: Base, cruz: dict) -> str:
    nome = lambda c: f"{c} ({b.disciplinas[c]['nome']})"  # noqa: E731
    L = ["# Relatório da importação da base", "",
         f"- Disciplinas: {len(b.disciplinas)}", f"- Tópicos: {len(b.topicos)}",
         f"- Dependências: {len(b.dependencias)}", f"- Relatos: {len(b.relatos)}",
         f"- Erros: {len(b.erros)} | Avisos: {len(b.avisos)}"]
    if b.ok:
        L.append(f"- Assinatura (sha256): `{b.assinatura()}`")
    L.append("")
    if b.erros:
        L += ["## Erros (a carga NÃO foi gerada)", ""] + [f"- {p}" for p in b.erros] + [""]
    if b.avisos:
        L += ["## Avisos", ""] + [f"- {p}" for p in b.avisos] + [""]
    if not b.ok:
        return "\n".join(L) + "\n"
    estados = Counter(x["status_validacao"] for x in b.dependencias)
    L += ["## Estados das relações (só `confirmada` influencia cálculos – ver politica.py)", ""]
    L += [f"- {k}: {v}" for k, v in sorted(estados.items())] + [""]
    L += ["## Pares citados em relatos que NÃO têm aresta na base",
          "Candidatos a nova dependência – revisar com a ementa antes de incluir.", ""]
    L += [f"- {nome(o)} → {nome(d)}: relatos {', '.join(ids)}" for (o, d), ids in
          ((x["par"], x["relatos"]) for x in cruz["sem_aresta"])] or ["- nenhum"]
    L += ["", "## Arestas com apoio de relatos", ""]
    L += [f"- {nome(o)} → {nome(d)} [{', '.join(f'{t}/{e}' for t, e in zip(x['tipos'], x['estados']))}]: "
          f"relatos {', '.join(x['relatos'])}" for x in cruz["apoiadas"] for (o, d) in [x["par"]]] or ["- nenhuma"]
    L += ["", "## Arestas sem nenhum relato (ainda sem evidência da coleta)", ""]
    L += [f"- {nome(o)} → {nome(d)}" for o, d in cruz["sem_relato"]] or ["- nenhuma"]
    L += ["", "## Lacunas de cobertura da ementa (parcial / não coberto)", ""]
    L += [f"- {r['id']}: {r['conteudo_faltante']} – {r['cobertura_ementa']}" for r in cruz["lacunas"]] or ["- nenhuma"]
    L += ["", "## Divergências registradas", ""]
    L += [f"- {r['id']}: {r['divergencia']}" for r in cruz["divergencias"]] or ["- nenhuma"]
    if cruz["nao_avaliados"]:
        L += ["", f"Relatos ainda não cruzados com a ementa: {', '.join(cruz['nao_avaliados'])}"]
    if b.relatos:
        sits = Counter(r["situacao"] or "(não informada)" for r in b.relatos)
        lid = Counter(x for r in b.relatos for x in r["como_lidou"])
        L += ["", "## Situação em que a falta apareceu (comparável a L1/L3/L4 do questionário)", ""]
        L += [f"- {k}: {v}" for k, v in sits.most_common()]
        L += ["", "## Como lidou (mesmas opções do questionário)", ""]
        L += [f"- {COMO_LIDOU[k]}: {v}" for k, v in lid.most_common()] or ["- nenhum informado"]
    L += ["", "## Grupos de relatos semelhantes", ""]
    L += [f"- {g}: {', '.join(ids)}" for g, ids in cruz["grupos"].items()]
    return "\n".join(L) + "\n"


def importar(pasta_base: str | Path, pasta_saida: str | Path, rotulo: str = "rascunho",
             descricao: str | None = None) -> Base:
    b = carregar(pasta_base)
    saida = Path(pasta_saida)
    saida.mkdir(parents=True, exist_ok=True)
    cruz = cruzar_relatos(b) if b.ok else {}
    (saida / "relatorio.md").write_text(gerar_relatorio(b, cruz), encoding="utf-8")
    if b.ok:
        (saida / f"carga_{rotulo}.sql").write_text(gerar_sql(b, rotulo, descricao), encoding="utf-8")
        grafo = montar_grafo(b.disciplinas_para_grafo(), b.arestas_para_grafo(), b.relatos_por_par(), "revisao")
        (saida / "grafo.json").write_text(json.dumps(grafo, ensure_ascii=False, indent=2), encoding="utf-8")
    return b
