-- Schema separado: linhas históricas de fonte_chunk não são promovidas automaticamente.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS ke_snapshot_v1 (
    geracao CHAR(64) PRIMARY KEY CHECK (geracao ~ '^[0-9a-f]{64}$'),
    repositorio TEXT NOT NULL,
    commit_sha CHAR(40) NOT NULL CHECK (commit_sha ~ '^[0-9a-f]{40}$'),
    modelo_digest CHAR(64) NOT NULL CHECK (modelo_digest ~ '^[0-9a-f]{64}$'),
    transformacao TEXT NOT NULL,
    manifesto TEXT NOT NULL,
    total_chunks INTEGER NOT NULL CHECK (total_chunks > 0),
    criado_em TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ke_chunk_v1 (
    id BIGSERIAL PRIMARY KEY,
    geracao CHAR(64) NOT NULL REFERENCES ke_snapshot_v1(geracao),
    caminho TEXT NOT NULL,
    linha_inicio INTEGER NOT NULL CHECK (linha_inicio >= 1),
    linha_fim INTEGER NOT NULL CHECK (linha_fim >= linha_inicio),
    conteudo TEXT NOT NULL,
    conteudo_hash CHAR(64) NOT NULL CHECK (conteudo_hash ~ '^[0-9a-f]{64}$'),
    embedding vector(1024) NOT NULL,
    UNIQUE (geracao, caminho, linha_inicio, linha_fim)
);
CREATE INDEX IF NOT EXISTS ke_chunk_v1_geracao_idx ON ke_chunk_v1 (geracao);
CREATE INDEX IF NOT EXISTS ke_chunk_v1_fts_idx ON ke_chunk_v1 USING gin (to_tsvector('portuguese', conteudo));
-- Baseline exata antes de ANN: não introduzir HNSW sem teste por geração/filtro.
