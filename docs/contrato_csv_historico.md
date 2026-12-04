# Contrato do CSV de histórico acadêmico — v1.1

> v1.1 (2026-11-24): colunas equivalentes duplicadas e valores além do cabeçalho passaram a ser erro (`COLUNA_DUPLICADA`, `CAMPOS_EXTRAS`).

Define o arquivo que o discente (ou a equipe, na coleta com voluntários) envia na tela de importação.
Implementação: `bict_kb/historico.py`. Tipos do front: `frontend/contrato.ts`.

## 1. Formato do arquivo

| Item | Regra |
|---|---|
| Codificação | UTF-8 (com ou sem BOM). Windows-1252 também é aceito (CSV salvo pelo Excel). |
| Separador | `,` ou `;` (detectado pela primeira linha). |
| Cabeçalho | Obrigatório, na linha 1. Maiúsculas, acentos e espaços são ignorados (`Código Disciplina` = `codigo_disciplina`). |
| Decimal | `8.5` ou `8,5`. Frequência aceita `%` (`92%`). |
| Tamanho | Até 5 MB e 50.000 linhas. |
| Linhas em branco | Ignoradas. |
| Colunas equivalentes | Duas colunas que viram o mesmo campo (ex.: `codigo` e `codigo_disciplina`, ou `Situação` e `status`) recusam o arquivo, mesmo com valores iguais. |
| Valores além do cabeçalho | Erro na linha. Células excedentes vazias (`;` sobrando no fim) são toleradas. |

## 2. Colunas

| Coluna | Obrig. | Tipo | Regra | Apelidos aceitos |
|---|---|---|---|---|
| `id_discente` | sim | texto | Pseudônimo de 4–64 caracteres `[A-Za-z0-9_-]`. **Nunca** matrícula, nome ou CPF. Só dígitos com 8–12 caracteres é rejeitado por parecer matrícula. | — |
| `codigo_disciplina` | sim | texto | 2–20 caracteres `[A-Za-z0-9._-]`; convertido para maiúsculas. | `codigo`, `cod_disciplina`, `componente` |
| `periodo_letivo` | sim | `AAAA.S` | `S` de 0 a 4 (cobre períodos especiais/de férias). `2025/1` e `2025-1` viram `2025.1`. Ano entre 2000 e o ano atual + 1. | `periodo`, `ano_periodo`, `semestre` |
| `situacao` | sim | enum | Ver tabela 3. | `status`, `resultado` |
| `nota` | não | 0–10 | Esperada para APROVADO/REPROVADO (ausência gera aviso). Descartada em TRANCADO/CANCELADO/CURSANDO. | `media`, `media_final` |
| `frequencia` | não | 0–100 | Em %. | `freq` |
| `nome_disciplina` | não | texto | Só para conferência humana; não é usada. | `disciplina`, `nome_componente` |
| `carga_horaria` | não | inteiro | Só para conferência; a carga oficial vem da base. | `ch` |

Qualquer outra coluna é ignorada (gera aviso `COLUNA_IGNORADA`).

**Colunas proibidas (LGPD / RNF03):** `nome`, `nome_discente`, `nome_aluno`, `aluno`, `discente`, `matricula`, `cpf`, `rg`,
`email`, `telefone`, `celular`, `data_nascimento`, `nascimento`, `nome_mae`. Se aparecerem, o arquivo é rejeitado
**inteiro** antes de qualquer linha ser lida (`COLUNA_PROIBIDA`).

## 3. Situações

| Canônica | Rótulos aceitos (sem diferenciar maiúsculas/acentos) |
|---|---|
| `APROVADO` | APROVADO, APR, AP, APROVADO POR NOTA, APROVADO POR MÉDIA |
| `REPROVADO` | REPROVADO, REP, REPROVADO POR NOTA, REPROVADO POR MÉDIA |
| `REPROVADO_FALTA` | REPROVADO POR FALTA, REPF, REPROVADO POR MÉDIA E POR FALTA, REPMF, REPNF |
| `TRANCADO` | TRANCADO, TRANC, TRANCAMENTO |
| `CANCELADO` | CANCELADO, CANC |
| `CURSANDO` | CURSANDO, MATRICULADO, MATR, EM CURSO |
| `DISPENSADO` | DISPENSADO, DISP, APROVEITAMENTO, APROVEITADO, CUMPRIU, INCORPORADO |

> ⚠️ Os rótulos do SIGAA foram previstos de memória. Assim que tivermos um histórico real exportado, conferir e
> acrescentar o que faltar em `APELIDOS_SITUACAO`.

## 4. Política de validação

**Tudo ou nada.** Um único erro deixa o arquivo `invalido` e nada é gravado; a resposta lista todos os erros de uma
vez (com linha e coluna) para o aluno corrigir em uma só passada. Avisos não bloqueiam.

Chave única: (`id_discente`, `codigo_disciplina`, `periodo_letivo`). Reimportar a mesma chave **atualiza** a linha.

### Erros (bloqueiam)
| Código | Quando |
|---|---|
| `ARQUIVO_VAZIO` | Arquivo vazio ou só com cabeçalho |
| `ARQUIVO_GRANDE` | > 5 MB ou > 50.000 linhas |
| `ENCODING` | Não é UTF-8 nem Windows-1252 |
| `COLUNA_PROIBIDA` | Coluna com dado pessoal |
| `COLUNA_DUPLICADA` | Duas colunas representam o mesmo campo, ou coluna sem nome no meio do cabeçalho |
| `COLUNA_AUSENTE` | Falta coluna obrigatória |
| `CAMPOS_EXTRAS` | Linha com valor preenchido além das colunas do cabeçalho |
| `CAMPO_OBRIGATORIO` | Célula obrigatória vazia |
| `ID_INVALIDO` / `ID_PARECE_MATRICULA` | `id_discente` fora do padrão / parece matrícula real |
| `CODIGO_INVALIDO` | Código de disciplina fora do padrão |
| `PERIODO_INVALIDO` | Fora de `AAAA.S` ou ano implausível |
| `SITUACAO_INVALIDA` | Rótulo não reconhecido |
| `NOTA_INVALIDA` / `FREQUENCIA_INVALIDA` | Não numérica ou fora da faixa |
| `DUPLICADO` | Mesma chave em duas linhas |

### Avisos (não bloqueiam)
| Código | Quando |
|---|---|
| `COLUNA_IGNORADA` | Coluna desconhecida |
| `NOTA_AUSENTE` | APROVADO/REPROVADO sem nota |
| `NOTA_IGNORADA` | Nota em TRANCADO/CANCELADO/CURSANDO (é descartada) |
| `APROVADO_REPETIDO` | Mesma disciplina aprovada/dispensada duas vezes |
| `FREQUENCIA_INCOERENTE` | REPROVADO_FALTA com frequência ≥ 75% |
| `DISCIPLINA_FORA_DA_BASE` | Código não existe na base; entra no histórico mas não no grafo (avisado uma vez por código) |

## 5. Resposta da API

Ver `ResultadoImportacao` em `frontend/contrato.ts`. Exemplo resumido:

```json
{
  "contrato_versao": "1.1",
  "status": "invalido",
  "resumo": {"linhas_lidas": 8, "linhas_validas": 1, "linhas_com_erro": 7, "discentes": 1, "disciplinas_fora_da_base": []},
  "erros": [{"linha": 2, "coluna": "nota", "codigo": "NOTA_INVALIDA", "mensagem": "Nota deve ser um número de 0 a 10: '11'."}],
  "avisos": [],
  "registros": []
}
```

## 6. Anonimização antes do envio

Históricos reais de voluntários passam por `python -m bict_kb.anonimizar` **antes** de entrar no sistema:
a coluna `matricula` vira `id_discente` (HMAC-SHA256 com um sal secreto) e todas as colunas proibidas são removidas.
O sal fica com um único responsável, fora do repositório. Mesmo sal = mesmo pseudônimo para o mesmo aluno.

## 7. Exemplo mínimo

```csv
id_discente,codigo_disciplina,periodo_letivo,situacao,nota,frequencia
D3f9a1c0b2e7d,FIC101,2025.1,APROVADO,8.5,92
D3f9a1c0b2e7d,FIC201,2025.2,CURSANDO,,
```
Modelo para baixar na tela de importação: `dados/modelo_historico.csv`.
