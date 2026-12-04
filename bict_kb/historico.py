"""Contrato do CSV de histórico acadêmico – versão 1.0.

Uso no backend (FastAPI):

    from bict_kb.historico import validar_historico
    resultado = validar_historico(arquivo_bytes, codigos_da_base)
    return resultado.model_dump()

Política: tudo ou nada. Se houver QUALQUER erro, `status = "invalido"` e nada
deve ser gravado. Avisos não bloqueiam a importação.
A especificação legível está em docs/contrato_csv_historico.md.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel

from .csvutil import decodificar, ler_csv, normalizar_chave

CONTRATO_VERSAO = "1.1"
TAMANHO_MAXIMO = 5 * 1024 * 1024  # 5 MB
LINHAS_MAXIMAS = 50_000

Situacao = Literal["APROVADO", "REPROVADO", "REPROVADO_FALTA", "TRANCADO", "CANCELADO", "CURSANDO", "DISPENSADO"]

COLUNAS_OBRIGATORIAS = ["id_discente", "codigo_disciplina", "periodo_letivo", "situacao"]
COLUNAS_OPCIONAIS = ["nota", "frequencia", "nome_disciplina", "carga_horaria"]

# Apelidos de cabeçalho aceitos (já normalizados: minúsculo, sem acento, espaço -> _)
APELIDOS_COLUNA = {
    "codigo": "codigo_disciplina", "cod_disciplina": "codigo_disciplina", "componente": "codigo_disciplina",
    "periodo": "periodo_letivo", "ano_periodo": "periodo_letivo", "semestre": "periodo_letivo",
    "status": "situacao", "resultado": "situacao",
    "media": "nota", "media_final": "nota",
    "freq": "frequencia", "frequencia_%": "frequencia",
    "disciplina": "nome_disciplina", "nome_componente": "nome_disciplina",
    "ch": "carga_horaria",
}

# Colunas com dado pessoal identificável: o arquivo inteiro é rejeitado (RNF03 / LGPD)
COLUNAS_PROIBIDAS = {"nome", "nome_discente", "nome_aluno", "aluno", "discente", "matricula", "cpf", "rg",
                     "email", "e_mail", "telefone", "celular", "data_nascimento", "nascimento", "nome_mae"}

# Rótulos do SIGAA e variações comuns -> situação canônica
APELIDOS_SITUACAO = {
    "APROVADO": "APROVADO", "APR": "APROVADO", "AP": "APROVADO",
    "APROVADO_POR_NOTA": "APROVADO", "APROVADO_POR_MEDIA": "APROVADO",
    "REPROVADO": "REPROVADO", "REP": "REPROVADO", "REPROVADO_POR_NOTA": "REPROVADO",
    "REPROVADO_POR_MEDIA": "REPROVADO",
    "REPROVADO_FALTA": "REPROVADO_FALTA", "REPROVADO_POR_FALTA": "REPROVADO_FALTA", "REPF": "REPROVADO_FALTA",
    "REPROVADO_POR_MEDIA_E_POR_FALTA": "REPROVADO_FALTA", "REPROVADO_POR_NOTA_E_FALTA": "REPROVADO_FALTA",
    "REPMF": "REPROVADO_FALTA", "REPNF": "REPROVADO_FALTA",
    "TRANCADO": "TRANCADO", "TRANC": "TRANCADO", "TRANCAMENTO": "TRANCADO",
    "CANCELADO": "CANCELADO", "CANC": "CANCELADO",
    "CURSANDO": "CURSANDO", "MATRICULADO": "CURSANDO", "MATR": "CURSANDO", "EM_CURSO": "CURSANDO",
    "DISPENSADO": "DISPENSADO", "DISP": "DISPENSADO", "APROVEITAMENTO": "DISPENSADO",
    "APROVEITADO": "DISPENSADO", "CUMPRIU": "DISPENSADO", "INCORPORADO": "DISPENSADO",
}
SITUACOES_COM_NOTA = {"APROVADO", "REPROVADO"}
SITUACOES_SEM_NOTA = {"TRANCADO", "CANCELADO", "CURSANDO"}

RE_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
RE_PARECE_MATRICULA = re.compile(r"^\d{8,12}$")
RE_PERIODO = re.compile(r"^(\d{4})\.([0-4])$")
RE_CODIGO = re.compile(r"^[A-Za-z0-9._-]{2,20}$")


# ------------------------------------------------------------------ modelos
class Ocorrencia(BaseModel):
    linha: Optional[int] = None    # linha no arquivo (cabeçalho = 1); None = arquivo inteiro
    coluna: Optional[str] = None
    codigo: str                    # código estável – o front mapeia para o texto da UI
    mensagem: str                  # texto pronto em português (fallback)


class RegistroHistorico(BaseModel):
    linha: int
    id_discente: str
    codigo_disciplina: str
    periodo_letivo: str
    situacao: Situacao
    nota: Optional[float] = None
    frequencia: Optional[float] = None
    na_base: bool                  # False = disciplina fora da base de conhecimento


class Resumo(BaseModel):
    linhas_lidas: int = 0
    linhas_validas: int = 0
    linhas_com_erro: int = 0
    discentes: int = 0
    disciplinas_fora_da_base: list[str] = []


class ResultadoImportacao(BaseModel):
    contrato_versao: str = CONTRATO_VERSAO
    status: Literal["valido", "valido_com_avisos", "invalido"]
    resumo: Resumo
    erros: list[Ocorrencia] = []
    avisos: list[Ocorrencia] = []
    registros: list[RegistroHistorico] = []


# ---------------------------------------------------------------- utilitários
def _norm_situacao(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.strip().upper())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return "_".join(s.replace("-", " ").split())


def _numero(s: str) -> float:
    return float(s.replace("%", "").replace(",", ".").strip())


def _fim(erros, avisos, resumo, registros) -> ResultadoImportacao:
    status = "invalido" if erros else ("valido_com_avisos" if avisos else "valido")
    return ResultadoImportacao(status=status, resumo=resumo, erros=erros, avisos=avisos,
                               registros=[] if erros else registros)


# ------------------------------------------------------------------ validação
def validar_historico(conteudo: bytes, codigos_base: set[str] | None = None,
                      hoje: date | None = None) -> ResultadoImportacao:
    """Valida um CSV de histórico. `codigos_base` = códigos de disciplina existentes na base."""
    codigos_base = codigos_base or set()
    hoje = hoje or date.today()
    erros: list[Ocorrencia] = []
    avisos: list[Ocorrencia] = []
    resumo = Resumo()

    # --- nível de arquivo
    if not conteudo or not conteudo.strip():
        erros.append(Ocorrencia(codigo="ARQUIVO_VAZIO", mensagem="O arquivo está vazio."))
        return _fim(erros, avisos, resumo, [])
    if len(conteudo) > TAMANHO_MAXIMO:
        erros.append(Ocorrencia(codigo="ARQUIVO_GRANDE",
                                mensagem=f"O arquivo passa de {TAMANHO_MAXIMO // (1024 * 1024)} MB."))
        return _fim(erros, avisos, resumo, [])
    try:
        texto, _enc = decodificar(conteudo)
    except UnicodeDecodeError:
        erros.append(Ocorrencia(codigo="ENCODING", mensagem="Não foi possível ler o arquivo. Salve como CSV UTF-8."))
        return _fim(erros, avisos, resumo, [])

    leitura = ler_csv(texto, APELIDOS_COLUNA)
    cab, linhas = leitura.cabecalho, leitura.linhas
    cab_bruto = [normalizar_chave(c) for c in leitura.cabecalho_original]

    proibidas = sorted(set(cab_bruto) & COLUNAS_PROIBIDAS)
    if proibidas:
        erros.append(Ocorrencia(codigo="COLUNA_PROIBIDA", linha=1, coluna=", ".join(proibidas),
                                mensagem="O arquivo tem dados pessoais (" + ", ".join(proibidas) + "). Remova essas "
                                "colunas e use um pseudônimo em id_discente."))
        return _fim(erros, avisos, resumo, [])  # não lê nada de um arquivo com dado pessoal

    # Colunas equivalentes (ex.: `codigo` e `codigo_disciplina`): recusa o arquivo, não escolhe uma.
    for p in leitura.problemas:
        if p.codigo == "COLUNA_DUPLICADA":
            erros.append(Ocorrencia(codigo="COLUNA_DUPLICADA", linha=1, coluna=p.coluna, mensagem=p.mensagem))
    if erros:
        return _fim(erros, avisos, resumo, [])
    linhas_com_extras = {p.linha: p for p in leitura.problemas if p.codigo == "CAMPOS_EXTRAS"}

    for c in COLUNAS_OBRIGATORIAS:
        if c not in cab:
            erros.append(Ocorrencia(codigo="COLUNA_AUSENTE", linha=1, coluna=c,
                                    mensagem=f"Coluna obrigatória ausente: {c}."))
    if erros:
        return _fim(erros, avisos, resumo, [])
    ignoradas = [c for c in cab if c not in COLUNAS_OBRIGATORIAS + COLUNAS_OPCIONAIS]
    if ignoradas:
        avisos.append(Ocorrencia(codigo="COLUNA_IGNORADA", linha=1, coluna=", ".join(ignoradas),
                                 mensagem="Colunas ignoradas: " + ", ".join(ignoradas) + "."))
    if not linhas:
        erros.append(Ocorrencia(codigo="ARQUIVO_VAZIO", mensagem="O arquivo só tem o cabeçalho."))
        return _fim(erros, avisos, resumo, [])
    if len(linhas) > LINHAS_MAXIMAS:
        erros.append(Ocorrencia(codigo="ARQUIVO_GRANDE", mensagem=f"Mais de {LINHAS_MAXIMAS} linhas."))
        return _fim(erros, avisos, resumo, [])

    # --- nível de linha
    registros: list[RegistroHistorico] = []
    chaves: dict[tuple, int] = {}
    aprovacoes: dict[tuple, int] = {}
    fora_da_base: set[str] = set()
    resumo.linhas_lidas = len(linhas)

    for n, bruto in linhas:
        ln = bruto
        erros_antes = len(erros)

        def erro(coluna, codigo, msg):
            erros.append(Ocorrencia(linha=n, coluna=coluna, codigo=codigo, mensagem=msg))

        if n in linhas_com_extras:  # valor sem coluna: não dá para saber a que campo pertence
            erro(None, "CAMPOS_EXTRAS", linhas_com_extras[n].mensagem)

        def aviso(coluna, codigo, msg):
            avisos.append(Ocorrencia(linha=n, coluna=coluna, codigo=codigo, mensagem=msg))

        for c in COLUNAS_OBRIGATORIAS:
            if not ln.get(c):
                erro(c, "CAMPO_OBRIGATORIO", f"{c} está vazio.")
        if len(erros) > erros_antes:
            resumo.linhas_com_erro += 1
            continue

        idd = ln["id_discente"]
        if RE_PARECE_MATRICULA.match(idd):
            erro("id_discente", "ID_PARECE_MATRICULA",
                 "id_discente parece uma matrícula real. Use o pseudônimo gerado pelo script de anonimização.")
        elif not RE_ID.match(idd):
            erro("id_discente", "ID_INVALIDO", "id_discente deve ter 4 a 64 caracteres (letras, números, _ ou -).")

        cod = ln["codigo_disciplina"].upper()
        if not RE_CODIGO.match(cod):
            erro("codigo_disciplina", "CODIGO_INVALIDO", f"Código de disciplina inválido: {ln['codigo_disciplina']!r}.")

        per = ln["periodo_letivo"].replace("/", ".").replace("-", ".")
        m = RE_PERIODO.match(per)
        if not m:
            erro("periodo_letivo", "PERIODO_INVALIDO", f"Período {ln['periodo_letivo']!r} fora do formato AAAA.S (ex.: 2025.2).")
        elif not (2000 <= int(m.group(1)) <= hoje.year + 1):
            erro("periodo_letivo", "PERIODO_INVALIDO", f"Ano fora do intervalo esperado: {m.group(1)}.")

        sit = APELIDOS_SITUACAO.get(_norm_situacao(ln["situacao"]))
        if not sit:
            erro("situacao", "SITUACAO_INVALIDA", f"Situação desconhecida: {ln['situacao']!r}.")

        nota = None
        if ln.get("nota"):
            try:
                nota = _numero(ln["nota"])
                if not 0 <= nota <= 10:
                    raise ValueError
            except ValueError:
                erro("nota", "NOTA_INVALIDA", f"Nota deve ser um número de 0 a 10: {ln['nota']!r}.")
                nota = None

        freq = None
        if ln.get("frequencia"):
            try:
                freq = _numero(ln["frequencia"])
                if not 0 <= freq <= 100:
                    raise ValueError
            except ValueError:
                erro("frequencia", "FREQUENCIA_INVALIDA", f"Frequência deve estar entre 0 e 100: {ln['frequencia']!r}.")
                freq = None

        if len(erros) > erros_antes:
            resumo.linhas_com_erro += 1
            continue

        chave = (idd, cod, per)
        if chave in chaves:
            erro(None, "DUPLICADO", f"Linha repetida: mesmo discente, disciplina e período da linha {chaves[chave]}.")
            resumo.linhas_com_erro += 1
            continue
        chaves[chave] = n

        # --- avisos de coerência (não bloqueiam)
        if sit in SITUACOES_COM_NOTA and nota is None:
            aviso("nota", "NOTA_AUSENTE", f"Situação {sit} sem nota.")
        if sit in SITUACOES_SEM_NOTA and nota is not None:
            aviso("nota", "NOTA_IGNORADA", f"Nota ignorada para situação {sit}.")
            nota = None
        if sit == "REPROVADO_FALTA" and freq is not None and freq >= 75:
            aviso("frequencia", "FREQUENCIA_INCOERENTE", f"Reprovado por falta com frequência {freq:g}%.")
        if sit in ("APROVADO", "DISPENSADO"):
            k = (idd, cod)
            if k in aprovacoes:
                aviso("situacao", "APROVADO_REPETIDO",
                      f"{cod} já consta como aprovada para este discente (linha {aprovacoes[k]}).")
            else:
                aprovacoes[k] = n
        na_base = cod in codigos_base
        if codigos_base and not na_base:
            if cod not in fora_da_base:
                aviso("codigo_disciplina", "DISCIPLINA_FORA_DA_BASE",
                      f"{cod} não está na base: entra no histórico mas não aparece no grafo.")
            fora_da_base.add(cod)

        registros.append(RegistroHistorico(linha=n, id_discente=idd, codigo_disciplina=cod, periodo_letivo=per,
                                           situacao=sit, nota=nota, frequencia=freq, na_base=na_base))

    resumo.linhas_validas = len(registros)
    resumo.discentes = len({r.id_discente for r in registros})
    resumo.disciplinas_fora_da_base = sorted(fora_da_base)
    return _fim(erros, avisos, resumo, registros)


def gerar_sql_historico(resultado: ResultadoImportacao, lote: str) -> str:
    """INSERTs para `historico_item`. Só aceita resultado sem erros. `lote` = UUID da importação.

    Reimportar o mesmo discente/disciplina/período atualiza a linha (upsert).
    """
    if resultado.status == "invalido":
        raise ValueError("resultado inválido não pode ser gravado")

    def q(v):
        return "NULL" if v is None else (repr(v) if isinstance(v, float) else "'" + str(v).replace("'", "''") + "'")

    linhas = ["BEGIN;"]
    for r in resultado.registros:
        linhas.append(
            "INSERT INTO historico_item (lote_importacao, id_discente, codigo_disciplina, periodo_letivo, situacao, "
            f"nota, frequencia) VALUES ({q(lote)}, {q(r.id_discente)}, {q(r.codigo_disciplina)}, {q(r.periodo_letivo)}, "
            f"{q(r.situacao)}, {q(r.nota)}, {q(r.frequencia)}) ON CONFLICT (id_discente, codigo_disciplina, "
            "periodo_letivo) DO UPDATE SET situacao=EXCLUDED.situacao, nota=EXCLUDED.nota, "
            "frequencia=EXCLUDED.frequencia, lote_importacao=EXCLUDED.lote_importacao, importado_em=now();")
    linhas.append("COMMIT;")
    return "\n".join(linhas) + "\n"
