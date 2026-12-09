-- Table privileges for the Data API roles. Newer Supabase projects don't grant these automatically, so every
-- table is granted explicitly; row-level security still decides which rows each person sees or changes.
grant usage on schema public to anon, authenticated, service_role;

-- signed-out visitors (publishable key only): read the public demo library
grant select on public.projects, public.papers, public.chunks, public.extractions, public.reports,
  public.comparisons to anon;

-- signed-in people (including guests): their own data, under row-level security
grant select, insert, update, delete on public.projects, public.papers, public.chunks, public.extractions,
  public.reports, public.comparisons, public.reviews, public.conversations, public.messages to authenticated;
grant select, insert on public.usage_events to authenticated;
grant usage, select on sequence public.usage_events_id_seq to authenticated;

-- the server's secret key (demo library only)
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on function public.consume_quota(text, int, int) to service_role;
