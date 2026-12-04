# Versionamento da base e recarga

## Versões

- Cada **conteúdo distinto** da base vira uma linha em `versao_base`, identificada pelo SHA-256 do conteúdo canônico.
  O hash não muda com ordem das linhas, separador ou encoding do CSV; muda com qualquer alteração de dado.
- A versão tem um **rótulo** escolhido por quem carrega (ex.: `v1.0`) e guarda um **snapshot** do grafo como foi carregado
  (`GET /api/base/versoes/{rotulo}/grafo`). Com isso dá para reproduzir um cálculo antigo e mostrar na monografia
  como a base evoluiu.
- **Versão atual** = a aplicada por último (`aplicada_em`). Reaplicar um conteúdo antigo o torna atual de novo, sem criar versão nova.
- Reusar um rótulo para um conteúdo **diferente** é recusado ("o rótulo já pertence a outro conteúdo"), e nada é alterado.
- Todo índice calculado informa a `versao_base` usada.

```bash
python -m bict_kb importar-base --rotulo v1.0 --descricao "Primeira base revisada" --database-url "$DATABASE_URL"
```

Sugestão de rótulos: `v1.0` para a primeira base revisada; `v1.1`, `v1.2`… para correções; `v2.0` quando mudar a matriz.
Os CSVs de `dados/base/` também ficam no git: crie uma tag com o mesmo rótulo (`git tag base-v1.0`).

## Recarga e ajustes docentes

A primeira entrega sobrescrevia `peso` e `status_validacao` na recarga, apagando o ajuste docente. Agora os valores ficam
**em colunas separadas**:

| Coluna | Quem escreve | A recarga mexe? |
|---|---|---|
| `peso`, `status_validacao`, `fonte`, `observacao` | CSV (base) | **sim** |
| `peso_docente`, `status_docente`, `ajustado_por`, `ajustado_em`, `justificativa_ajuste` | ajuste docente (RF07) | **nunca** |
| `ativa` | recarga | sim: `FALSE` quando a relação some do CSV, `TRUE` quando volta |

O valor usado pelo sistema é o **efetivo** (view `dependencia_efetiva`): o ajuste docente, se existir; senão o da base.
O painel de origem da relação mostra os dois (`origem_relacao.ajuste_docente.peso_base/status_base`).
Assim o docente vê quando a base mudou por baixo do ajuste dele.

**Relação removida do CSV não é apagada.** Ela fica `ativa = FALSE`, sai do grafo do aluno e dos cálculos, mas continua no
modo revisão com o ajuste docente guardado. Se voltar ao CSV, é reativada com o ajuste intacto.
Disciplinas seguem a mesma regra (`disciplina.ativo`).

Para desfazer um ajuste: `DELETE /api/dependencias/{id}/ajuste`.

## Migração de um banco com o esquema da primeira entrega

`sql/schema.sql` (2.0) é idempotente e migra o esquema 1.0: acrescenta as colunas novas, cria `versao_base` e a view.
Basta rodar o `importar-base` com `--database-url`. Isso é coberto pelo teste `test_migracao_do_esquema_1_0`.
