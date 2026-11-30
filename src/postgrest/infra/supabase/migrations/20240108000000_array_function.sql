-- A function that returns a single array, which PostgREST counts as one row.

create function public.book_page_counts()
    returns int4[]
    language sql
    stable
as $function$
    select array[10, 20];
$function$;

grant execute on function public.book_page_counts() to anon;
