"""Leitura estrita de CSV (UTF-8 com/sem BOM ou cp1252; vírgula ou ponto e vírgula).

Nada é descartado em silêncio:
  * duas colunas que viram o MESMO campo (iguais após normalizar ou por apelido,
    ex.: `codigo` e `codigo_disciplina`) => problema COLUNA_DUPLICADA, o arquivo inteiro é recusado;
  * valor além do número de colunas do cabeçalho => problema CAMPOS_EXTRAS na linha.
    Células excedentes VAZIAS (ex.: `;` sobrando no fim da linha, comum no Excel) são toleradas;
  * coluna sem nome com valores => tratada como CAMPOS_EXTRAS.
"""
from __future__ import annotations

import csv
import io
import unicodedata
from dataclasses import dataclass, field

ENCODINGS = ("utf-8-sig", "cp1252")  # cp1252 = CSV salvo pelo Excel em PT-BR


@dataclass
class ProblemaCSV:
    codigo: str            # COLUNA_DUPLICADA | CAMPOS_EXTRAS
    linha: int             # 1 = cabeçalho
    mensagem: str
    coluna: str | None = None


@dataclass
class LeituraCSV:
    cabecalho: list[str]                                  # nomes canônicos, na ordem do arquivo
    linhas: list[tuple[int, dict[str, str]]]              # (nº da linha no arquivo, valores por coluna canônica)
    problemas: list[ProblemaCSV] = field(default_factory=list)
    cabecalho_original: list[str] = field(default_factory=list)

    @property
    def cabecalho_ok(self) -> bool:
        return not any(p.codigo == "COLUNA_DUPLICADA" for p in self.problemas)


def decodificar(conteudo: bytes) -> tuple[str, str]:
    """Retorna (texto, encoding_usado)."""
    for enc in ENCODINGS:
        try:
            return conteudo.decode(enc), enc
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("csv", conteudo, 0, 1, "encoding não suportado")


def detectar_delimitador(texto: str) -> str:
    primeira = texto.splitlines()[0] if texto.strip() else ""
    return ";" if primeira.count(";") > primeira.count(",") else ","


def normalizar_chave(s: str) -> str:
    """'Código Disciplina ' -> 'codigo_disciplina'."""
    s = unicodedata.normalize("NFKD", s.strip().lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return "_".join(s.replace("-", " ").split())


def ler_csv(texto: str, apelidos: dict[str, str] | None = None) -> LeituraCSV:
    """Lê o CSV. `apelidos` mapeia nome normalizado -> nome canônico."""
    apelidos = apelidos or {}
    leitor = csv.reader(io.StringIO(texto), delimiter=detectar_delimitador(texto))
    brutas = list(leitor)
    if not brutas:
        return LeituraCSV([], [])

    original = brutas[0]
    # colunas vazias no FIM do cabeçalho (`a,b,c,,`) são ignoradas; no meio, não
    while original and not original[-1].strip():
        original = original[:-1]
    canon = [apelidos.get(normalizar_chave(c), normalizar_chave(c)) for c in original]
    leitura = LeituraCSV(canon, [], cabecalho_original=original)

    vistos: dict[str, int] = {}
    for i, (orig, c) in enumerate(zip(original, canon)):
        if not c:
            leitura.problemas.append(ProblemaCSV("COLUNA_DUPLICADA", 1, f"A coluna {i + 1} do cabeçalho está sem nome.",
                                                 coluna=f"#{i + 1}"))
        elif c in vistos:
            a = original[vistos[c]].strip()
            leitura.problemas.append(ProblemaCSV(
                "COLUNA_DUPLICADA", 1,
                f"As colunas '{a}' e '{orig.strip()}' representam o mesmo campo ({c}). Deixe apenas uma.", coluna=c))
        else:
            vistos[c] = i
    if not leitura.cabecalho_ok:
        return leitura  # não lê linhas: não há como saber qual coluna vale

    n_col = len(canon)
    for num, valores in enumerate(brutas[1:], start=2):
        if not any(v.strip() for v in valores):
            continue  # linha em branco
        extras = valores[n_col:]
        if any(v.strip() for v in extras):
            preenchidos = [v.strip() for v in extras if v.strip()]
            leitura.problemas.append(ProblemaCSV(
                "CAMPOS_EXTRAS", num,
                f"A linha tem {len(valores)} valores, mas o cabeçalho tem {n_col} colunas. "
                f"Valores sem coluna: {', '.join(repr(v) for v in preenchidos[:3])}."))
        valores = (valores + [""] * n_col)[:n_col]
        leitura.linhas.append((num, {k: v.strip() for k, v in zip(canon, valores)}))
    return leitura


def ler_arquivo(caminho, apelidos: dict[str, str] | None = None) -> LeituraCSV:
    with open(caminho, "rb") as f:
        texto, _ = decodificar(f.read())
    return ler_csv(texto, apelidos)
