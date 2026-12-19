-- Checkpoints contain evidence. Only the worker can read or advance them.
create table public.work_items (
  id text primary key,
  owner uuid not null references auth.users(id) on delete cascade,
  papers uuid[] not null,
  lease uuid not null,
  until_at bigint not null,
  created_at timestamptz not null default now(),
  state jsonb not null check (octet_length(state::text) <= 2000000)
);
create index work_owner on public.work_items(owner);
create index work_created on public.work_items(created_at);
create index work_papers on public.work_items using gin(papers);
create table public.job_tokens (
  reserved timestamptz not null default clock_timestamp(),
  amount integer not null check (amount between 1 and 8000)
);
alter table public.work_items enable row level security;
alter table public.job_tokens enable row level security;
revoke all on public.work_items, public.job_tokens from public, anon, authenticated;
grant select, insert, update, delete on public.work_items, public.job_tokens to service_role;

create function public.reserve_job_tokens(n integer) returns boolean
language plpgsql set search_path = '' as $$
begin
  if n is null or n not between 1 and 8000 then return false; end if;
  perform pg_advisory_xact_lock(87343223);
  delete from public.job_tokens where reserved <= clock_timestamp() - interval '60 seconds';
  if (select coalesce(sum(amount),0) from public.job_tokens) + n > 8000 then return false; end if;
  insert into public.job_tokens(amount) values(n);
  return true;
end $$;
revoke all on function public.reserve_job_tokens(integer) from public, anon, authenticated;
grant execute on function public.reserve_job_tokens(integer) to service_role;

create function public.prune_work() returns trigger language plpgsql
security definer set search_path = '' as $$
begin
  if tg_op = 'DELETE' then
    delete from public.work_items where papers @> array[old.id];
    return old;
  end if;
  delete from public.work_items where created_at < now() - interval '1 day';
  return new;
end $$;
revoke all on function public.prune_work() from public, anon, authenticated;
create trigger forget_paper after delete on public.papers for each row execute function public.prune_work();
create trigger expire_work before insert on public.work_items for each row execute function public.prune_work();
