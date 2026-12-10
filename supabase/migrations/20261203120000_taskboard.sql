-- Taskboard: projects with members, tasks, comments and file attachments.
--
-- Everything the Data API exposes lives in `public`. Helpers that row level
-- security and triggers need live in `private`, which is not exposed, so they
-- are neither callable through /rpc nor part of the generated types.

create extension if not exists pg_jsonschema with schema extensions;

create schema if not exists private;
grant usage on schema private to authenticated;

-- Types

create type public.task_status as enum (
  'backlog',
  'todo',
  'in_progress',
  'in_review',
  'done'
);
comment on type public.task_status is 'Where a task is on the board.';

create type public.member_role as enum ('owner', 'editor', 'viewer');
comment on type public.member_role is
  'What a member may do: owners manage the project, editors change tasks and viewers only read.';

-- Tables

create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  username text not null unique check (username ~ '^[a-z0-9_]{3,24}$'),
  display_name text,
  avatar_path text,
  created_at timestamptz not null default now()
);
comment on table public.profiles is
  'The public profile of a user, created when the user signs up.';
comment on column public.profiles.avatar_path is
  'Path of the avatar in the avatars bucket.';

create table public.projects (
  id bigint generated always as identity primary key,
  slug text not null unique check (slug ~ '^[a-z0-9-]{3,40}$'),
  name text not null check (length(name) between 1 and 100),
  description text,
  owner_id uuid not null default auth.uid()
    references public.profiles (id) on delete cascade,
  color text not null default 'blue'
    check (color in ('blue', 'green', 'orange', 'purple', 'red')),
  settings jsonb not null default '{}'::jsonb
    check (extensions.jsonb_matches_schema('{
      "type": "object",
      "description": "Board settings of a project.",
      "properties": {
        "wip_limit": {
          "type": "integer",
          "minimum": 1,
          "description": "How many tasks may be in progress at once."
        },
        "default_labels": {
          "type": "array",
          "items": {"type": "string"}
        },
        "notifications": {
          "type": "object",
          "properties": {
            "email": {"type": "boolean"},
            "digest": {"type": ["string", "null"], "enum": ["daily", "weekly", null]}
          },
          "required": ["email"]
        }
      },
      "additionalProperties": false
    }', settings)),
  archived_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
comment on table public.projects is 'A board of tasks shared by its members.';

create table public.project_members (
  project_id bigint not null references public.projects (id) on delete cascade,
  user_id uuid not null references public.profiles (id) on delete cascade,
  role public.member_role not null default 'editor',
  joined_at timestamptz not null default now(),
  primary key (project_id, user_id)
);
comment on table public.project_members is 'Who may see and change a project.';

create table public.tasks (
  id bigint generated always as identity primary key,
  project_id bigint not null references public.projects (id) on delete cascade,
  title text not null check (length(title) between 1 and 200),
  description text,
  status public.task_status not null default 'todo',
  priority smallint not null default 2 check (priority between 0 and 4),
  labels text[] not null default '{}',
  due_on date,
  estimate_hours numeric(6, 2) check (estimate_hours >= 0),
  assignee_id uuid references public.profiles (id) on delete set null,
  created_by uuid not null default auth.uid()
    references public.profiles (id) on delete cascade,
  completed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  search tsvector generated always as (
    setweight(to_tsvector('english', title), 'A')
    || setweight(to_tsvector('english', coalesce(description, '')), 'B')
  ) stored
);
comment on table public.tasks is 'A unit of work on the board of a project.';
comment on column public.tasks.priority is '0 is the most urgent, 4 the least.';
comment on column public.tasks.completed_at is
  'Set when the task moves to done, cleared when it leaves done.';

create index tasks_project_id_status_idx on public.tasks (project_id, status);
create index tasks_assignee_id_idx on public.tasks (assignee_id);
create index tasks_created_by_idx on public.tasks (created_by);
create index tasks_search_idx on public.tasks using gin (search);

create table public.task_comments (
  id bigint generated always as identity primary key,
  task_id bigint not null references public.tasks (id) on delete cascade,
  author_id uuid not null default auth.uid()
    references public.profiles (id) on delete cascade,
  body text not null check (length(body) between 1 and 5000),
  created_at timestamptz not null default now()
);

create index task_comments_task_id_idx on public.task_comments (task_id);
create index task_comments_author_id_idx on public.task_comments (author_id);

create table public.task_attachments (
  id uuid primary key default gen_random_uuid(),
  task_id bigint not null references public.tasks (id) on delete cascade,
  object_path text not null unique,
  file_name text not null,
  content_type text not null,
  size_bytes bigint not null check (size_bytes >= 0),
  uploaded_by uuid not null default auth.uid()
    references public.profiles (id) on delete cascade,
  created_at timestamptz not null default now()
);
comment on column public.task_attachments.object_path is
  'Path of the file in the task-attachments bucket: <project id>/<task id>/<file name>.';

create index task_attachments_task_id_idx on public.task_attachments (task_id);
create index task_attachments_uploaded_by_idx on public.task_attachments (uploaded_by);

-- Access helpers, security definer so that policies can call them without
-- recursing into the policies of the tables they read.

create function private.role_in(project_id bigint)
returns public.member_role
language sql
stable
security definer
set search_path = ''
as $$
  select role
  from public.project_members
  where project_members.project_id = role_in.project_id
    and project_members.user_id = (select auth.uid());
$$;

create function private.is_member(project_id bigint)
returns boolean
language sql
stable
set search_path = ''
as $$
  select private.role_in(project_id) is not null;
$$;

create function private.can_edit(project_id bigint)
returns boolean
language sql
stable
set search_path = ''
as $$
  select coalesce(private.role_in(project_id) in ('owner', 'editor'), false);
$$;

create function private.is_owner(project_id bigint)
returns boolean
language sql
stable
set search_path = ''
as $$
  select coalesce(private.role_in(project_id) = 'owner', false);
$$;

create function private.project_of_task(task_id bigint)
returns bigint
language sql
stable
security definer
set search_path = ''
as $$
  select project_id from public.tasks where id = task_id;
$$;

-- The project id is the first folder of an attachment's path.
create function private.project_of_object(name text)
returns bigint
language sql
immutable
set search_path = ''
as $$
  select case
    when (storage.foldername(name))[1] ~ '^[0-9]{1,18}$'
      then ((storage.foldername(name))[1])::bigint
  end;
$$;

grant execute on all functions in schema private to authenticated;

-- Triggers

create function private.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.profiles (id, username, display_name)
  values (
    new.id,
    coalesce(
      new.raw_user_meta_data ->> 'username',
      'user_' || replace(left(new.id::text, 8), '-', '')
    ),
    new.raw_user_meta_data ->> 'display_name'
  );
  return new;
end;
$$;

create trigger on_auth_user_created
after insert on auth.users
for each row execute function private.handle_new_user();

create function private.set_updated_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

create trigger projects_set_updated_at
before update on public.projects
for each row execute function private.set_updated_at();

create trigger tasks_set_updated_at
before update on public.tasks
for each row execute function private.set_updated_at();

create function private.track_completion()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status = 'done' and (tg_op = 'INSERT' or old.status <> 'done') then
    new.completed_at := now();
  elsif new.status <> 'done' then
    new.completed_at := null;
  end if;
  return new;
end;
$$;

create trigger tasks_track_completion
before insert or update of status on public.tasks
for each row execute function private.track_completion();

create function private.add_owner_as_member()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.project_members (project_id, user_id, role)
  values (new.id, new.owner_id, 'owner');
  return new;
end;
$$;

create trigger projects_add_owner_as_member
after insert on public.projects
for each row execute function private.add_owner_as_member();

-- Row level security

alter table public.profiles enable row level security;
alter table public.projects enable row level security;
alter table public.project_members enable row level security;
alter table public.tasks enable row level security;
alter table public.task_comments enable row level security;
alter table public.task_attachments enable row level security;

create policy "Signed in users see every profile"
on public.profiles for select to authenticated
using (true);

create policy "Users update their own profile"
on public.profiles for update to authenticated
using (id = (select auth.uid()))
with check (id = (select auth.uid()));

-- The owner check lets `insert ... returning` read the new project before the
-- trigger has added the owner as a member.
create policy "Members see their projects"
on public.projects for select to authenticated
using (owner_id = (select auth.uid()) or private.is_member(id));

create policy "Users create projects they own"
on public.projects for insert to authenticated
with check (owner_id = (select auth.uid()));

create policy "Owners update their projects"
on public.projects for update to authenticated
using (private.is_owner(id))
with check (private.is_owner(id));

create policy "Owners delete their projects"
on public.projects for delete to authenticated
using (owner_id = (select auth.uid()));

create policy "Members see the members of their projects"
on public.project_members for select to authenticated
using (private.is_member(project_id));

create policy "Owners add members"
on public.project_members for insert to authenticated
with check (private.is_owner(project_id));

create policy "Owners change roles"
on public.project_members for update to authenticated
using (private.is_owner(project_id))
with check (private.is_owner(project_id));

create policy "Owners remove members and members leave"
on public.project_members for delete to authenticated
using (private.is_owner(project_id) or user_id = (select auth.uid()));

create policy "Members see tasks"
on public.tasks for select to authenticated
using (private.is_member(project_id));

create policy "Editors create tasks"
on public.tasks for insert to authenticated
with check (private.can_edit(project_id) and created_by = (select auth.uid()));

create policy "Editors change tasks"
on public.tasks for update to authenticated
using (private.can_edit(project_id))
with check (private.can_edit(project_id));

create policy "Editors delete tasks"
on public.tasks for delete to authenticated
using (private.can_edit(project_id));

create policy "Members see comments"
on public.task_comments for select to authenticated
using (private.is_member(private.project_of_task(task_id)));

create policy "Members comment"
on public.task_comments for insert to authenticated
with check (
  author_id = (select auth.uid())
  and private.is_member(private.project_of_task(task_id))
);

create policy "Authors delete their comments"
on public.task_comments for delete to authenticated
using (author_id = (select auth.uid()));

create policy "Members see attachments"
on public.task_attachments for select to authenticated
using (private.is_member(private.project_of_task(task_id)));

create policy "Editors attach files"
on public.task_attachments for insert to authenticated
with check (
  uploaded_by = (select auth.uid())
  and private.can_edit(private.project_of_task(task_id))
);

create policy "Editors remove attachments"
on public.task_attachments for delete to authenticated
using (private.can_edit(private.project_of_task(task_id)));

-- Storage

insert into storage.buckets (id, name, public, file_size_limit)
values ('task-attachments', 'task-attachments', false, 10485760);

create policy "Members read attachments"
on storage.objects for select to authenticated
using (
  bucket_id = 'task-attachments'
  and private.is_member(private.project_of_object(name))
);

create policy "Editors upload attachments"
on storage.objects for insert to authenticated
with check (
  bucket_id = 'task-attachments'
  and private.can_edit(private.project_of_object(name))
);

create policy "Editors replace attachments"
on storage.objects for update to authenticated
using (
  bucket_id = 'task-attachments'
  and private.can_edit(private.project_of_object(name))
);

create policy "Editors delete attachments"
on storage.objects for delete to authenticated
using (
  bucket_id = 'task-attachments'
  and private.can_edit(private.project_of_object(name))
);

-- Views

create view public.project_overview
with (security_invoker = true)
as
select
  projects.id,
  projects.slug,
  projects.name,
  projects.color,
  projects.archived_at,
  count(tasks.id) as task_count,
  count(tasks.id) filter (where tasks.status <> 'done') as open_count,
  count(tasks.id) filter (where tasks.status = 'done') as done_count,
  count(tasks.id) filter (
    where tasks.status <> 'done' and tasks.due_on < current_date
  ) as overdue_count,
  coalesce(
    sum(tasks.estimate_hours) filter (where tasks.status <> 'done'),
    0
  ) as remaining_hours,
  max(tasks.updated_at) as last_activity_at
from public.projects
left join public.tasks on tasks.project_id = projects.id
group by projects.id;
comment on view public.project_overview is
  'Progress of every project the user is a member of.';

-- Functions exposed through /rpc

-- A computed field: selected like a column of tasks.
create function public.is_overdue(public.tasks)
returns boolean
language sql
stable
set search_path = ''
as $$
  select $1.status <> 'done' and $1.due_on < current_date;
$$;

-- A computed relationship: embedded like a table from projects.
create function public.open_tasks(public.projects)
returns setof public.tasks
language sql
stable
set search_path = ''
as $$
  select * from public.tasks
  where project_id = $1.id and status <> 'done';
$$;

create function public.search_tasks(query text, project_id bigint default null)
returns setof public.tasks
language sql
stable
set search_path = ''
as $$
  select tasks.*
  from public.tasks
  where tasks.search @@ websearch_to_tsquery('english', query)
    and (search_tasks.project_id is null or tasks.project_id = search_tasks.project_id)
  order by ts_rank(tasks.search, websearch_to_tsquery('english', query)) desc;
$$;
comment on function public.search_tasks is
  'Full text search over the titles and descriptions of the visible tasks.';

create function public.my_tasks(include_done boolean default false)
returns setof public.tasks
language sql
stable
set search_path = ''
as $$
  select * from public.tasks
  where assignee_id = (select auth.uid())
    and (include_done or status <> 'done')
  order by due_on nulls last, priority;
$$;

create function public.status_counts(project_id bigint)
returns table (status public.task_status, task_count bigint, estimate_hours numeric)
language sql
stable
set search_path = ''
as $$
  select tasks.status, count(*), coalesce(sum(tasks.estimate_hours), 0)
  from public.tasks
  where tasks.project_id = status_counts.project_id
  group by tasks.status
  order by tasks.status;
$$;

create function public.invite_member(
  project_id bigint,
  username text,
  role public.member_role default 'editor'
)
returns public.project_members
language plpgsql
set search_path = ''
as $$
declare
  invited public.project_members;
begin
  insert into public.project_members (project_id, user_id, role)
  select invite_member.project_id, profiles.id, invite_member.role
  from public.profiles
  where profiles.username = invite_member.username
  returning * into invited;
  if not found then
    raise exception 'No user is named %', username using errcode = 'P0002';
  end if;
  return invited;
end;
$$;

-- Realtime

alter publication supabase_realtime add table public.tasks, public.task_comments;
