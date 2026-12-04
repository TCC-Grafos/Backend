-- =====================================================================
-- Base de conhecimento curricular – BICT/UFMA (TCC Hugo & Raí)
-- PostgreSQL 14+
-- Versão do esquema: 1.0 (2026-11-16)
--
-- Convenção das arestas: origem = disciplina BASE (a que ajuda),
--                        destino = disciplina que DEPENDE dela.
-- Ex.: (Lógica e Programação) -> (Algoritmos e Estruturas de Dados)
-- =====================================================================

SET client_min_messages = warning;
BEGIN;

-- ---------------------------------------------------------------------
-- Tipos enumerados
-- ---------------------------------------------------------------------
DO $$ BEGIN
  CREATE TYPE nucleo_t AS ENUM ('basico', 'diretivo', 'livre', 'segundo_ciclo');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  -- prerequisito_formal: trava oficial (raro no 1º ciclo do BICT)
  -- aconselhada:         ordem da sequência aconselhada do PPC
  -- conceitual:          dependência de conteúdo (vinda de ementa, relato ou docente)
  CREATE TYPE tipo_dependencia_t AS ENUM ('prerequisito_formal', 'aconselhada', 'conceitual');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE fonte_evidencia_t AS ENUM ('ppc', 'ementa', 'relato', 'docente');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE status_validacao_t AS ENUM ('proposta', 'confirmada', 'divergente', 'descartada');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE papel_relato_t AS ENUM ('ajudou', 'teria_ajudado');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE cobertura_ementa_t AS ENUM ('coberto', 'parcial', 'nao_coberto', 'nao_avaliado');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  -- Mesmas categorias das afirmações L1, L3 e L4 do questionário (seção 4)
  CREATE TYPE situacao_relato_t AS ENUM
    ('primeiras_aulas', 'exercicios_atividades', 'provas_avaliacoes', 'outra');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE situacao_historico_t AS ENUM
    ('APROVADO', 'REPROVADO', 'REPROVADO_FALTA', 'TRANCADO', 'CANCELADO', 'CURSANDO', 'DISPENSADO');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------------------------------------------------------------------
-- 1. Disciplina (nó do grafo)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS disciplina (
  codigo               VARCHAR(20)  PRIMARY KEY,
  nome                 TEXT         NOT NULL,
  carga_horaria        INTEGER      NOT NULL CHECK (carga_horaria > 0),
  nucleo               nucleo_t     NOT NULL,
  periodo_aconselhado  SMALLINT     CHECK (periodo_aconselhado BETWEEN 1 AND 12),
  ementa               TEXT,
  fonte_ementa         TEXT,        -- ex.: "PPC BICT 2024, Anexo I, p. 91"
  ativo                BOOLEAN      NOT NULL DEFAULT TRUE,
  atualizado_em        TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 2. Tópico de ementa (conteúdo granular de uma disciplina)
--    É o que permite dizer "faltou RECURSÃO", e não só "faltou Programação".
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS topico (
  id                   VARCHAR(40)  PRIMARY KEY,           -- ex.: FIC101.recursao
  disciplina_codigo    VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo) ON DELETE CASCADE,
  descricao            TEXT         NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_topico_disciplina ON topico (disciplina_codigo);

-- ---------------------------------------------------------------------
-- 3. Dependência (aresta do grafo)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dependencia (
  id                   SERIAL       PRIMARY KEY,
  origem               VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo) ON DELETE CASCADE,
  destino              VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo) ON DELETE CASCADE,
  tipo                 tipo_dependencia_t NOT NULL,
  peso                 NUMERIC(3,2) NOT NULL DEFAULT 0.50 CHECK (peso BETWEEN 0 AND 1),
  fonte                fonte_evidencia_t NOT NULL,
  status_validacao     status_validacao_t NOT NULL DEFAULT 'proposta',
  observacao           TEXT,
  atualizado_por       TEXT,        -- RF07: quem ajustou o peso (docente/coordenação)
  atualizado_em        TIMESTAMPTZ  NOT NULL DEFAULT now(),
  CONSTRAINT ck_dep_sem_laco CHECK (origem <> destino),
  CONSTRAINT uq_dependencia UNIQUE (origem, destino, tipo)
);
CREATE INDEX IF NOT EXISTS ix_dep_destino ON dependencia (destino);

-- Quais tópicos da disciplina de origem sustentam a aresta
CREATE TABLE IF NOT EXISTS dependencia_topico (
  dependencia_id       INTEGER      NOT NULL REFERENCES dependencia(id) ON DELETE CASCADE,
  topico_id            VARCHAR(40)  NOT NULL REFERENCES topico(id) ON DELETE CASCADE,
  PRIMARY KEY (dependencia_id, topico_id)
);

-- ---------------------------------------------------------------------
-- 4. Relato da coleta com discentes (insumo do Guilherme)
--    Uma linha = uma resposta sobre UM par (disciplina cursada, disciplina anterior).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS relato (
  id                   VARCHAR(40)  PRIMARY KEY,           -- ex.: R001
  rodada               SMALLINT     NOT NULL DEFAULT 1,
  disciplina_cursada   VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo),
  conteudo_faltante    TEXT         NOT NULL,
  situacao             situacao_relato_t,                  -- em que situação a falta apareceu
  situacao_detalhe     TEXT,        -- descrição livre (ex.: "lista 3, percurso em árvore")
  disciplina_anterior  VARCHAR(20)  REFERENCES disciplina(codigo),
  papel                papel_relato_t,                     -- ajudou | teria_ajudado
  -- O que o discente fez para lidar com a falta: mesmas opções da pergunta do questionário (seção 4)
  como_lidou           TEXT[]       CHECK (como_lidou <@ ARRAY['estudo_proprio','colegas','professor','monitoria',
                         'internet','ia','curso_externo','sem_acao','trancou_cancelou','reprovou','outro']::TEXT[]),
  grupo                VARCHAR(40), -- agrupamento de relatos semelhantes
  topico_id            VARCHAR(40)  REFERENCES topico(id), -- tópico da ementa a que o relato se refere
  cobertura_ementa     cobertura_ementa_t NOT NULL DEFAULT 'nao_avaliado',
  divergencia          TEXT,        -- registro de divergência com a ementa/PPC
  periodo_letivo       VARCHAR(7),  -- quando cursou, ex.: 2025.2
  coletado_em          DATE
);
CREATE INDEX IF NOT EXISTS ix_relato_par ON relato (disciplina_anterior, disciplina_cursada);

-- ---------------------------------------------------------------------
-- 5. Histórico acadêmico anonimizado (RF02, RNF03)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS historico_item (
  id                   BIGSERIAL    PRIMARY KEY,
  lote_importacao      UUID         NOT NULL,
  id_discente          VARCHAR(64)  NOT NULL,   -- pseudônimo, NUNCA matrícula/nome/CPF
  codigo_disciplina    VARCHAR(20)  NOT NULL,   -- sem FK: aceita disciplina fora da base (gera aviso)
  periodo_letivo       VARCHAR(7)   NOT NULL,
  situacao             situacao_historico_t NOT NULL,
  nota                 NUMERIC(4,2) CHECK (nota BETWEEN 0 AND 10),
  frequencia           NUMERIC(5,2) CHECK (frequencia BETWEEN 0 AND 100),
  importado_em         TIMESTAMPTZ  NOT NULL DEFAULT now(),
  CONSTRAINT uq_historico UNIQUE (id_discente, codigo_disciplina, periodo_letivo)
);
CREATE INDEX IF NOT EXISTS ix_hist_discente ON historico_item (id_discente);

COMMIT;
