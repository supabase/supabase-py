-- Jobqueue: a job queue that a traced background worker drains, for the
-- jobworker example.
--
-- Only the worker, with the secret key, reaches the queue. Each job records
-- the trace id of the request that claimed it and of the one that finished
-- it, read from the W3C `traceparent` header that PostgREST passes in
-- `request.headers`. So a row in the database leads to its trace.

create schema jobqueue;
grant usage on schema jobqueue to service_role;

create schema if not exists private;

-- The trace id of the `traceparent` header of the current request, or null.
create function private.request_trace_id()
returns text
language sql
stable
set search_path = ''
as $$
  select substring(
    nullif(current_setting('request.headers', true), '')::json ->> 'traceparent'
    from '^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$'
  );
$$;
revoke execute on function private.request_trace_id from public, anon, authenticated;
grant usage on schema private to service_role;
grant execute on function private.request_trace_id to service_role;

create type jobqueue.job_status as enum ('queued', 'running', 'done', 'failed');
comment on type jobqueue.job_status is 'Where a job is in the queue.';

create table jobqueue.jobs (
  id bigint generated always as identity primary key,
  input_path text not null,
  status jobqueue.job_status not null default 'queued',
  attempts integer not null default 0,
  word_count integer,
  output_path text,
  error text,
  claim_trace_id text,
  finish_trace_id text,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);
comment on table jobqueue.jobs is 'A text file in the job-inputs bucket whose words the worker counts.';
comment on column jobqueue.jobs.input_path is 'Path of the input in the job-inputs bucket.';
comment on column jobqueue.jobs.output_path is 'Path of the result in the job-outputs bucket.';
comment on column jobqueue.jobs.claim_trace_id is 'Trace id of the request that claimed the job.';
comment on column jobqueue.jobs.finish_trace_id is 'Trace id of the request that finished the job.';

create index jobs_queued_idx on jobqueue.jobs (id) where status = 'queued';

-- Stamp finished_at and finish_trace_id when a job ends.
create function private.stamp_finished_job()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status in ('done', 'failed') and old.status is distinct from new.status then
    new.finished_at := now();
    new.finish_trace_id := private.request_trace_id();
  end if;
  return new;
end;
$$;

create trigger jobs_stamp_finished
  before update of status on jobqueue.jobs
  for each row execute function private.stamp_finished_job();

-- No policies: only the secret key, which bypasses row level security, reaches the queue.
alter table jobqueue.jobs enable row level security;
grant select, insert, update, delete on jobqueue.jobs to service_role;

-- Claim the oldest queued job, or none. Workers that claim at once each get a
-- different job, since a locked row is skipped.
create function jobqueue.claim_job()
returns setof jobqueue.jobs
language sql
volatile
set search_path = ''
as $$
  update jobqueue.jobs
  set status = 'running',
    attempts = attempts + 1,
    claim_trace_id = private.request_trace_id()
  where id = (
    select id
    from jobqueue.jobs
    where status = 'queued'
    order by id
    limit 1
    for update skip locked
  )
  returning *;
$$;
comment on function jobqueue.claim_job is 'Claim the oldest queued job, or none.';

revoke execute on function jobqueue.claim_job from public, anon, authenticated;
grant execute on function jobqueue.claim_job to service_role;

insert into storage.buckets (id, name, public)
values ('job-inputs', 'job-inputs', false), ('job-outputs', 'job-outputs', false);
