-- Time tracking for the taskboard, in a `tracking` schema of its own.
--
-- The schema is exposed through the Data API next to `public`, so its tables
-- get generated types with a `Tracking` prefix.

create schema tracking;
grant usage on schema tracking to authenticated;

create table tracking.time_entries (
  id bigint generated always as identity primary key,
  task_id bigint not null references public.tasks (id) on delete cascade,
  user_id uuid not null default auth.uid()
    references public.profiles (id) on delete cascade,
  minutes integer not null check (minutes between 1 and 1440),
  note text,
  logged_on date not null default current_date
);
comment on table tracking.time_entries is 'Time a user spent on a task.';

create index time_entries_task_id_idx on tracking.time_entries (task_id);
create index time_entries_user_id_idx on tracking.time_entries (user_id);

grant select, insert, delete on tracking.time_entries to authenticated;

alter table tracking.time_entries enable row level security;

create policy "Users see their own time"
on tracking.time_entries for select to authenticated
using (user_id = (select auth.uid()));

create policy "Members log time on the tasks of their projects"
on tracking.time_entries for insert to authenticated
with check (
  user_id = (select auth.uid())
  and private.is_member(private.project_of_task(task_id))
);

create policy "Users delete their own time"
on tracking.time_entries for delete to authenticated
using (user_id = (select auth.uid()));
