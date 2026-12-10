-- The objects of the postgrest tests live in their own schema, so they stay out
-- of the types the examples generate from `public`.
create schema postgrest_tests;
grant usage on schema postgrest_tests to anon, authenticated, service_role;

CREATE TABLE postgrest_tests.countries (
    id int8 PRIMARY KEY,
    iso CHAR (2) NOT NULL,
    country_name VARCHAR (80) NOT NULL,
    nicename VARCHAR (80) NOT NULL,
    iso3 CHAR (3) DEFAULT NULL,
    numcode SMALLINT DEFAULT NULL,
    phonecode INT NOT NULL
);

INSERT INTO postgrest_tests.countries (id, iso, country_name, nicename, iso3, numcode, phonecode) VALUES
    (1, 'AF', 'AFGHANISTAN', 'Afghanistan', 'AFG', 4, 93),
    (2, 'AL', 'ALBANIA', 'Albania', 'ALB', 8, 355),
    (3, 'DZ', 'ALGERIA', 'Algeria', 'DZA', 12, 213),
    (4, 'AQ', 'ANTARCTICA', 'Antarctica', NULL, NULL, 0),
    (5, 'CR', 'COSTA RICA', 'Costa Rica', 'CRI', 188, 506),
    (6, 'ES', 'SPAIN', 'Spain', 'ESP', 724, 34),
    (7, 'TH', 'THAILAND', 'Thailand', 'THA', 764, 66),
    (8, 'TG', 'TOGO', 'Togo', 'TGO', 768, 228),
    (9, 'TT', 'TRINIDAD AND TOBAGO', 'Trinidad and Tobago', 'TTO', 780, 1868),
    (10, 'GB', 'UNITED KINGDOM', 'United Kingdom', 'GBR', 826, 44),
    (11, 'US', 'UNITED STATES', 'United States', 'USA', 840, 1),
    (12, 'ZW', 'ZIMBABWE', 'Zimbabwe', 'ZWE', 716, 263);

create table postgrest_tests.cities (
    id int8 primary key,
    country_id int8 not null references postgrest_tests.countries,
    name text
);

insert into postgrest_tests.cities (id, name, country_id) values
    (1, 'London', 10),
    (2, 'Manchester', 10),
    (3, 'Liverpool', 10),
    (4, 'Bristol', 10),
    (5, 'Miami', 11),
    (6, 'Huston', 11),
    (7, 'Atlanta', 11);

create table postgrest_tests.users (
    id int8 primary key,
    name text,
    address jsonb
);

insert into postgrest_tests.users (id, name, address) values
    (1, 'Michael', '{ "postcode": 90210, "street": "Melrose Place" }'),
    (2, 'Jane', '{}');

create table postgrest_tests.reservations (
    id int8 primary key,
    room_name text,
    during tsrange
);

insert into postgrest_tests.reservations (id, room_name, during) values
    (1, 'Emerald', '[2000-01-01 13:00, 2000-01-01 15:00)'),
    (2, 'Topaz', '[2000-01-02 09:00, 2000-01-02 10:00)');


create table postgrest_tests.issues (
    id int8 primary key,
    title text,
    tags text[]
);

insert into postgrest_tests.issues (id, title, tags) values
    (1, 'Cache invalidation is not working', array['is:open', 'severity:high', 'priority:low']),
    (2, 'Use better names', array['is:open', 'severity:low', 'priority:medium']),
    (3, 'Add missing postgrest filters', array['is:open', 'severity:low', 'priority:high']),
    (4, 'Add alias to filters', array['is:closed', 'severity:low', 'priority:medium']);

create or replace function postgrest_tests.list_stored_countries()
    returns setof postgrest_tests.countries
    language sql
as $function$
    select * from postgrest_tests.countries;
$function$;

create or replace function postgrest_tests.search_countries_by_name(search_name text)
    returns setof postgrest_tests.countries
    language sql
as $function$
    select * from postgrest_tests.countries where nicename ilike '%' || search_name || '%';
$function$;

create or replace function postgrest_tests.count_stored_countries()
    returns bigint
    language sql
as $function$
    select count(*) from postgrest_tests.countries;
$function$;

create or replace function postgrest_tests.country_iso(search_name text)
    returns text
    language sql
as $function$
    select iso from postgrest_tests.countries where nicename = search_name;
$function$;

create or replace function postgrest_tests.stored_country(search_name text)
    returns postgrest_tests.countries
    language sql
as $function$
    select * from postgrest_tests.countries where nicename = search_name;
$function$;

create table
  postgrest_tests.orchestral_sections (id int8 primary key, name text);
create table
  postgrest_tests.instruments (
    id int8 primary key,
    section_id int8 not null references postgrest_tests.orchestral_sections,
    name text
  );

insert into
  postgrest_tests.orchestral_sections (id, name)
values
  (1, 'strings'),
  (2, 'woodwinds');
insert into
  postgrest_tests.instruments (id, section_id, name)
values
  (1, 1, 'harp'),
  (2, 1, 'violin');

grant select, insert, update, delete on all tables in schema postgrest_tests to anon;
grant execute on all functions in schema postgrest_tests to anon;

alter role authenticator set pgrst.db_plan_enabled = 'true';
