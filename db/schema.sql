-- AI Support Desk schema for Supabase Postgres.
-- Run once in the Supabase SQL editor (or psql). Safe to re-run.
-- EMBEDDING_DIM must match the vector size below (768 for gemini-embedding-2; 1024 for voyage-3.5).

create extension if not exists vector;

create table if not exists chunks (
  id            bigint generated always as identity primary key,
  collection    text not null,
  doc_path      text not null,
  title         text not null,
  url           text not null,
  heading       text,
  content       text not null,
  embedding     vector(768) not null,
  content_hash  text not null,
  ingested_at   timestamptz not null default now(),
  unique (collection, content_hash)
);

create index if not exists chunks_embedding_hnsw
  on chunks using hnsw (embedding vector_cosine_ops);
create index if not exists chunks_collection_idx on chunks (collection);

create table if not exists tickets (
  id                   uuid primary key,
  created_at           timestamptz not null default now(),
  status               text not null default 'open' check (status in ('open', 'in_progress', 'resolved')),
  category             text not null,
  urgency              text not null check (urgency in ('low', 'normal', 'high')),
  question             text not null,
  summary              text not null,
  draft_reply          text not null,
  user_email           text,          -- optional, only if the user typed it for follow-up
  retrieved_chunk_ids  bigint[] not null default '{}'
);

create index if not exists tickets_status_idx on tickets (status, created_at desc);

create table if not exists request_log (
  id             bigint generated always as identity primary key,
  created_at     timestamptz not null default now(),
  collection     text not null,
  category       text not null,
  outcome        text not null check (outcome in ('answered', 'escalated', 'out_of_scope')),
  latency_ms     integer not null,
  input_tokens   integer not null default 0,
  output_tokens  integer not null default 0,
  retrieved_chunk_ids  bigint[] not null default '{}',
  top_similarity       real          -- best retrieval score; null when retrieval didn't run
);

-- Migrations for databases created before these columns/rules existed (no-ops otherwise).
alter table request_log add column if not exists retrieved_chunk_ids bigint[] not null default '{}';
alter table request_log add column if not exists top_similarity real;
update chunks set heading = title where heading is null;

create index if not exists request_log_created_idx on request_log (created_at desc);

-- The backend connects with the service connection string (server-side only).
-- Lock the tables down for the public anon/authenticated roles that Supabase exposes via its REST API.
alter table chunks enable row level security;
alter table tickets enable row level security;
alter table request_log enable row level security;
