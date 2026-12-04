# Base de conhecimento curricular — campos (v2.0)

Esquema físico: `sql/schema.sql` (PostgreSQL). Carga: CSVs em `dados/base/` → `python -m bict_kb importar-base`.

**Convenção das arestas:** `origem` = disciplina **base** (a que ajuda); `destino` = disciplina que **depende** dela.

Todos os CSVs passam pela mesma leitura estrita: colunas equivalentes duplicadas e valores além do cabeçalho são erro.

## Visão geral

```
disciplina 1───N topico
disciplina 1───N dependencia N───1 disciplina        (origem → destino)
dependencia N───N topico   (via dependencia_topico: quais conteúdos da origem sustentam a aresta)
relato  ──► disciplina_cursada, disciplina_anterior, topico   (evidência da coleta)
historico_item (anonimizado; sem FK para aceitar disciplina fora da base)
```

## 1. `disciplina` — nó do grafo (`dados/base/disciplinas.csv`)

| Campo | Obrig. | Descrição |
|---|---|---|
| `codigo` | sim | Código oficial (SIGAA). Chave. |
| `nome` | sim | Nome oficial. |
| `carga_horaria` | sim | Horas (inteiro > 0). |
| `nucleo` | sim | `basico`, `diretivo`, `livre` ou `segundo_ciclo`. |
| `periodo_aconselhado` | não | Período na sequência aconselhada do PPC (1–12). Base do Índice de Aderência (RF03). |
| `ementa` | não* | Texto da ementa. *Sem ela não dá para cruzar relatos — gera aviso. |
| `fonte_ementa` | não | De onde veio (ex.: "PPC BICT 2024, Anexo I, p. 91"). |

## 2. `topico` — conteúdo granular da ementa (`topicos.csv`)

| Campo | Obrig. | Descrição |
|---|---|---|
| `id` | sim | Sugestão: `CODIGO.slug` (ex.: `FIC101.recursao`). |
| `disciplina_codigo` | sim | Disciplina dona do tópico. |
| `descricao` | sim | Como aparece na ementa. |

Permite dizer *"faltou Recursão"* e não só *"faltou Programação"* — é o que liga relato, ementa e aresta.

## 3. `dependencia` — aresta (`dependencias.csv`)

| Campo | Obrig. | Descrição |
|---|---|---|
| `origem`, `destino` | sim | Códigos de disciplina (diferentes entre si). |
| `tipo` | sim | `prerequisito_formal` (trava oficial), `aconselhada` (sequência do PPC) ou `conceitual` (dependência de conteúdo). |
| `peso` | não | 0–1 (padrão 0,5). Força da dependência; ajustável por docentes (RF07). |
| `fonte` | sim | `ppc`, `ementa`, `relato` ou `docente`. |
| `status_validacao` | não | `proposta` (padrão), `confirmada`, `divergente`, `descartada`. |
| `topicos` | não | IDs de tópicos **da origem**, separados por `\|`. |
| `observacao` | não | Texto livre. |

Colunas só do banco (não vêm do CSV; ver `versionamento_e_recarga.md`):

| Coluna | Descrição |
|---|---|
| `ativa` | `FALSE` quando a relação saiu do CSV na última carga (não é apagada). |
| `peso_docente`, `status_docente` | Ajuste docente (RF07). A recarga nunca escreve aqui. |
| `ajustado_por`, `ajustado_em`, `justificativa_ajuste` | Quem ajustou, quando e por quê. |

Valor usado pelo sistema = ajuste docente, se houver; senão o da base (view `dependencia_efetiva`).
Só relações **ativas e confirmadas** influenciam cálculos do aluno (ver `politica_estados.md`).

Regras: (`origem`, `destino`, `tipo`) é único. Arestas `prerequisito_formal`/`aconselhada` **não podem formar ciclo**
(erro). Ciclo que passa por aresta conceitual vira aviso. Aresta aconselhada cuja origem está em período ≥ ao do
destino gera aviso de conflito com a sequência.

## 4. `relato` — resposta da coleta com discentes (`relatos.csv`)

Uma linha = um par (disciplina cursada, disciplina anterior) citado por um discente. Os campos seguem as perguntas
preparadas em 12–13/11 e o trabalho de agrupamento/cruzamento do Guilherme.

| Campo | Obrig. | Pergunta / uso |
|---|---|---|
| `id` | sim | Ex.: `R001`. |
| `rodada` | não | Rodada de coleta (padrão 1). |
| `disciplina_cursada` | sim | *Qual disciplina você cursou?* |
| `conteudo_faltante` | sim | *Que conteúdo fez falta?* |
| `situacao` | não | *Em que situação isso apareceu?* `primeiras_aulas`, `exercicios_atividades`, `provas_avaliacoes` ou `outra` (ver seção 6). |
| `situacao_detalhe` | não | Descrição livre da situação (ex.: "lista 3, percurso em árvore"). |
| `disciplina_anterior` | não | *Qual disciplina anterior ajudou ou teria ajudado?* |
| `papel` | se houver anterior | `ajudou` ou `teria_ajudado`. |
| `como_lidou` | não | O que o discente fez, separado por `\|` (ver seção 6). |
| `grupo` | não | Agrupamento de relatos semelhantes (preenchido na análise). |
| `topico_id` | não | Tópico da ementa a que o relato corresponde. |
| `cobertura_ementa` | não | Resultado do cruzamento com a ementa: `coberto`, `parcial`, `nao_coberto`, `nao_avaliado` (padrão). |
| `divergencia` | não | Registro de divergência entre relato e ementa/PPC. |
| `periodo_letivo` | não | Quando cursou (`AAAA.S`). |
| `coletado_em` | não | Data da coleta (`AAAA-MM-DD`). Precisa existir no calendário e não pode ser futura. |

**Nenhum dado do respondente** (nome, matrícula, e-mail) entra nessa tabela.

O importador gera em `saida/relatorio.md` o cruzamento automático:
- pares citados em relatos **sem aresta** na base → candidatos a nova dependência;
- arestas **sem nenhum relato** → ainda sem evidência da coleta;
- relatos com cobertura `parcial`/`nao_coberto` → lacunas de cobertura;
- divergências registradas e grupos.

## 5. `versao_base` — versões da base

Uma linha por conteúdo distinto: `rotulo` (ex.: `v1.0`), `sha256`, `descricao`, `resumo`, `snapshot` do grafo,
`criada_em` e `aplicada_em`. Ver `versionamento_e_recarga.md`.

## 6. `historico_item` — histórico anonimizado

Preenchido pela importação do CSV de histórico (ver `contrato_csv_historico.md`). Campos: `lote_importacao`,
`id_discente` (pseudônimo), `codigo_disciplina`, `periodo_letivo`, `situacao`, `nota`, `frequencia`.

## 7. Relação com o questionário (Google Forms)

O questionário de diagnóstico **não alimenta a base**: ele não identifica disciplina nem conteúdo, só mede a
experiência em escalas de 1 a 5. Quem forma os pares de disciplinas são os relatos da coleta. Para que as duas fontes
possam ser comparadas na monografia, dois campos do relato usam as categorias da **seção 4 do questionário
("Conhecimentos anteriores e acompanhamento")**:

| Campo do relato | Valor | Item do questionário |
|---|---|---|
| `situacao` | `primeiras_aulas` | L1: Percebi a lacuna já nas primeiras aulas |
| | `exercicios_atividades` | L3: Tive dificuldade em exercícios ou atividades |
| | `provas_avaliacoes` | L4: Tive dificuldade em provas ou avaliações |
| | `outra` | — (detalhar em `situacao_detalhe`) |
| `papel = teria_ajudado` | | L5: Percebi que outra disciplina deveria ter sido cursada antes |
| `como_lidou` | `estudo_proprio` | Estudei por conta própria |
| | `colegas` | Ajuda de colegas |
| | `professor` | Ajuda do(a) professor(a) |
| | `monitoria` | Monitoria |
| | `internet` | Internet |
| | `ia` | Ferramentas de IA |
| | `curso_externo` | Curso/aulas externas |
| | `sem_acao` | Continuei sem ação específica |
| | `trancou_cancelou` | Tranquei/cancelei |
| | `reprovou` | Não consegui concluir / reprovei |
| | `outro` | Outro |

O `relatorio.md` da importação conta os relatos por `situacao` e `como_lidou`, no mesmo formato das opções do
questionário. Assim dá para dizer, por exemplo, que no questionário a maioria concorda com L3 e nos relatos a
maioria das faltas apareceu em exercícios, e que esses relatos se concentram no par Programação → AED.

Os campos do histórico também batem com o questionário: as situações `REPROVADO`, `TRANCADO` e `CANCELADO` são os
motivos "Reprovação anterior" e "Trancamento/cancelamento" que o questionário dá para não seguir a sequência
aconselhada, e podem ser vistos no histórico de cada discente.
