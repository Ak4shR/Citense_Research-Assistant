-- No user, content or request identifiers. At most 100 reservations per model per rolling day.
create table public.groq_capacity (
  model text not null check (model in ('20b','120b')),
  reserved timestamptz not null default clock_timestamp(),
  amount integer not null check (amount between 1 and 8000)
);
alter table public.groq_capacity enable row level security;
revoke all on public.groq_capacity from public, anon, authenticated;
grant select, insert, delete on public.groq_capacity to service_role;

create function public.reserve_groq_call(bucket text, n integer) returns boolean
language plpgsql security invoker set search_path = '' as $$
declare
  t timestamptz;
  recent integer;
  tokens integer;
  daily integer;
  total integer;
begin
  if bucket is null or bucket not in ('20b','120b') or n is null or n not between 1 and 8000 then
    return false;
  end if;
  perform pg_advisory_xact_lock(87343224);
  t := clock_timestamp();
  delete from public.groq_capacity where reserved <= t - interval '24 hours';
  select count(*) filter (where reserved > t - interval '60 seconds'),
         coalesce(sum(amount) filter (where reserved > t - interval '60 seconds'),0),
         count(*), coalesce(sum(amount),0)
    into recent,tokens,daily,total from public.groq_capacity where model = bucket;
  if recent >= 10 or tokens + n > 8000 or daily >= 100 or total + n > 200000 then
    return false;
  end if;
  insert into public.groq_capacity(model, reserved, amount) values(bucket, t, n);
  return true;
end $$;
revoke all on function public.reserve_groq_call(text, integer) from public, anon, authenticated;
grant execute on function public.reserve_groq_call(text, integer) to service_role;
