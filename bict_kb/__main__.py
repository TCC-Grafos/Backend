"""CLI.

    python -m bict_kb importar-base --rotulo v1.0 [--descricao "..."] [--base dados/base] [--saida saida]
                                    [--database-url URL]
    python -m bict_kb validar-historico ARQUIVO.csv [--base dados/base]
    python -m bict_kb indice ARQUIVO.csv [--base dados/base]

Com --database-url a carga é aplicada via `psql` numa única transação (tudo ou nada).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .base import carregar, importar
from .historico import validar_historico
from .indice import calcular_indices


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="bict_kb")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("importar-base", help="valida os CSVs e gera a carga versionada, grafo.json e relatório")
    a.add_argument("--rotulo", required=True, help="rótulo da versão, ex.: v1.0")
    a.add_argument("--descricao")
    a.add_argument("--base", default="dados/base")
    a.add_argument("--saida", default="saida")
    a.add_argument("--database-url", help="se informado, aplica sql/schema.sql e a carga via psql")
    h = sub.add_parser("validar-historico", help="valida um CSV de histórico contra o contrato")
    h.add_argument("arquivo")
    h.add_argument("--base", default="dados/base")
    i = sub.add_parser("indice", help="calcula o índice de aderência por período (sem banco)")
    i.add_argument("arquivo")
    i.add_argument("--base", default="dados/base")
    args = p.parse_args(argv)

    if args.cmd == "importar-base":
        b = importar(args.base, args.saida, args.rotulo, args.descricao)
        for e in b.erros:
            print("ERRO ", e, file=sys.stderr)
        for w in b.avisos:
            print("AVISO", w)
        print(f"{len(b.disciplinas)} disciplinas, {len(b.topicos)} tópicos, "
              f"{len(b.dependencias)} dependências, {len(b.relatos)} relatos")
        if not b.ok:
            print(f"Carga NÃO gerada. Veja {args.saida}/relatorio.md", file=sys.stderr)
            return 1
        print(f"Versão {args.rotulo} | sha256 {b.assinatura()[:12]}…")
        print(f"Gerado: {args.saida}/carga_{args.rotulo}.sql, grafo.json, relatorio.md")
        if args.database_url:
            raiz = Path(__file__).resolve().parent.parent
            base_cmd = ["psql", args.database_url, "-v", "ON_ERROR_STOP=1", "-q"]
            subprocess.run(base_cmd + ["-f", str(raiz / "sql" / "schema.sql")], check=True)
            r = subprocess.run(base_cmd + ["--single-transaction", "-f",
                                           str(Path(args.saida) / f"carga_{args.rotulo}.sql")])
            if r.returncode != 0:
                print("Carga recusada pelo banco (nada foi alterado). Se o erro for de 'rotulo', esse rótulo "
                      "já pertence a outro conteúdo: use um rótulo novo.", file=sys.stderr)
                return 1
            print("Aplicado no banco.")
        return 0

    if args.cmd == "validar-historico":
        codigos = set(carregar(args.base).disciplinas)
        r = validar_historico(Path(args.arquivo).read_bytes(), codigos)
        print(json.dumps(r.model_dump(), ensure_ascii=False, indent=2))
        return 0 if r.status != "invalido" else 1

    if args.cmd == "indice":
        b = carregar(args.base)
        r = validar_historico(Path(args.arquivo).read_bytes(), set(b.disciplinas))
        if r.status == "invalido":
            print(json.dumps(r.model_dump(), ensure_ascii=False, indent=2))
            return 1
        ind = calcular_indices(r.registros, b.disciplinas, b.arestas_para_grafo(), "arquivos-locais")
        print(json.dumps([x.model_dump() for x in ind], ensure_ascii=False, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
