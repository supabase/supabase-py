-- Presence on the taskboard: members of a project join its private realtime
-- channel, `project:<id>`, and share who is viewing the board.

-- The project of a `project:<id>` topic, or null for any other topic.
create function private.project_of_topic(topic text)
returns bigint
language sql
immutable
set search_path = ''
as $$
  select substring(topic from '^project:([0-9]+)$')::bigint;
$$;
grant execute on function private.project_of_topic to authenticated;

create policy "Members join the channels of their projects"
on realtime.messages for select to authenticated
using (private.is_member(private.project_of_topic((select realtime.topic()))));

create policy "Members share their presence on their projects"
on realtime.messages for insert to authenticated
with check (
  extension = 'presence'
  and private.is_member(private.project_of_topic((select realtime.topic())))
);

-- The realtime tests let every signed in user on every channel. Leave the
-- taskboard channels to the policies above.
alter policy "authenticated can receive broadcast" on realtime.messages
using (private.project_of_topic((select realtime.topic())) is null);
