-- Readlist: a personal reading list, for the readlist example.
--
-- It lives in its own schema, `readlist`, so the generated types of the
-- taskboard, which cover `public`, stay as they are. Row level security keeps
-- every list private to its owner.

create schema readlist;
grant usage on schema readlist to authenticated;

create type readlist.item_status as enum ('unread', 'reading', 'done', 'abandoned');
comment on type readlist.item_status is 'How far the owner got with an item.';

create table readlist.items (
  id bigint generated always as identity primary key,
  owner_id uuid not null default auth.uid()
    references auth.users (id) on delete cascade,
  url text not null check (url ~ '^https?://'),
  title text not null check (length(title) between 1 and 300),
  note text,
  status readlist.item_status not null default 'unread',
  rating smallint check (rating between 1 and 5),
  tags text[] not null default '{}',
  added_at timestamptz not null default now(),
  finished_at timestamptz,
  unique (owner_id, url)
);
comment on table readlist.items is 'An article, paper or book on the reading list of its owner.';
comment on column readlist.items.rating is 'From 1 to 5, given when the item is done.';
comment on column readlist.items.finished_at is 'When the item was marked done, set by a trigger.';

create index items_owner_status_idx on readlist.items (owner_id, status);
create index items_tags_idx on readlist.items using gin (tags);

-- Stamp finished_at when an item becomes done, and clear it when it stops being done.
create function readlist.stamp_finished_at()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if new.status = 'done' and old.status is distinct from 'done' then
    new.finished_at := now();
  elsif new.status <> 'done' then
    new.finished_at := null;
  end if;
  return new;
end;
$$;

create trigger items_stamp_finished_at
  before insert or update of status on readlist.items
  for each row execute function readlist.stamp_finished_at();

alter table readlist.items enable row level security;

create policy "Owners read their items" on readlist.items
  for select to authenticated using ((select auth.uid()) = owner_id);
create policy "Owners add items" on readlist.items
  for insert to authenticated with check ((select auth.uid()) = owner_id);
create policy "Owners change their items" on readlist.items
  for update to authenticated
  using ((select auth.uid()) = owner_id)
  with check ((select auth.uid()) = owner_id);
create policy "Owners remove their items" on readlist.items
  for delete to authenticated using ((select auth.uid()) = owner_id);

grant select, insert, delete on readlist.items to authenticated;
grant update (url, title, note, status, rating, tags) on readlist.items to authenticated;

-- How many items the user has in each status.
create view readlist.status_counts
with (security_invoker = true)
as
select status, count(*) as item_count
from readlist.items
group by status;
comment on view readlist.status_counts is 'How many items the user has in each status.';

grant select on readlist.status_counts to authenticated;

-- How many items carry each tag, the most used first.
create function readlist.tag_counts()
returns table (tag text, item_count bigint)
language sql
stable
security invoker
set search_path = ''
as $$
  select tag, count(*) as item_count
  from readlist.items, unnest(tags) as tag
  group by tag
  order by item_count desc, tag;
$$;
comment on function readlist.tag_counts is 'How many items carry each tag, the most used first.';

revoke execute on function readlist.tag_counts from public, anon;
grant execute on function readlist.tag_counts to authenticated;
