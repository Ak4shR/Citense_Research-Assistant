-- Fix: the per-account upload limit counted storage.objects inside a storage.objects policy, which Postgres rejects
-- as infinite recursion, so every upload failed. The count now comes from a security-definer function that only
-- ever counts the caller's own folder.

create or replace function private.my_paper_file_count() returns bigint
language sql stable security definer set search_path = '' as $$
  select count(*) from storage.objects o
   where o.bucket_id = 'papers'
     and (storage.foldername(o.name))[1] = (select auth.uid())::text
$$;
revoke all on function private.my_paper_file_count() from public, anon, authenticated;
grant usage on schema private to authenticated;  -- the schema's tables stay revoked; only this function is granted
grant execute on function private.my_paper_file_count() to authenticated;

drop policy if exists "papers bucket: upload own" on storage.objects;
create policy "papers bucket: upload own" on storage.objects for insert to authenticated
  with check (bucket_id = 'papers'
              and (storage.foldername(name))[1] = (select auth.uid())::text
              and private.my_paper_file_count() < 200);
