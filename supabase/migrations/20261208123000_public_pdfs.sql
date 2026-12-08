-- PDFs of the public demo library live under "public/" in the papers bucket and are readable by everyone
-- (signed URLs still expire). Only the server (service role) can write there.
create policy "papers bucket: read public" on storage.objects for select to anon, authenticated
  using (bucket_id = 'papers' and (storage.foldername(name))[1] = 'public');
