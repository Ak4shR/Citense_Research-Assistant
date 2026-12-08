-- Citense v2 schema: projects, papers, chunks (pgvector + full-text search), saved results, chats, quotas.
-- Every table is protected by row-level security: people see their own rows plus the public demo library.
-- Rows with owner = null belong to the public demo library and can only be written by the server (service role).

create extension if not exists vector with schema extensions;

-- ---------------------------------------------------------------- projects
create table public.projects (
  id          uuid primary key default gen_random_uuid(),
  owner       uuid references auth.users on delete cascade default auth.uid(),
  name        text not null check (char_length(name) between 1 and 120),
  description text not null default '' check (char_length(description) <= 2000),
  is_public   boolean not null default false,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index projects_owner_idx on public.projects (owner);

-- ---------------------------------------------------------------- papers
create table public.papers (
  id          uuid primary key default gen_random_uuid(),
  owner       uuid references auth.users on delete cascade default auth.uid(),
  project_id  uuid not null references public.projects on delete cascade,
  title       text not null default 'Untitled paper',
  authors     text[] not null default '{}',
  year        int check (year is null or year between 1600 and 2200),
  venue       text,
  abstract    text,
  source      text not null default 'upload' check (source in ('upload', 'arxiv', 'semantic_scholar', 'text')),
  arxiv_id    text,
  doi         text,
  s2_id       text,
  url         text,
  pdf_path    text,                      -- storage object path for uploads; null for arXiv (streamed from arXiv)
  pages       text[] not null default '{}',
  n_pages     int not null default 0,
  n_chunks    int not null default 0,
  keywords    text[] not null default '{}',
  status      text not null default 'processing' check (status in ('processing', 'ready', 'failed')),
  error       text,
  is_public   boolean not null default false,
  created_at  timestamptz not null default now()
);
create index papers_project_idx on public.papers (project_id);
create index papers_owner_idx on public.papers (owner);
create unique index papers_project_arxiv_uidx on public.papers (project_id, arxiv_id) where arxiv_id is not null;

-- ---------------------------------------------------------------- chunks (search units)
create table public.chunks (
  id         text primary key,             -- "<paper_id>:<index>"
  paper_id   uuid not null references public.papers on delete cascade,
  owner      uuid references auth.users on delete cascade,
  idx        int not null,
  page       int not null default 1,
  section    text not null default '',
  text       text not null,
  embedding  extensions.vector(768),
  fts        tsvector generated always as (
               setweight(to_tsvector('english', coalesce(section, '')), 'A') ||
               setweight(to_tsvector('english', text), 'B')) stored
);
create index chunks_paper_idx on public.chunks (paper_id, idx);
create index chunks_fts_idx on public.chunks using gin (fts);
create index chunks_embedding_idx on public.chunks using hnsw (embedding extensions.vector_cosine_ops);

-- ---------------------------------------------------------------- saved results
create table public.extractions (
  paper_id   uuid primary key references public.papers on delete cascade,
  owner      uuid references auth.users on delete cascade,
  data       jsonb not null,
  created_at timestamptz not null default now()
);

create table public.reports (
  id         uuid primary key default gen_random_uuid(),
  paper_id   uuid not null references public.papers on delete cascade,
  owner      uuid references auth.users on delete cascade default auth.uid(),
  generator  text not null default '',
  data       jsonb not null,
  created_at timestamptz not null default now(),
  constraint reports_paper_owner_key unique nulls not distinct (paper_id, owner)
);

create table public.comparisons (
  id         uuid primary key default gen_random_uuid(),
  owner      uuid references auth.users on delete cascade default auth.uid(),
  project_id uuid references public.projects on delete cascade,
  paper_ids  uuid[] not null,
  cache_key  text not null,
  data       jsonb not null,
  created_at timestamptz not null default now(),
  constraint comparisons_key_owner_key unique nulls not distinct (cache_key, owner)
);

create table public.reviews (
  id         uuid primary key default gen_random_uuid(),
  owner      uuid references auth.users on delete cascade default auth.uid(),
  project_id uuid references public.projects on delete cascade,
  topic      text not null,
  data       jsonb not null,
  created_at timestamptz not null default now()
);

-- ---------------------------------------------------------------- conversations
create table public.conversations (
  id         uuid primary key default gen_random_uuid(),
  owner      uuid not null references auth.users on delete cascade default auth.uid(),
  project_id uuid not null references public.projects on delete cascade,
  paper_id   uuid references public.papers on delete cascade,
  title      text not null default 'New conversation',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index conversations_owner_idx on public.conversations (owner, updated_at desc);

create table public.messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations on delete cascade,
  owner           uuid not null references auth.users on delete cascade default auth.uid(),
  role            text not null check (role in ('user', 'assistant')),
  content         text not null,
  answer          jsonb,
  created_at      timestamptz not null default now()
);
create index messages_conversation_idx on public.messages (conversation_id, created_at);

-- ---------------------------------------------------------------- fair-use quotas
create table public.usage_events (
  id         bigint generated always as identity primary key,
  owner      uuid not null references auth.users on delete cascade default auth.uid(),
  kind       text not null,
  created_at timestamptz not null default now()
);
create index usage_events_owner_kind_idx on public.usage_events (owner, kind, created_at desc);

-- ---------------------------------------------------------------- row-level security
alter table public.projects      enable row level security;
alter table public.papers        enable row level security;
alter table public.chunks        enable row level security;
alter table public.extractions   enable row level security;
alter table public.reports       enable row level security;
alter table public.comparisons   enable row level security;
alter table public.reviews       enable row level security;
alter table public.conversations enable row level security;
alter table public.messages      enable row level security;
alter table public.usage_events  enable row level security;

-- read: own rows or the public demo library; write: own rows only
create policy "projects: read own or public" on public.projects for select using (owner = (select auth.uid()) or is_public);
create policy "projects: insert own" on public.projects for insert with check (owner = (select auth.uid()) and not is_public);
create policy "projects: update own" on public.projects for update using (owner = (select auth.uid())) with check (owner = (select auth.uid()) and not is_public);
create policy "projects: delete own" on public.projects for delete using (owner = (select auth.uid()));

create policy "papers: read own or public" on public.papers for select using (owner = (select auth.uid()) or is_public);
create policy "papers: insert own" on public.papers for insert with check (
  owner = (select auth.uid()) and not is_public
  and exists (select 1 from public.projects p where p.id = project_id and p.owner = (select auth.uid())));
create policy "papers: update own" on public.papers for update using (owner = (select auth.uid())) with check (owner = (select auth.uid()) and not is_public);
create policy "papers: delete own" on public.papers for delete using (owner = (select auth.uid()));

create policy "chunks: read own or public" on public.chunks for select using (
  owner = (select auth.uid()) or exists (select 1 from public.papers p where p.id = paper_id and p.is_public));
create policy "chunks: write own" on public.chunks for all using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()) and exists (select 1 from public.papers p where p.id = paper_id and p.owner = (select auth.uid())));

create policy "extractions: read own or public" on public.extractions for select using (
  owner = (select auth.uid()) or exists (select 1 from public.papers p where p.id = paper_id and p.is_public));
create policy "extractions: write own" on public.extractions for all using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()));

create policy "reports: read own or shared" on public.reports for select using (
  owner = (select auth.uid()) or (owner is null and exists (select 1 from public.papers p where p.id = paper_id and p.is_public)));
create policy "reports: write own" on public.reports for all using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()) and exists (
    select 1 from public.papers p where p.id = paper_id and (p.owner = (select auth.uid()) or p.is_public)));

create policy "comparisons: read own or shared" on public.comparisons for select using (owner = (select auth.uid()) or owner is null);
create policy "comparisons: write own" on public.comparisons for all using (owner = (select auth.uid())) with check (owner = (select auth.uid()));

create policy "reviews: own" on public.reviews for all using (owner = (select auth.uid())) with check (owner = (select auth.uid()));
create policy "conversations: own" on public.conversations for all using (owner = (select auth.uid())) with check (owner = (select auth.uid()));
create policy "messages: own" on public.messages for all using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()) and exists (
    select 1 from public.conversations c where c.id = conversation_id and c.owner = (select auth.uid())));
create policy "usage: read own" on public.usage_events for select using (owner = (select auth.uid()));

-- ---------------------------------------------------------------- hybrid search (dense + keyword, fused with RRF)
-- SECURITY INVOKER: row-level security still decides which chunks the caller can see.
create or replace function public.match_chunks(
  query_embedding extensions.vector(768),
  query_text      text,
  paper_ids       uuid[],
  match_count     int default 20,
  rrf_k           int default 60
) returns table (
  id text, paper_id uuid, idx int, page int, section text, text text,
  dense_rank int, keyword_rank int, dense_score float, score float
)
language sql stable security invoker set search_path = public, extensions
as $$
  with q as (
    -- OR-match the question's words instead of requiring all of them
    select nullif(replace(plainto_tsquery('english', coalesce(query_text, ''))::text, '&', '|'), '')::tsquery as tsq
  ),
  dense as (
    select c.id, (1 - (c.embedding <=> query_embedding))::float as sim,
           row_number() over (order by c.embedding <=> query_embedding)::int as r
    from public.chunks c
    where c.paper_id = any(paper_ids) and c.embedding is not null and query_embedding is not null
    order by c.embedding <=> query_embedding
    limit greatest(match_count, 1) * 2
  ),
  kw as (
    select c.id, row_number() over (order by ts_rank_cd(c.fts, q.tsq) desc)::int as r
    from public.chunks c, q
    where q.tsq is not null and c.paper_id = any(paper_ids) and c.fts @@ q.tsq
    order by ts_rank_cd(c.fts, q.tsq) desc
    limit greatest(match_count, 1) * 2
  ),
  ids as (select id from dense union select id from kw)
  select c.id, c.paper_id, c.idx, c.page, c.section, c.text, d.r, k.r, d.sim,
         (coalesce(1.0 / (rrf_k + d.r), 0) + coalesce(1.0 / (rrf_k + k.r), 0))::float as score
  from ids join public.chunks c on c.id = ids.id
  left join dense d on d.id = ids.id
  left join kw k on k.id = ids.id
  order by score desc, c.paper_id, c.idx
  limit greatest(match_count, 1);
$$;

-- ---------------------------------------------------------------- quotas: atomically check and record one use
create or replace function public.consume_quota(p_kind text, p_limit int, p_window_seconds int default 3600)
returns boolean
language plpgsql security definer set search_path = public
as $$
declare
  uid uuid := auth.uid();
  used int;
begin
  if uid is null then return false; end if;
  if p_limit <= 0 then return true; end if;
  perform pg_advisory_xact_lock(hashtext(uid::text || p_kind));
  select count(*) into used from public.usage_events
   where owner = uid and kind = p_kind and created_at > now() - make_interval(secs => p_window_seconds);
  if used >= p_limit then return false; end if;
  insert into public.usage_events (owner, kind) values (uid, p_kind);
  return true;
end;
$$;
revoke all on function public.consume_quota(text, int, int) from public, anon;
grant execute on function public.consume_quota(text, int, int) to authenticated;

-- keep updated_at fresh
create or replace function public.touch_updated_at() returns trigger language plpgsql set search_path = '' as $$
begin new.updated_at = now(); return new; end; $$;
create trigger projects_touch before update on public.projects for each row execute function public.touch_updated_at();
create trigger conversations_touch before update on public.conversations for each row execute function public.touch_updated_at();

-- ---------------------------------------------------------------- storage: private bucket for uploaded PDFs
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('papers', 'papers', false, 26214400, array['application/pdf'])
on conflict (id) do nothing;

-- files live under "<user id>/<file>"; people can only touch their own folder
create policy "papers bucket: read own" on storage.objects for select to authenticated
  using (bucket_id = 'papers' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "papers bucket: upload own" on storage.objects for insert to authenticated
  with check (bucket_id = 'papers' and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "papers bucket: delete own" on storage.objects for delete to authenticated
  using (bucket_id = 'papers' and (storage.foldername(name))[1] = (select auth.uid())::text);
