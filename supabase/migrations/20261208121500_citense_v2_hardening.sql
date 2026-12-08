-- Follow-up from the Supabase advisors: no SECURITY DEFINER function in the API, one permissive policy per
-- action, and indexes on foreign keys.

-- quotas: runs with the caller's own rights; people may only record (and read) their own usage
create policy "usage: insert own" on public.usage_events for insert to authenticated
  with check (owner = (select auth.uid()));
create or replace function public.consume_quota(p_kind text, p_limit int, p_window_seconds int default 3600)
returns boolean
language plpgsql security invoker set search_path = public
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

-- split "for all" write policies into insert / update / delete so SELECT has a single permissive policy
drop policy "chunks: write own" on public.chunks;
create policy "chunks: insert own" on public.chunks for insert with check (
  owner = (select auth.uid()) and exists (select 1 from public.papers p where p.id = paper_id and p.owner = (select auth.uid())));
create policy "chunks: update own" on public.chunks for update using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()));
create policy "chunks: delete own" on public.chunks for delete using (owner = (select auth.uid()));

drop policy "extractions: write own" on public.extractions;
create policy "extractions: insert own" on public.extractions for insert with check (
  owner = (select auth.uid()) and exists (select 1 from public.papers p where p.id = paper_id and p.owner = (select auth.uid())));
create policy "extractions: update own" on public.extractions for update using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()));
create policy "extractions: delete own" on public.extractions for delete using (owner = (select auth.uid()));

drop policy "reports: write own" on public.reports;
create policy "reports: insert own" on public.reports for insert with check (
  owner = (select auth.uid()) and exists (
    select 1 from public.papers p where p.id = paper_id and (p.owner = (select auth.uid()) or p.is_public)));
create policy "reports: update own" on public.reports for update using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()));
create policy "reports: delete own" on public.reports for delete using (owner = (select auth.uid()));

drop policy "comparisons: write own" on public.comparisons;
create policy "comparisons: insert own" on public.comparisons for insert with check (owner = (select auth.uid()));
create policy "comparisons: update own" on public.comparisons for update using (owner = (select auth.uid()))
  with check (owner = (select auth.uid()));
create policy "comparisons: delete own" on public.comparisons for delete using (owner = (select auth.uid()));

-- foreign-key indexes (cascading deletes and per-owner lookups)
create index chunks_owner_idx on public.chunks (owner);
create index comparisons_owner_idx on public.comparisons (owner);
create index comparisons_project_idx on public.comparisons (project_id);
create index conversations_paper_idx on public.conversations (paper_id);
create index conversations_project_idx on public.conversations (project_id);
create index extractions_owner_idx on public.extractions (owner);
create index messages_owner_idx on public.messages (owner);
create index reports_owner_idx on public.reports (owner);
create index reviews_owner_idx on public.reviews (owner);
create index reviews_project_idx on public.reviews (project_id);
