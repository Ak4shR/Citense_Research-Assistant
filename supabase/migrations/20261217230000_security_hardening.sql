-- Security hardening (December 2026 audit).
--
-- 1. Least privilege: the browser roles keep only the table rights the app uses. TRUNCATE (which ignores row-level
--    security), TRIGGER and REFERENCES are revoked everywhere; signed-out visitors can only read the public demo.
-- 2. The search functions can only be called by signed-in users (they are expensive, so they are not left open to
--    anyone holding the public key).
-- 3. Updates are checked as strictly as inserts: a row can never be moved into someone else's project or paper.
-- 4. Hard per-account limits, enforced by the database itself, so nobody can fill the shared free-tier database by
--    calling the Supabase API directly.
-- 5. Size limits on every free-text column, and links must be http(s).

-- ---------------------------------------------------------------------------- 1. table privileges
do $$
declare t text;
begin
  foreach t in array array['projects','papers','chunks','extractions','reports','comparisons','reviews',
                           'conversations','messages','usage_events'] loop
    execute format('revoke all on table public.%I from anon, authenticated', t);
  end loop;
end $$;

-- signed-out visitors: read the public demo library (row-level security limits them to public rows)
grant select on public.projects, public.papers, public.chunks, public.extractions, public.reports,
                public.comparisons to anon;

-- signed-in users: exactly what the app does (row-level security limits every statement to their own rows)
grant select, insert, update, delete on public.projects, public.papers, public.chunks, public.extractions,
                                        public.reports, public.comparisons, public.reviews, public.conversations,
                                        public.messages to authenticated;
grant select, insert on public.usage_events to authenticated;
grant usage on sequence public.usage_events_id_seq to authenticated;

-- ---------------------------------------------------------------------------- 2. functions
revoke all on function public.match_chunks from public, anon;
grant execute on function public.match_chunks to authenticated, service_role;
revoke all on function public.paper_similarity from public, anon;
grant execute on function public.paper_similarity to authenticated, service_role;
revoke all on function public.touch_updated_at() from public, anon, authenticated;
revoke all on function public.consume_quota(text, int, int) from public, anon;
grant execute on function public.consume_quota(text, int, int) to authenticated, service_role;

-- ---------------------------------------------------------------------------- 3. stricter update checks
drop policy if exists "papers: update own" on public.papers;
create policy "papers: update own" on public.papers for update
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()) and not is_public
              and exists (select 1 from public.projects p where p.id = papers.project_id
                          and p.owner = (select auth.uid())));

drop policy if exists "chunks: update own" on public.chunks;
create policy "chunks: update own" on public.chunks for update
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and exists (select 1 from public.papers p where p.id = chunks.paper_id and p.owner = (select auth.uid())));

drop policy if exists "extractions: update own" on public.extractions;
create policy "extractions: update own" on public.extractions for update
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and exists (select 1 from public.papers p where p.id = extractions.paper_id
                          and p.owner = (select auth.uid())));

drop policy if exists "reports: update own" on public.reports;
create policy "reports: update own" on public.reports for update
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and exists (select 1 from public.papers p where p.id = reports.paper_id
                          and (p.owner = (select auth.uid()) or p.is_public)));

-- conversations may belong to one of your projects or to the public demo, never to someone else's project
drop policy if exists "conversations: own" on public.conversations;
create policy "conversations: own" on public.conversations for all
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and (project_id is null or exists (select 1 from public.projects p where p.id = conversations.project_id
                                                and (p.owner = (select auth.uid()) or p.is_public)))
              and (paper_id is null or exists (select 1 from public.papers p where p.id = conversations.paper_id
                                              and (p.owner = (select auth.uid()) or p.is_public))));

drop policy if exists "reviews: own" on public.reviews;
create policy "reviews: own" on public.reviews for all
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and (project_id is null or exists (select 1 from public.projects p where p.id = reviews.project_id
                                                and (p.owner = (select auth.uid()) or p.is_public))));

drop policy if exists "comparisons: insert own" on public.comparisons;
create policy "comparisons: insert own" on public.comparisons for insert
  with check (owner = (select auth.uid())
              and (project_id is null or exists (select 1 from public.projects p where p.id = comparisons.project_id
                                                and p.owner = (select auth.uid()))));
drop policy if exists "comparisons: update own" on public.comparisons;
create policy "comparisons: update own" on public.comparisons for update
  using (owner = (select auth.uid()))
  with check (owner = (select auth.uid())
              and (project_id is null or exists (select 1 from public.projects p where p.id = comparisons.project_id
                                                and p.owner = (select auth.uid()))));

-- ---------------------------------------------------------------------------- 4. per-account limits
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

create table if not exists private.owner_usage (
  owner uuid not null,
  kind  text not null,
  n     integer not null default 0,
  primary key (owner, kind)
);
revoke all on private.owner_usage from public, anon, authenticated;

-- Counts each account's rows per table; an insert past the limit is refused and rolled back. Rows without an
-- owner (the shared demo library, written only by the service role) are not counted.
create or replace function private.enforce_owner_limit() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  cap integer := tg_argv[0]::integer;
  cur integer;
begin
  if tg_op = 'INSERT' then
    if new.owner is null then return null; end if;
    insert into private.owner_usage as u (owner, kind, n) values (new.owner, tg_table_name, 1)
      on conflict (owner, kind) do update set n = u.n + 1
      returning u.n into cur;
    if cur > cap then
      raise exception 'Account limit reached: at most % % per account.', cap, tg_table_name
        using errcode = 'P0001', hint = 'Delete some items to make room.';
    end if;
  elsif tg_op = 'DELETE' then
    if old.owner is not null then
      update private.owner_usage set n = greatest(n - 1, 0) where owner = old.owner and kind = tg_table_name;
    end if;
  end if;
  return null;
end $$;
revoke all on function private.enforce_owner_limit() from public, anon, authenticated;

do $$
declare
  lim record;
begin
  for lim in select * from (values ('projects', 50), ('papers', 200), ('chunks', 20000), ('extractions', 200),
                                   ('reports', 400), ('comparisons', 300), ('reviews', 100),
                                   ('conversations', 500), ('messages', 6000)) v(t, cap) loop
    execute format('drop trigger if exists owner_limit on public.%I', lim.t);
    execute format('create trigger owner_limit after insert or delete on public.%I for each row '
                   'execute function private.enforce_owner_limit(%s)', lim.t, lim.cap);
    execute format('insert into private.owner_usage (owner, kind, n) '
                   'select owner, %L, count(*) from public.%I where owner is not null group by owner '
                   'on conflict (owner, kind) do update set n = excluded.n', lim.t, lim.t);
  end loop;
end $$;

-- uploads: at most 200 PDFs per account in storage
drop policy if exists "papers bucket: upload own" on storage.objects;
create policy "papers bucket: upload own" on storage.objects for insert to authenticated
  with check (bucket_id = 'papers'
              and (storage.foldername(name))[1] = (select auth.uid())::text
              and (select count(*) from storage.objects o
                   where o.bucket_id = 'papers'
                     and (storage.foldername(o.name))[1] = (select auth.uid())::text) < 200);

-- usage events are only needed for the hourly quota window
create index if not exists usage_events_created_idx on public.usage_events (created_at);

-- ---------------------------------------------------------------------------- 5. size and format limits
alter table public.projects      add constraint projects_name_len      check (char_length(name) <= 200);
alter table public.projects      add constraint projects_desc_len      check (description is null or char_length(description) <= 2000);
alter table public.papers        add constraint papers_title_len       check (char_length(title) <= 1000);
alter table public.papers        add constraint papers_abstract_len    check (abstract is null or char_length(abstract) <= 20000);
alter table public.papers        add constraint papers_url_http        check (url is null or url = '' or url ~* '^https?://');
alter table public.papers        add constraint papers_pages_size      check (pages is null or pg_column_size(pages) <= 8000000);
alter table public.papers        add constraint papers_keywords_count  check (keywords is null or cardinality(keywords) <= 20);
alter table public.papers        add constraint papers_authors_count   check (authors is null or cardinality(authors) <= 500);
alter table public.chunks        add constraint chunks_text_len        check (char_length(text) <= 20000);
alter table public.messages      add constraint messages_content_len   check (char_length(content) <= 100000);
alter table public.messages      add constraint messages_answer_size   check (answer is null or pg_column_size(answer) <= 2000000);
alter table public.conversations add constraint conversations_title_len check (title is null or char_length(title) <= 300);
alter table public.reviews       add constraint reviews_topic_len      check (char_length(topic) <= 500);
alter table public.reviews       add constraint reviews_data_size      check (pg_column_size(data) <= 4000000);
alter table public.reports       add constraint reports_data_size      check (pg_column_size(data) <= 4000000);
alter table public.comparisons   add constraint comparisons_data_size  check (pg_column_size(data) <= 4000000);
alter table public.extractions   add constraint extractions_data_size  check (pg_column_size(data) <= 4000000);
