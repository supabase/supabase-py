-- The auth tests read the last SMS one-time password of a user from its app
-- metadata through the admin API, since the local stack sends no SMS.
create schema auth_hooks;
grant usage on schema auth_hooks to supabase_auth_admin;

create function auth_hooks.send_sms(event jsonb) returns jsonb
language plpgsql
as $$
begin
  update auth.users
  set raw_app_meta_data = coalesce(raw_app_meta_data, '{}'::jsonb)
    || jsonb_build_object('test_sms_otp', event -> 'sms' ->> 'otp')
  where id = (event -> 'user' ->> 'id')::uuid;
  return '{}'::jsonb;
end;
$$;

revoke execute on function auth_hooks.send_sms from public;
grant execute on function auth_hooks.send_sms to supabase_auth_admin;
