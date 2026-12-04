# Índice de Aderência Curricular por período (RF03)

Implementação: `bict_kb/indice.py`. É determinístico: a mesma versão da base com o mesmo histórico dá sempre o mesmo resultado
(RNF01). Cada resposta informa a `versao_base` usada e os `parametros` da regra.

## Definição

Para o discente, numere os semestres:

- `k` = k-ésimo semestre **regular** (`.1` ou `.2`) em que ele tem algum registro no histórico.
- Períodos especiais (`.0`, `.3`, `.4`) **somam ao semestre regular anterior**. Se vierem antes do primeiro regular, somam ao 1º.
- Semestres sem nenhum registro (ex.: afastamento) não contam. O índice mede a ordem da trajetória, não a velocidade.

Para cada `k`:

```
E(k) = disciplinas ativas da base com periodo_aconselhado ≤ k      (o que a sequência espera até ali)
C(k) = disciplinas com APROVADO ou DISPENSADO em semestre ≤ k        (o que o discente cumpriu)

Índice(k) = 100 × |C(k) ∩ E(k)| / |E(k)|
```

- Disciplinas sem `periodo_aconselhado` (optativas) não entram em `E(k)`.
- `indice = null` quando `E(k)` é vazio.
- `indice_atual` = índice do último semestre do discente.

### Exemplo (base fictícia, 4 disciplinas no 1º período e 4 no 2º)

| Semestre | Cumpriu | Esperadas até k | Índice |
|---|---|---|---|
| k=1 (2025.1) | Lógica, Cálculo I, Geometria | 4 | 3/4 = 75,0 |
| k=2 (2025.2) | + AED | 8 | 4/8 = 50,0 |

## O que explica o número (vem junto em cada período)

| Campo | Significado |
|---|---|
| `atrasadas` | esperadas até `k` e ainda não cumpridas |
| `adiantadas` | cumpridas em `k` com período aconselhado maior que `k` |
| `cursadas` | todos os registros do semestre `k` |
| `violacoes_ordem` | disciplina cursada em `k` sem que uma **base** dela estivesse cumprida **antes** de `k`. Só contam relações que influenciam (ativas e confirmadas – ver `politica_estados.md`). Cursar a base no mesmo semestre também é violação. |

`violacoes_ordem` é o caso que o documento do TCC descreve: matrícula em Algoritmos e Estruturas de Dados sem Lógica e
Programação. Está coberto no teste `test_caso_do_documento_aed_sem_logica`.

## Tratamento de dados inválidos

Os erros de formato são barrados antes, pelo contrato do CSV (tudo ou nada). Inconsistências que passam no formato **não
interrompem o cálculo**: viram avisos e seguem uma regra fixa.

| Aviso | Situação | Regra aplicada |
|---|---|---|
| `DISCIPLINA_FORA_DA_BASE` | código não existe (ou está inativo) na base | ignorado no cálculo |
| `APROVACAO_REPETIDA` | aprovado/dispensado duas vezes | vale a primeira |
| `CURSOU_APOS_APROVACAO` | registro depois da aprovação | a aprovação continua valendo |
| `CURSANDO_ANTIGO` | `CURSANDO` num período que não é o mais recente | tratado como não cumprido |
| `SEM_REGISTROS_NA_BASE` | nenhum registro bate com a base | sem períodos, `indice_atual = null` |
| `BASE_SEM_SEQUENCIA` | nenhuma disciplina tem período aconselhado | `indice = null` em todos os períodos |

## Situações e cumprimento

| Situação | Conta como cumprida? | Gera violação de ordem? |
|---|---|---|
| APROVADO | sim | sim, se cursada sem a base |
| DISPENSADO | sim | não (não houve matrícula) |
| REPROVADO, REPROVADO_FALTA, TRANCADO, CURSANDO | não | sim |
| CANCELADO | não | não |

## Estado dos nós no grafo do aluno (RF04)

| Status | Regra |
|---|---|
| `concluido` | aprovado ou dispensado |
| `cursando` | `CURSANDO` no período mais recente. `alerta_defasagem = true` se falta alguma base (RF05). |
| `bloqueado` | não cursada e com alguma base (relação que influencia) não cumprida. `bases_faltantes` explica. |
| `disponivel` | nenhuma das anteriores |

`recomendado` fica para o recomendador (RF06), na próxima etapa.
