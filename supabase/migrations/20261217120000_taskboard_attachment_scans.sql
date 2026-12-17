-- Attachment scans for the taskboard: a queue in a `worker` schema of its own
-- that a background worker, traced with OpenTelemetry, drains.
--
-- Every new attachment queues a scan. Only the worker, with the secret key,
-- reaches the queue. A claim is a lease: a scan still running 10 minutes after
-- its claim, because its worker died, is claimed again. Each scan records the trace id of the request that claimed
-- it and of the one that finished it, read from the W3C `traceparent` header
-- that PostgREST passes in `request.headers`. So a row leads to its trace.

create schema worker;
grant usage on schema worker to service_role;
grant usage on schema private to service_role;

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
grant execute on function private.request_trace_id to service_role;

create type worker.scan_status as enum ('queued', 'running', 'done', 'failed');
comment on type worker.scan_status is 'Where a scan is in the queue.';

create table worker.scans (
  id bigint generated always as identity primary key,
  attachment_id uuid not null unique
    references public.task_attachments (id) on delete cascade,
  status worker.scan_status not null default 'queued',
  attempts integer not null default 0,
  sha256 text,
  error text,
  claim_trace_id text,
  finish_trace_id text,
  claimed_at timestamptz,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);
comment on table worker.scans is 'A check of the file of an attachment against its recorded size.';
comment on column worker.scans.sha256 is 'Checksum of the file, once the scan is done.';
comment on column worker.scans.attempts is 'Claims so far. A worker finishes the scan only while it still holds the latest claim.';
comment on column worker.scans.claim_trace_id is 'Trace id of the request that claimed the scan.';
comment on column worker.scans.finish_trace_id is 'Trace id of the request that finished the scan.';

create index scans_open_idx on worker.scans (id) where status in ('queued', 'running');

-- No policies: only the secret key, which bypasses row level security, reaches the queue.
alter table worker.scans enable row level security;
grant select, insert, update, delete on worker.scans to service_role;

-- The worker reads the file of an attachment with the secret key, so the path
-- must lie in the folder of the task's project, which the storage policies check
-- for the user.
drop policy "Editors attach files" on public.task_attachments;
create policy "Editors attach files of their projects"
on public.task_attachments for insert to authenticated
with check (
  uploaded_by = (select auth.uid())
  and private.can_edit(private.project_of_task(task_id))
  and private.project_of_object(object_path) = private.project_of_task(task_id)
);

-- Queue a scan for every new attachment. Security definer, since the users who
-- attach files cannot reach the queue.
create function private.queue_attachment_scan()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into worker.scans (attachment_id) values (new.id);
  return new;
end;
$$;

create trigger task_attachments_queue_scan
  after insert on public.task_attachments
  for each row execute function private.queue_attachment_scan();

-- Stamp finished_at and finish_trace_id when a scan ends.
create function private.stamp_finished_scan()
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

create trigger scans_stamp_finished
  before update of status on worker.scans
  for each row execute function private.stamp_finished_scan();

-- Claim the oldest queued scan or expired claim, or none. Workers that claim at
-- once each get a different scan, since a locked row is skipped.
create function worker.claim_scan()
returns setof worker.scans
language sql
volatile
set search_path = ''
as $$
  update worker.scans
  set status = 'running',
    attempts = attempts + 1,
    claimed_at = now(),
    claim_trace_id = private.request_trace_id()
  where id = (
    select id
    from worker.scans
    where status = 'queued'
      or (status = 'running' and claimed_at < now() - interval '10 minutes')
    order by id
    limit 1
    for update skip locked
  )
  returning *;
$$;
comment on function worker.claim_scan is 'Claim the oldest queued scan or expired claim, or none.';

revoke execute on function worker.claim_scan from public, anon, authenticated;
grant execute on function worker.claim_scan to service_role;
