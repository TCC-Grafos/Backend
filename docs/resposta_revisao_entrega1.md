# Resposta à revisão da primeira entrega

Cada ponto foi reproduzido antes da correção e virou teste de regressão (`tests/test_correcoes_revisao.py`).

## 1. Leitura do CSV

**Problema:** colunas equivalentes (`codigo_disciplina` e `codigo`) com valores diferentes eram aceitas, e o importador
escolhia uma em silêncio. Um valor excedente na linha era descartado sem aviso.

**Correção** (`bict_kb/csvutil.py`, usada pela base e pelo histórico):
- Duas colunas que representam o mesmo campo, por nome normalizado ou por apelido, recusam o **arquivo inteiro** com
  `COLUNA_DUPLICADA`, mesmo que os valores sejam iguais. O importador não tenta adivinhar qual vale.
- Valor além do número de colunas do cabeçalho gera `CAMPOS_EXTRAS` na linha, e o arquivo fica inválido
  (política "tudo ou nada" do contrato). Células excedentes **vazias** (`;` sobrando no fim da linha, comum no Excel) são toleradas.
- Coluna sem nome no meio do cabeçalho também é recusada.
- O contrato do CSV de histórico passou para a versão 1.1 por causa dos dois códigos de erro novos.

## 2. Datas completas

**Problema:** `2026-02-31` era aceita, porque só o formato era conferido.

**Correção:** `data_valida()` confere formato **e** existência no calendário (`date.fromisoformat`), e datas futuras são recusadas.
Testado com 31/02, 29/02 em ano não bissexto e em ano bissexto, mês 13 e 31/04. A coluna no Postgres já é `DATE`,
que também recusa datas inexistentes. A validação em Python dá a mensagem com a linha antes de chegar ao banco.

## 3. Uso dos estados das relações

**Decisão proposta** (`docs/politica_estados.md`, `bict_kb/politica.py`): só relações **ativas e confirmadas** influenciam
cálculos voltados ao aluno (estado dos nós, violações de ordem e, depois, recomendações). `proposta`, `divergente` e
`descartada` aparecem só no grafo de revisão (`/api/grafo?modo=revisao`), com o estado visível.
Cada aresta exportada traz `influencia_calculos: true/false`. A regra está numa única constante, para o grupo poder mudar.

## 4. Recarga x ajustes docentes

**Problema:** o README prometia preservar ajustes, mas o `ON CONFLICT ... DO UPDATE` sobrescrevia `peso` e `status_validacao`.

**Correção** (`docs/versionamento_e_recarga.md`): os ajustes docentes ficam em colunas próprias
(`peso_docente`, `status_docente`, `ajustado_por`, `ajustado_em`, `justificativa_ajuste`) que a recarga **nunca** escreve.
Um teste confere que essas colunas não aparecem no SQL de carga. O valor efetivo vem da view `dependencia_efetiva`.
Relações que saem do CSV viram `ativa = FALSE` em vez de serem apagadas, e mantêm o ajuste.
Teste de integração: ajusta, recarrega com outro peso de base e confere que o ajuste continua valendo.
