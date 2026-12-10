-- A task can be blocked, with the reason why, and is never "maybe" overdue.

alter type public.task_status add value 'blocked' after 'in_progress';

alter table public.tasks add column blocked_reason text;
comment on column public.tasks.blocked_reason is 'Why the task cannot move on.';

-- A task without a due date is not overdue.
create or replace function public.is_overdue(public.tasks)
returns boolean
language sql
stable
set search_path = ''
as $$
  select $1.status <> 'done' and coalesce($1.due_on < current_date, false);
$$;

-- A body the database parses lets the generator tell which columns cannot be
-- NULL.
create or replace function public.status_counts(project_id bigint)
returns table (status public.task_status, task_count bigint, estimate_hours numeric)
language sql
stable
set search_path = ''
begin atomic
  select tasks.status, count(*), coalesce(sum(tasks.estimate_hours), 0)
  from public.tasks
  where tasks.project_id = status_counts.project_id
  group by tasks.status
  order by tasks.status;
end;
