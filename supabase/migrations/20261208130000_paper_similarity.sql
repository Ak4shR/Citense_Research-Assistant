-- Topic similarity between papers (cosine of their mean chunk embeddings), for the comparison dashboard.
-- SECURITY INVOKER: row-level security limits it to papers the caller can read.
create or replace function public.paper_similarity(paper_ids uuid[])
returns table (a uuid, b uuid, similarity float)
language sql stable security invoker set search_path = public, extensions
as $$
  with cent as (
    select c.paper_id, avg(c.embedding) as v
    from public.chunks c
    where c.paper_id = any(paper_ids) and c.embedding is not null
    group by c.paper_id
  )
  select x.paper_id, y.paper_id, (1 - (x.v <=> y.v))::float
  from cent x cross join cent y;
$$;
grant execute on function public.paper_similarity(uuid[]) to anon, authenticated;
