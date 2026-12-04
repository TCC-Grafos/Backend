-- =====================================================================
-- Base de conhecimento curricular – BICT/UFMA (TCC)
-- PostgreSQL 14+
-- Versão do esquema: 2.0 (2026-11-24)
--
-- Idempotente: pode rodar num banco vazio OU num banco com o esquema 1.0.
--
-- Convenção das arestas: origem = disciplina BASE (a que ajuda),
--                        destino = disciplina que DEPENDE dela.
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
  CREATE TYPE tipo_dependencia_t AS ENUM ('prerequisito_formal', 'aconselhada', 'conceitual');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  CREATE TYPE fonte_evidencia_t AS ENUM ('ppc', 'ementa', 'relato', 'docente');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
  -- Só 'confirmada' influencia cálculos voltados ao aluno (ver bict_kb/politica.py)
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
-- 0. Versões da base
--    Uma linha por conteúdo distinto (sha256). O snapshot guarda o grafo
--    exatamente como foi carregado, para reproduzir cálculos antigos (RNF01).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS versao_base (
  id                   SERIAL       PRIMARY KEY,
  rotulo               VARCHAR(40)  NOT NULL UNIQUE,     -- ex.: v1.0
  sha256               CHAR(64)     NOT NULL UNIQUE,
  descricao            TEXT,
  resumo               JSONB        NOT NULL,
  snapshot             JSONB        NOT NULL,
  criada_em            TIMESTAMPTZ  NOT NULL DEFAULT now()
);
ALTER TABLE versao_base ADD COLUMN IF NOT EXISTS aplicada_em TIMESTAMPTZ NOT NULL DEFAULT now();
-- versão atual = a aplicada por último (reaplicar um conteúdo antigo o torna atual de novo)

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
  fonte_ementa         TEXT,
  ativo                BOOLEAN      NOT NULL DEFAULT TRUE,   -- FALSE = saiu da versão atual da base
  atualizado_em        TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- 2. Tópico de ementa
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS topico (
  id                   VARCHAR(40)  PRIMARY KEY,
  disciplina_codigo    VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo) ON DELETE CASCADE,
  descricao            TEXT         NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_topico_disciplina ON topico (disciplina_codigo);

-- ---------------------------------------------------------------------
-- 3. Dependência (aresta)
--    peso / status_validacao      = valores da BASE (CSV). A recarga escreve aqui.
--    peso_docente / status_docente = ajuste docente (RF07). A recarga NUNCA escreve aqui.
--    Valor efetivo = ajuste docente, se houver; senão o da base (view dependencia_efetiva).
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
  atualizado_em        TIMESTAMPTZ  NOT NULL DEFAULT now(),
  CONSTRAINT ck_dep_sem_laco CHECK (origem <> destino),
  CONSTRAINT uq_dependencia UNIQUE (origem, destino, tipo)
);
-- migração 1.0 -> 2.0
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS ativa          BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS peso_docente   NUMERIC(3,2) CHECK (peso_docente BETWEEN 0 AND 1);
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS status_docente status_validacao_t;
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS ajustado_por   TEXT;
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS ajustado_em    TIMESTAMPTZ;
ALTER TABLE dependencia ADD COLUMN IF NOT EXISTS justificativa_ajuste TEXT;
ALTER TABLE dependencia DROP COLUMN IF EXISTS atualizado_por;   -- substituída por ajustado_por
CREATE INDEX IF NOT EXISTS ix_dep_destino ON dependencia (destino);

CREATE TABLE IF NOT EXISTS dependencia_topico (
  dependencia_id       INTEGER      NOT NULL REFERENCES dependencia(id) ON DELETE CASCADE,
  topico_id            VARCHAR(40)  NOT NULL REFERENCES topico(id) ON DELETE CASCADE,
  PRIMARY KEY (dependencia_id, topico_id)
);

CREATE OR REPLACE VIEW dependencia_efetiva AS
SELECT d.id, d.origem, d.destino, d.tipo, d.fonte, d.observacao, d.ativa,
       d.peso                                   AS peso_base,
       d.status_validacao                       AS status_base,
       d.peso_docente, d.status_docente, d.ajustado_por, d.ajustado_em, d.justificativa_ajuste,
       COALESCE(d.peso_docente, d.peso)         AS peso,
       COALESCE(d.status_docente, d.status_validacao) AS status,
       COALESCE(ARRAY(SELECT dt.topico_id FROM dependencia_topico dt
                      WHERE dt.dependencia_id = d.id ORDER BY dt.topico_id), '{}') AS topicos
FROM dependencia d;

-- ---------------------------------------------------------------------
-- 4. Relato da coleta com discentes
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS relato (
  id                   VARCHAR(40)  PRIMARY KEY,
  rodada               SMALLINT     NOT NULL DEFAULT 1,
  disciplina_cursada   VARCHAR(20)  NOT NULL REFERENCES disciplina(codigo),
  conteudo_faltante    TEXT         NOT NULL,
  situacao             situacao_relato_t,
  situacao_detalhe     TEXT,
  disciplina_anterior  VARCHAR(20)  REFERENCES disciplina(codigo),
  papel                papel_relato_t,
  como_lidou           TEXT[]       CHECK (como_lidou <@ ARRAY['estudo_proprio','colegas','professor','monitoria',
                         'internet','ia','curso_externo','sem_acao','trancou_cancelou','reprovou','outro']::TEXT[]),
  grupo                VARCHAR(40),
  topico_id            VARCHAR(40)  REFERENCES topico(id),
  cobertura_ementa     cobertura_ementa_t NOT NULL DEFAULT 'nao_avaliado',
  divergencia          TEXT,
  periodo_letivo       VARCHAR(7),
  coletado_em          DATE         -- DATE do Postgres também recusa 2026-02-31
);
CREATE INDEX IF NOT EXISTS ix_relato_par ON relato (disciplina_anterior, disciplina_cursada);

-- ---------------------------------------------------------------------
-- 5. Histórico acadêmico anonimizado (RF02, RNF03)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS historico_item (
  id                   BIGSERIAL    PRIMARY KEY,
  lote_importacao      UUID         NOT NULL,
  id_discente          VARCHAR(64)  NOT NULL,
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
