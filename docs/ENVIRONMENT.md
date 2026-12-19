# Configuration reference

Keep credentials in the appropriate server environment. Keep local overrides out of Git. Browser variables are public at build time. This inventory lists names and purposes only.

## Hosted app

| Names | Purpose |
|---|---|
| NEXT_PUBLIC_SUPABASE_URL | Browser Auth, database and storage endpoint |
| NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, NEXT_PUBLIC_SUPABASE_ANON_KEY | Browser publishable credential and legacy alias |
| NEXT_PUBLIC_API_URL | Browser API origin for this deployment |
| SUPABASE_URL | API database, authentication and storage endpoint |
| SUPABASE_PUBLISHABLE_KEY, SUPABASE_ANON_KEY | API client with the caller's RLS context |
| SUPABASE_SERVICE_KEY, SUPABASE_SERVICE_ROLE_KEY, SUPABASE_SECRET_KEY | Server-only administrative credential aliases for demo seeding, IP quotas and account cleanup |
| CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN | Hosted text generation, embedding and reranking. Also used in the manual public benchmark |
| GROQ_API_KEY, CITENSE_GROQ_ZDR | Optional fallback credential and operator confirmation of organization-wide zero retention |
| SEMANTIC_SCHOLAR_API_KEY | Optional scholarly lookup credential |
| CITENSE_ALLOWED_ORIGINS, CITENSE_ALLOWED_ORIGIN_REGEX | Trusted web origins and optional preview matcher |
| CITENSE_ENABLE_DOCS, CITENSE_LOG_LEVEL | Interactive API docs switch and logging verbosity |
| CITENSE_LLM_JUDGE | Batched evidence checking |
| CITENSE_QUOTA_ASK, CITENSE_QUOTA_JOB, CITENSE_QUOTA_INGEST | Per-account hourly ceilings |
| CITENSE_IP_QUOTA_ASK, CITENSE_IP_QUOTA_JOB, CITENSE_IP_QUOTA_INGEST, CITENSE_IP_QUOTA_SEED, CITENSE_IP_QUOTA_ACCOUNT | Address-based hourly ceilings for questions, jobs, imports, seeding and account operations |

## Shared engine, local tooling and optional adapters

These override Settings fields where supported. Hosted safeguards still take precedence.

| Names | Purpose |
|---|---|
| CITENSE_WORKSPACE, CITENSE_DATABASE_URL, DATABASE_URL, CITENSE_UPLOAD_TTL_HOURS | Local library, database and upload expiry |
| CITENSE_CHUNK_SIZE, CITENSE_CHUNK_OVERLAP, CITENSE_DROP_REFERENCES | Chunk creation and reference handling |
| CITENSE_EMBEDDING_MODEL, CITENSE_RERANKER_MODEL, CITENSE_RETRIEVAL_MODE, CITENSE_USE_RERANKER | Retrieval backends |
| CITENSE_CANDIDATES_PER_RETRIEVER, CITENSE_RERANK_TOP_N, CITENSE_TOP_K | Candidate and context limits |
| CITENSE_RRF_K, CITENSE_DENSE_WEIGHT, CITENSE_BM25_WEIGHT | Fusion settings |
| CITENSE_MIN_RELEVANCE, CITENSE_MIN_RERANK_SCORE | Relevance gates |
| CITENSE_USE_QUERY_REWRITING, CITENSE_N_QUERY_REWRITES, CITENSE_USE_HYDE, CITENSE_USE_LANGCHAIN | Query expansion and orchestration |
| CITENSE_LLM_PROVIDER, CITENSE_LLM_MODEL, CITENSE_LLM_BASE_URL, CITENSE_LLM_ACCOUNT_ID | Model configuration |
| CITENSE_LLM_API_KEY, CITENSE_API_KEY, OPENROUTER_API_KEY, OPENAI_API_KEY | Local provider credential overrides and aliases |
| CITENSE_GROQ_API_KEY, CITENSE_GROQ_MODEL | Fallback configuration |
| CITENSE_GEMINI_API_KEY, GEMINI_API_KEY, GOOGLE_API_KEY, CITENSE_GEMINI_MODEL | Legacy settings. Excluded from the hosted user-content chain |
| CITENSE_TEMPERATURE, CITENSE_MAX_TOKENS, CITENSE_REQUEST_TIMEOUT | Generation limits |
| CITENSE_MIN_FAITHFULNESS, CITENSE_SUPPORT_THRESHOLD, CITENSE_NLI_MODEL, CITENSE_ENTAILMENT_THRESHOLD, CITENSE_STRICT_MODE | Evidence checks |
| CITENSE_ENABLE_TRACING, CITENSE_LANGSMITH_PROJECT, LANGSMITH_API_KEY, LANGCHAIN_API_KEY, LANGSMITH_TRACING, LANGCHAIN_TRACING_V2 | Optional tracing controls. Keep external tracing disabled for private material |
| PYTHON_DOTENV_DISABLED, CITENSE_TEST_DATABASE_URL, CITENSE_TEST_APP_ON_POSTGRES, CITENSE_TEST_PG_DSN | Test isolation and disposable Postgres connections |
| NEXT_DIST_DIR, NEXT_TELEMETRY_DISABLED, PLAYWRIGHT_BROWSERS_PATH, PLAYWRIGHT_CHROME_PATH, CI, NODE_ENV | Build output, telemetry, test browser and runtime mode |
