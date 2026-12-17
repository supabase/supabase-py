-- Tables whose columns are named like options of a PostgREST request, so
-- the filter tests can check those columns are filtered rather than read
-- as pagination or ordering.

create table postgrest_tests.plans (
    id int8 primary key,
    "limit" int4 not null,
    "offset" int4 not null
);

insert into postgrest_tests.plans (id, "limit", "offset") values
    (1, 100, 0),
    (2, 500, 10),
    (3, 1000, 20);

create table postgrest_tests.plan_features (
    id int8 primary key,
    plan_id int8 not null references postgrest_tests.plans (id),
    "order" int4 not null
);

insert into postgrest_tests.plan_features (id, plan_id, "order") values
    (1, 1, 1),
    (2, 1, 2);

grant select, update on postgrest_tests.plans to anon;
grant select on postgrest_tests.plan_features to anon;
