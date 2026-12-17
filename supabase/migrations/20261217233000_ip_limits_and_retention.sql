-- Per-IP limits and data retention.
--
-- Hourly per-account quotas alone don't stop one machine from creating many guest accounts, so expensive API
-- calls are also limited per network address. Addresses are never stored: only a salted SHA-256 hash, kept for
-- the length of the window. Both functions run only with the API's service key.

create table if not exists private.ip_events (
  ip_hash    text not null,
  kind       text not null,
  created_at timestamptz not null default now()
);
create index if not exists ip_events_lookup_idx on private.ip_events (ip_hash, kind, created_at);
create index if not exists ip_events_created_idx on private.ip_events (created_at);
revoke all on private.ip_events from public, anon, authenticated;

create or replace function public.consume_ip_quota(p_ip_hash text, p_kind text, p_limit int,
                                                   p_window_seconds int default 3600)
returns boolean language plpgsql security definer set search_path = '' as $$
declare used int;
begin
  if p_limit <= 0 then return true; end if;
  if p_ip_hash is null or length(p_ip_hash) <> 64 then return false; end if;
  perform pg_advisory_xact_lock(hashtext(p_ip_hash || p_kind));
  select count(*) into used from private.ip_events
   where ip_hash = p_ip_hash and kind = p_kind and created_at > now() - make_interval(secs => p_window_seconds);
  if used >= p_limit then return false; end if;
  insert into private.ip_events (ip_hash, kind) values (p_ip_hash, p_kind);
  return true;
end $$;
revoke all on function public.consume_ip_quota(text, text, int, int) from public, anon, authenticated;
grant execute on function public.consume_ip_quota(text, text, int, int) to service_role;

-- Housekeeping, called by the API's scheduled health check: drops expired rate-limit records and returns guest
-- accounts that haven't been used for p_days, so the API can delete their files and then the accounts (which
-- removes all their rows through the foreign keys).
create or replace function public.stale_guest_accounts(p_days int default 30, p_limit int default 50)
returns setof uuid language plpgsql security definer set search_path = '' as $$
begin
  delete from private.ip_events where created_at < now() - interval '2 days';
  delete from public.usage_events where created_at < now() - interval '2 days';
  return query
    select u.id from auth.users u
     where u.is_anonymous
       and coalesce(u.last_sign_in_at, u.created_at) < now() - make_interval(days => greatest(p_days, 7))
     order by u.created_at
     limit least(greatest(p_limit, 1), 200);
end $$;
revoke all on function public.stale_guest_accounts(int, int) from public, anon, authenticated;
grant execute on function public.stale_guest_accounts(int, int) to service_role;
