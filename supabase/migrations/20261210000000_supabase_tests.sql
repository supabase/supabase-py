-- The objects of the supabase package tests live in their own schema, so they
-- stay out of the types the examples generate from `public`.
create schema supabase_tests;
grant usage on schema supabase_tests to anon, authenticated, service_role;

create function supabase_tests.request_context() returns jsonb
language sql stable
as $$
  select jsonb_build_object(
    'role', current_setting('request.jwt.claims', true)::jsonb ->> 'role',
    'sub', current_setting('request.jwt.claims', true)::jsonb ->> 'sub',
    'authorization', current_setting('request.headers', true)::jsonb ->> 'authorization',
    'traceparent', current_setting('request.headers', true)::jsonb ->> 'traceparent'
  )
$$;

grant execute on function supabase_tests.request_context() to anon, authenticated;

insert into storage.buckets (id, name, public)
values ('supabase-tests', 'supabase-tests', false);

create policy "supabase tests: authenticated write" on storage.objects
for insert to authenticated
with check (bucket_id = 'supabase-tests');

create policy "supabase tests: authenticated read" on storage.objects
for select to authenticated
using (bucket_id = 'supabase-tests');
