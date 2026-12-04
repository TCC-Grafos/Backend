# Política de uso dos estados das relações

**Proposta do Hugo para o grupo validar.** Implementada em `bict_kb/politica.py` (constante única
`ESTADOS_QUE_INFLUENCIAM`). Se o grupo decidir outra coisa, muda-se só essa constante, e testes e API passam a seguir a nova regra.

## Regra

Uma relação **influencia** os cálculos voltados ao aluno quando:

```
ativa = verdadeiro                       (existe na versão atual da base)
E estado efetivo = confirmada            (estado do docente, se houver; senão o da base)
```

"Cálculos voltados ao aluno" são:
- o estado dos nós no grafo do aluno (`bloqueado`, alerta de defasagem – RF04/RF05);
- as violações de ordem no índice de aderência (RF03);
- as recomendações de matrícula (RF06, próxima etapa).

## Tabela

| Estado | Grafo do aluno (`/api/grafo`) | Grafo de revisão (`?modo=revisao`) | Influencia cálculos |
|---|---|---|---|
| `confirmada` | aparece | aparece | **sim** |
| `proposta` | não aparece | aparece (sugestão: tracejada) | não |
| `divergente` | não aparece | aparece (sugestão: destaque) | não, até ser resolvida |
| `descartada` | não aparece | aparece (sugestão: apagada) | não |
| qualquer, com `ativa = falso` | não aparece | aparece com `ativa: false` | não |

## Justificativa

- **RNF01 (determinismo e confiabilidade):** uma relação que ainda não foi sustentada por ementa ou por docente não pode
  bloquear disciplina nem gerar alerta para o aluno. Se pudesse, o sistema faria afirmações pedagógicas que ninguém validou.
- **Revisão continua possível:** o modo `revisao` mostra tudo, com o estado e a origem de cada relação. É o insumo do
  trabalho do Guilherme ("o que os relatos indicam e o que as ementas sustentam").
- **Docente prevalece (RF07):** se a base diz `proposta` e o docente confirma, a relação passa a influenciar. Se a base
  diz `confirmada` e o docente descarta, ela deixa de influenciar.
- **O índice de aderência propriamente dito não depende de relações**, só do `periodo_aconselhado`. As relações entram
  apenas nas violações de ordem, que explicam o índice.

## Como uma relação passa a `confirmada`

1. Na base (CSV `dependencias.csv`, coluna `status_validacao`), quando a ementa ou o PPC sustenta a relação.
   Esse é o caminho normal, revisado pelo Guilherme.
2. Por ajuste docente: `PATCH /api/dependencias/{id}/ajuste` com `status: "confirmada"`, `ajustado_por` e, de preferência,
   `justificativa`.

## Ponto em aberto para o grupo

O peso (0–1) ainda não é usado em nenhum cálculo do aluno: hoje uma relação confirmada com peso 0,2 bloqueia tanto quanto
uma com peso 0,9. Sugestão para a etapa do recomendador: usar o peso para **ordenar** prioridades, e não para decidir bloqueio.
