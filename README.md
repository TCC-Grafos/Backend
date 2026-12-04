# Base de conhecimento, API e índice de aderência — parte do Hugo

TCC BICT/UFMA — Sistema de Mapeamento Curricular. Etapa 2 (a partir de 24/11):
versionar a base, persistir o grafo no PostgreSQL, expor no FastAPI, importar CSV de histórico e calcular o índice por período.
Também traz as correções da revisão da etapa 1: `docs/resposta_revisao_entrega1.md`.

Requisitos atendidos: RF01, RF02, RF03, RF04 (dados), RF05 (alertas), RF07 (ajuste docente), RNF01, RNF03.

> ⚠️ **Os dados em `dados/` continuam FICTÍCIOS** (códigos `FIC…`). A "primeira base" de verdade (`v1.0`) deve ser
> carregada quando as disciplinas e dependências revisadas pelo Guilherme estiverem nos CSVs de `dados/base/`.

## Como rodar do zero (Linux Mint / Ubuntu)

Testado em 24/11/2026 no Linux Mint 22 (base Ubuntu 24.04), Python 3.12 e PostgreSQL 16:
**87 testes passando**, API no ar.

Abra o terminal (Ctrl+Alt+T) e rode um bloco por vez. Quando o `sudo` pedir senha, é a do seu usuário
(ela não aparece enquanto você digita).

**1. Instalar Python, PostgreSQL e unzip**
```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip postgresql unzip
```

**2. Ligar o PostgreSQL** (e deixar ligado ao iniciar o computador)
```bash
sudo systemctl enable --now postgresql
```

**3. Criar no banco um usuário com o mesmo nome do seu usuário do Linux** (assim não precisa de senha)
```bash
sudo -u postgres createuser --createdb "$USER"
```
Se aparecer "role already exists", pode seguir.

**4. Criar os dois bancos**
```bash
createdb bict_teste   # só para os testes: eles APAGAM tudo nele a cada execução
createdb bict         # o banco de uso
```

**5. Descompactar e entrar na pasta**
```bash
unzip hugo-base-etapa2.zip
cd hugo-base
```

**6. Criar o ambiente Python e instalar as dependências**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```
Depois do `source`, o terminal mostra `(.venv)` no começo da linha. **Em todo terminal novo**, entre na pasta
`hugo-base` e rode `source .venv/bin/activate` de novo antes dos comandos abaixo.

**7. Rodar os testes**
```bash
BICT_TEST_DATABASE_URL=postgresql:///bict_teste pytest -rs
```
Esperado: `87 passed`. Um aviso sobre `httpx`/`httpx2` pode aparecer e não afeta nada.

**8. Carregar a base e subir a API**
```bash
python -m bict_kb importar-base --rotulo v0-ficticia --database-url postgresql:///bict
DATABASE_URL=postgresql:///bict uvicorn bict_kb.api:app --reload
```
Abra **http://localhost:8000/docs** no navegador: dá para testar cada endpoint por lá, inclusive enviar os CSVs
de `dados/exemplos_historico/` ("Try it out"). Para parar a API: Ctrl+C.

> `postgresql:///bict` (três barras) quer dizer "banco `bict` nesta máquina, com o meu usuário do Linux".
> Em outro computador ou com senha: `postgresql://USUARIO:SENHA@localhost/bict`.

### Problemas comuns
| Mensagem | O que fazer |
|---|---|
| `role "..." does not exist` | o passo 3 não rodou; rode de novo |
| `database "bict_teste" does not exist` | faltou o passo 4 |
| `connection refused` / `No such file or directory` no socket | PostgreSQL desligado: `sudo systemctl start postgresql` |
| `ModuleNotFoundError` | esqueceu o `source .venv/bin/activate` |
| `rótulo ... já pertence a outro conteúdo` | os CSVs mudaram: use um rótulo novo (ex.: `v1.1`) |
| testes `skipped` | o `-rs` mostra o motivo; em geral faltou o `BICT_TEST_DATABASE_URL` |

### Carregar a primeira base real
Quando os CSVs de `dados/base/` estiverem com as disciplinas e dependências revisadas:
```bash
python -m bict_kb importar-base --rotulo v1.0 --descricao "Primeira base revisada" --database-url postgresql:///bict
```

## Uso sem banco
```bash
python -m bict_kb validar-historico dados/exemplos_historico/valido.csv
python -m bict_kb indice dados/exemplos_historico/valido.csv
```

CORS: por padrão libera `http://localhost:3000` (Next.js). Para outras origens: `BICT_CORS=http://a,http://b`.

## Endpoints

| Método | Rota | O que faz |
|---|---|---|
| GET | `/api/saude` | ok + versão atual da base |
| GET | `/api/base/versoes` | versões carregadas |
| GET | `/api/base/versoes/{rotulo}/grafo` | grafo exatamente como estava naquela versão |
| GET | `/api/grafo?modo=aluno\|revisao` | grafo atual; `aluno` só traz relações que influenciam |
| POST | `/api/historico/validar` | valida o CSV (não grava) |
| POST | `/api/historico/importar` | valida e grava; 422 com os erros se inválido (nada é gravado) |
| POST | `/api/indice/calcular` | valida e calcula o índice de todos do arquivo, sem gravar |
| GET | `/api/discentes/{id}/indice` | índice por período do discente importado |
| GET | `/api/discentes/{id}/grafo` | grafo com estado de cada nó (concluído, cursando, bloqueado, disponível) |
| PATCH / DELETE | `/api/dependencias/{id}/ajuste` | ajuste docente de peso/estado (RF07) / desfazer |

Formatos em `frontend/contrato.ts`, conferidos com `tsc` contra respostas reais da API.

## Documentação
- `docs/base_de_conhecimento.md` — campos de todas as tabelas
- `docs/contrato_csv_historico.md` — contrato do CSV (v1.1)
- `docs/indice_aderencia.md` — fórmula do índice, regras e tratamento de dados inválidos
- `docs/politica_estados.md` — quais estados de relação influenciam os cálculos (**proposta para o grupo validar**)
- `docs/versionamento_e_recarga.md` — versões da base e preservação dos ajustes docentes
- `docs/resposta_revisao_entrega1.md` — os 4 pontos da revisão, ponto a ponto

## Estrutura
```
bict_kb/csvutil.py      leitura estrita de CSV (base e histórico)
bict_kb/base.py         validação, versionamento e SQL de carga da base
bict_kb/politica.py     estados que influenciam cálculos (uma constante)
bict_kb/grafo.py        montagem do grafo (modos aluno/revisão)
bict_kb/historico.py    contrato do CSV de histórico
bict_kb/indice.py       índice por período + estado dos nós
bict_kb/repositorio.py  PostgreSQL (psycopg 3)
bict_kb/servico.py      regras dos endpoints (testáveis sem HTTP)
bict_kb/api.py          FastAPI (camada fina sobre servico.py)
sql/schema.sql          esquema 2.0, idempotente, migra o 1.0
```

## Testes

```bash
pytest                                                           # só os que não usam banco
BICT_TEST_DATABASE_URL=postgresql:///bict_teste pytest -rs       # todos (87), incluindo banco e API HTTP
```

Com o banco, os testes **apagam o schema `public`** do banco de teste a cada caso. Nunca aponte para o banco `bict`.

## Relação com o questionário
O questionário não alimenta a base (não identifica disciplinas). Os campos `situacao` e `como_lidou` dos relatos usam
as mesmas categorias da seção 4 do questionário — ver `docs/base_de_conhecimento.md`, seção 7.

## Decisões em aberto (para o grupo)
- Política de estados: só `confirmada` influencia (`docs/politica_estados.md`).
- Peso das relações ainda não entra em nenhum cálculo do aluno; sugestão: usar no recomendador para ordenar prioridades.
- Rótulos de situação do SIGAA e convenção de períodos especiais (`.0`, `.3`, `.4`): conferir com um histórico real.
- Ajuste docente ainda sem autenticação: qualquer cliente da API pode ajustar. Definir antes de abrir para docentes.
