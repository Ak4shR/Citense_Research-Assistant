"""Citense cloud backend: the same engine (agents, fact-checker, extraction) running statelessly on serverless
functions, with Supabase (Postgres + pgvector, storage, auth) for data and hosted models for embeddings,
reranking and generation."""
