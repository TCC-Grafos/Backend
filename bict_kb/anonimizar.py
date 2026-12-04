"""Gera pseudônimos estáveis para históricos reais ANTES de entrarem no sistema (RNF03).

    BICT_SAL="segredo-longo-fora-do-git" python -m bict_kb.anonimizar entrada.csv saida.csv

- `matricula` vira `id_discente` = "D" + 12 hex de HMAC-SHA256(sal, matricula).
  Mesmo sal + mesma matrícula = mesmo pseudônimo (dá para juntar arquivos do mesmo aluno).
- Todas as colunas de dado pessoal (nome, cpf, e-mail…) são removidas.
- O sal NUNCA vai para o repositório. Sem o sal não dá para voltar à matrícula.
"""
from __future__ import annotations

import csv
import hashlib
import hmac
import os
import sys

from .csvutil import decodificar, ler_csv
from .historico import COLUNAS_PROIBIDAS


def pseudonimo(matricula: str, sal: str) -> str:
    dig = hmac.new(sal.encode(), matricula.strip().encode(), hashlib.sha256).hexdigest()
    return "D" + dig[:12]


def anonimizar(entrada: str, saida: str, sal: str) -> int:
    with open(entrada, "rb") as f:
        texto, _ = decodificar(f.read())
    leitura = ler_csv(texto)
    if not leitura.cabecalho_ok or any(p.codigo == "CAMPOS_EXTRAS" for p in leitura.problemas):
        raise SystemExit("\n".join(f"linha {p.linha}: {p.mensagem}" for p in leitura.problemas))
    cab, linhas = leitura.cabecalho, leitura.linhas
    if "matricula" not in cab:
        raise SystemExit("A entrada precisa de uma coluna 'matricula'.")
    manter = [c for c in cab if c not in COLUNAS_PROIBIDAS]
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id_discente"] + manter)
        for _, ln in linhas:
            w.writerow([pseudonimo(ln["matricula"], sal)] + [ln[c] for c in manter])
    return len(linhas)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sal = os.environ.get("BICT_SAL")
    if not sal or len(sal) < 16:
        raise SystemExit("Defina BICT_SAL com pelo menos 16 caracteres.")
    n = anonimizar(sys.argv[1], sys.argv[2], sal)
    print(f"{n} linhas anonimizadas em {sys.argv[2]}")
