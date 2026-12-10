-- A function that returns a single array, which PostgREST counts as one row.

create function postgrest_tests.book_page_counts()
    returns int4[]
    language sql
    stable
as $function$
    select array[10, 20];
$function$;

grant execute on function postgrest_tests.book_page_counts() to anon;
