from datetime import UTC, date, datetime
from typing import Annotated, NotRequired, TypedDict
from uuid import UUID, uuid4

import pytest
from pydantic import Field

from postgrest import AsyncPostgrestClient, CountMethod, Range
from postgrest.exceptions import PostgrestAPIError


async def test_multivalued_param_httpx(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .lte("numcode", 8)
        .gte("numcode", 4)
        .count(CountMethod.EXACT)
        .execute()
    )

    assert res.count == 2
    assert res.data == [
        {"country_name": "AFGHANISTAN", "iso": "AF"},
        {"country_name": "ALBANIA", "iso": "AL"},
    ]


async def test_multivalued_param(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .lte("numcode", 8)
        .gte("numcode", 4)
        .count(CountMethod.EXACT)
        .execute()
    )

    assert res.count == 2
    assert res.data == [
        {"country_name": "AFGHANISTAN", "iso": "AF"},
        {"country_name": "ALBANIA", "iso": "AL"},
    ]


async def test_match(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .match({"numcode": 8, "nicename": "Albania"})
        .single()
        .execute()
    )

    assert res.data == {"country_name": "ALBANIA", "iso": "AL"}


async def test_match_maybe_single(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .match({"numcode": 8, "nicename": "Albania"})
        .maybe_single()
        .execute()
    )
    assert res
    assert res.data == {"country_name": "ALBANIA", "iso": "AL"}


async def test_no_match_maybe_single(postgrest_client: AsyncPostgrestClient) -> None:
    res = (
        await postgrest_client.from_("countries")
        .select("country_name, iso")
        .match({"numcode": 100, "nicename": "Wonderland"})
        .maybe_single()
        .execute()
    )

    assert res is None


async def test_maybe_single_multiple_rows(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    with pytest.raises(PostgrestAPIError) as exc_info:
        await (
            postgrest_client.from_("countries")
            .select("country_name, iso")
            .lte("numcode", 8)
            .gte("numcode", 4)
            .maybe_single()
            .execute()
        )

    assert exc_info.value.code == "PGRST116"
    assert exc_info.value.message == "Cannot coerce the result to a single JSON object"


async def test_head_query_error(postgrest_client: AsyncPostgrestClient) -> None:
    with pytest.raises(PostgrestAPIError) as exc_info:
        await (
            postgrest_client.from_("countries")
            .select("*")
            .eq("ref.othercol", 123)
            .count(CountMethod.EXACT)
            .head()
            .execute()
        )

    error = exc_info.value
    assert error.code == "PGRST108"
    assert error.message == "Bad Request"
    assert error.hint is None
    assert error.details is None
    assert error.status_code == 400


async def test_equals(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .eq("nicename", "Albania")
        .single()
        .execute()
    )

    assert res.data == {"country_name": "ALBANIA", "iso": "AL"}


async def test_not_equal(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("users")
        .select("id, name")
        .neq("name", "Jane")
        .single()
        .execute()
    )

    assert res.data == {"id": 1, "name": "Michael"}


async def test_greater_than(postgrest_client: AsyncPostgrestClient) -> None:
    res = (
        await postgrest_client.from_("users")
        .select("id, name")
        .gt("id", 1)
        .single()
        .execute()
    )

    assert res.data == {"id": 2, "name": "Jane"}


async def test_greater_than_or_equals_to(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = (
        await postgrest_client.from_("users").select("id, name").gte("id", 1).execute()
    )

    assert res.data == [{"id": 1, "name": "Michael"}, {"id": 2, "name": "Jane"}]


async def test_contains_dictionary(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("users")
        .select("name")
        .contains("address", {"postcode": 90210})
        .single()
        .execute()
    )

    assert res.data == {"name": "Michael"}


async def test_contains_any_item(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("issues")
        .select("title")
        .contains("tags", ["is:open", "priority:low"])
        .execute()
    )

    assert res.data == [{"title": "Cache invalidation is not working"}]


async def test_contains_on_range(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .contains("during", "[2000-01-01 13:00, 2000-01-01 13:30)")
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_contained_by_mixed_items(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .contained_by("during", "[2000-01-01 00:00, 2000-01-01 23:59)")
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_range_greater_than(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_gt(
            "during",
            Range(
                datetime(2000, 1, 2, 8, tzinfo=UTC), datetime(2000, 1, 2, 9, tzinfo=UTC)
            ),
        )
        .execute()
    )

    assert res.data == [{"id": 2, "room_name": "Topaz"}]


async def test_range_greater_than_or_equal_to(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_gte(
            "during",
            Range(
                datetime(2000, 1, 2, 8, 30, tzinfo=UTC),
                datetime(2000, 1, 2, 9, 30, tzinfo=UTC),
            ),
        )
        .execute()
    )

    assert res.data == [{"id": 2, "room_name": "Topaz"}]


async def test_range_less_than(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_lt(
            "during",
            Range(
                datetime(2000, 1, 1, 15, tzinfo=UTC),
                datetime(2000, 1, 2, 16, tzinfo=UTC),
            ),
        )
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_range_less_than_or_equal_to(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_lte(
            "during",
            Range(
                datetime(2000, 1, 1, 14, tzinfo=UTC),
                datetime(2000, 1, 1, 16, tzinfo=UTC),
            ),
        )
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_range_adjacent(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_adjacent(
            "during",
            Range(
                datetime(2000, 1, 1, 12, tzinfo=UTC),
                datetime(2000, 1, 1, 13, tzinfo=UTC),
            ),
        )
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_range_adjacent_with_an_included_upper_bound(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_adjacent(
            "during",
            Range(
                datetime(2000, 1, 1, 12, tzinfo=UTC),
                datetime(2000, 1, 1, 13, tzinfo=UTC),
                "[]",
            ),
        )
        .execute()
    )

    assert res.data == []


async def test_range_adjacent_with_a_range_literal(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("id, room_name")
        .range_adjacent("during", "[2000-01-01 15:00,)")
        .execute()
    )

    assert res.data == [{"id": 1, "room_name": "Emerald"}]


async def test_overlaps(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("issues")
        .select("title")
        .overlaps("tags", ["is:closed", "severity:high"])
        .execute()
    )

    assert res.data == [
        {"title": "Cache invalidation is not working"},
        {"title": "Add alias to filters"},
    ]


async def test_overlaps_with_timestamp_range(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("reservations")
        .select("room_name")
        .overlaps("during", "[2000-01-01 12:45, 2000-01-01 13:15)")
        .execute()
    )

    assert res.data == [
        {"room_name": "Emerald"},
    ]


async def test_like(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .like("nicename", "%Alba%")
        .execute()
    )

    assert res.data == [{"country_name": "ALBANIA", "iso": "AL"}]


async def test_ilike(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .ilike("nicename", "%alban%")
        .execute()
    )

    assert res.data == [{"country_name": "ALBANIA", "iso": "AL"}]


async def test_like_all_of(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("nicename, iso")
        .like_all_of("nicename", "A*,*n")
        .execute()
    )

    assert res.data == [{"iso": "AF", "nicename": "Afghanistan"}]


async def test_like_any_of(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("nicename, iso")
        .like_any_of("nicename", "Al*,*ia")
        .execute()
    )

    assert res.data == [
        {"iso": "AL", "nicename": "Albania"},
        {"iso": "DZ", "nicename": "Algeria"},
    ]


async def test_ilike_all_of(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("nicename, iso")
        .ilike_all_of("nicename", "a*,*n")
        .execute()
    )

    assert res.data == [{"iso": "AF", "nicename": "Afghanistan"}]


async def test_ilike_any_of(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("nicename, iso")
        .ilike_any_of("nicename", "al*,*ia")
        .execute()
    )

    assert res.data == [
        {"iso": "AL", "nicename": "Albania"},
        {"iso": "DZ", "nicename": "Algeria"},
    ]


async def test_is_(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .is_("numcode", "null")
        .limit(1)
        .order("nicename")
        .execute()
    )

    assert res.data == [{"country_name": "ANTARCTICA", "iso": "AQ"}]


async def test_is_not(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .not_.is_("numcode", "null")
        .limit(1)
        .order("nicename")
        .execute()
    )

    assert res.data == [{"country_name": "AFGHANISTAN", "iso": "AF"}]


async def test_in_(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .in_("nicename", ["Albania", "Algeria"])
        .execute()
    )

    assert res.data == [
        {"country_name": "ALBANIA", "iso": "AL"},
        {"country_name": "ALGERIA", "iso": "DZ"},
    ]


async def test_in_keeps_leading_whitespace(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .in_("nicename", [" Spain"])
        .execute()
    )

    assert res.data == []


async def test_or_(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .or_("iso.eq.DZ,nicename.eq.Albania")
        .execute()
    )

    assert res.data == [
        {"country_name": "ALBANIA", "iso": "AL"},
        {"country_name": "ALGERIA", "iso": "DZ"},
    ]


async def test_or_with_and(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .or_("phonecode.gt.506,and(iso.eq.AL,nicename.eq.Albania)")
        .execute()
    )

    assert res.data == [
        {"country_name": "ALBANIA", "iso": "AL"},
        {"country_name": "TRINIDAD AND TOBAGO", "iso": "TT"},
    ]


async def test_or_in(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("issues")
        .select("id, title")
        .or_("id.in.(1,4),tags.cs.{is:open,priority:high}")
        .execute()
    )

    assert res.data == [
        {"id": 1, "title": "Cache invalidation is not working"},
        {"id": 3, "title": "Add missing postgrest filters"},
        {"id": 4, "title": "Add alias to filters"},
    ]


async def test_or_on_reference_table(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, cities!inner(name)")
        .or_("country_id.eq.10,name.eq.Paris", referenced_table="cities")
        .execute()
    )

    assert res.data == [
        {
            "country_name": "UNITED KINGDOM",
            "cities": [
                {"name": "London"},
                {"name": "Manchester"},
                {"name": "Liverpool"},
                {"name": "Bristol"},
            ],
        },
    ]


async def test_explain_json(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, cities!inner(name)")
        .or_("country_id.eq.10,name.eq.Paris", referenced_table="cities")
        .explain(
            format="json",
            analyze=True,
            verbose=False,
            settings=False,
            wal=False,
            buffers=False,
        )
        .execute()
    )
    assert isinstance(res.data, list)
    assert isinstance(res.data[0], dict)
    assert isinstance(res.data[0]["Plan"], dict)
    assert res.data[0]["Plan"]["Node Type"] == "Aggregate"


async def test_csv(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .in_("nicename", ["Albania", "Algeria"])
        .csv()
        .execute()
    )
    assert "ALBANIA,AL\nALGERIA,DZ" in res.data


async def test_explain_text(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, cities!inner(name)")
        .or_("country_id.eq.10,name.eq.Paris", referenced_table="cities")
        .explain(
            analyze=True,
            verbose=True,
            settings=True,
            wal=True,
            buffers=True,
            format="text",
        )
        .execute()
    )
    assert (
        "((cities_1.country_id = countries.id) AND ((cities_1.country_id = '10'::bigint) OR (cities_1.name = 'Paris'::text)))"
        in res
    )


async def test_rpc_with_single(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("list_stored_countries", {})
        .select("nicename, country_name, iso")
        .eq("nicename", "Albania")
        .single()
        .execute()
    )

    assert res.data == {"nicename": "Albania", "country_name": "ALBANIA", "iso": "AL"}


async def test_rpc_with_maybe_single(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("list_stored_countries", {})
        .select("nicename, country_name, iso")
        .eq("nicename", "Albania")
        .maybe_single()
        .execute()
    )

    assert res
    assert res.data == {"nicename": "Albania", "country_name": "ALBANIA", "iso": "AL"}


async def test_rpc_with_maybe_single_no_match(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.rpc("list_stored_countries", {})
        .select("nicename, country_name, iso")
        .eq("nicename", "Wonderland")
        .maybe_single()
        .execute()
    )

    assert res is None


async def test_rpc_with_maybe_single_multiple_rows(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    with pytest.raises(PostgrestAPIError) as exc_info:
        await (
            postgrest_client.rpc("list_stored_countries", {})
            .select("nicename, country_name, iso")
            .maybe_single()
            .execute()
        )

    assert exc_info.value.code == "PGRST116"
    assert exc_info.value.message == "Cannot coerce the result to a single JSON object"


async def test_rpc_with_limit(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("list_stored_countries", {})
        .select("nicename, country_name, iso")
        .eq("nicename", "Albania")
        .limit(1)
        .execute()
    )

    assert res.data == [{"nicename": "Albania", "country_name": "ALBANIA", "iso": "AL"}]


async def test_rpc_with_range(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("list_stored_countries", {})
        .select("nicename, iso")
        .range(1, 2)
        .execute()
    )

    assert res.data == [
        {"nicename": "Albania", "iso": "AL"},
        {"nicename": "Algeria", "iso": "DZ"},
    ]


async def test_rpc_post_with_args(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("search_countries_by_name", {"search_name": "Alban"})
        .select("nicename, iso")
        .execute()
    )
    assert res.data == [{"nicename": "Albania", "iso": "AL"}]


async def test_rpc_get_with_args(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc(
            "search_countries_by_name", {"search_name": "Alger"}, read_only=True
        )
        .select("nicename, iso")
        .execute()
    )
    assert res.data == [{"nicename": "Algeria", "iso": "DZ"}]


async def test_rpc_get_with_count(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc(
            "search_countries_by_name",
            {"search_name": "Al"},
            read_only=True,
        )
        .select("nicename")
        .count(CountMethod.EXACT)
        .execute()
    )
    assert res.count == 2
    assert res.data == [{"nicename": "Albania"}, {"nicename": "Algeria"}]


async def test_rpc_head_count(postgrest_client: AsyncPostgrestClient) -> None:
    res = (
        await postgrest_client.rpc(
            "search_countries_by_name",
            {"search_name": "Al"},
        )
        .count(CountMethod.EXACT)
        .head()
        .execute()
    )

    assert res == 2


async def test_order(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("countries")
        .select("country_name, iso")
        .limit(3)
        .order("nicename", desc=True)
        .execute()
    )

    assert res.data == [
        {"country_name": "ZIMBABWE", "iso": "ZW"},
        {"country_name": "UNITED STATES", "iso": "US"},
        {"country_name": "UNITED KINGDOM", "iso": "GB"},
    ]


async def test_order_on_referenced_table(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("orchestral_sections")
        .select("name, instruments(name)")
        .order("name", desc=True, referenced_table="instruments")
        .execute()
    )

    assert res.data == [
        {"name": "strings", "instruments": [{"name": "violin"}, {"name": "harp"}]},
        {"name": "woodwinds", "instruments": []},
    ]


async def test_chained_order(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.from_("cities")
        .select("name")
        .order("country_id", desc=True)
        .order("name")
        .limit(3)
        .execute()
    )

    assert res.data == [{"name": "Atlanta"}, {"name": "Huston"}, {"name": "Miami"}]


async def test_chained_order_on_referenced_table(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("orchestral_sections")
        .select("name, instruments(name)")
        .eq("name", "strings")
        .order("section_id", referenced_table="instruments")
        .order("name", desc=True, referenced_table="instruments")
        .execute()
    )

    assert res.data == [
        {"name": "strings", "instruments": [{"name": "violin"}, {"name": "harp"}]}
    ]


async def test_get_retry_503(postgrest_client: AsyncPostgrestClient) -> None:
    from supabase_utils.http.headers import Headers
    from supabase_utils.http.request import Request, Response

    retry_count = 0
    original_send = postgrest_client.executor.session.send

    async def fake_send(request: Request) -> Response:
        nonlocal retry_count
        if retry_count > 0:
            assert request.headers["X-Retry-Count"] == str(retry_count)
        if retry_count < 3:
            retry_count += 1
            return Response(
                content=b"error",
                status_code=503,
                headers=Headers.empty(),
                request=request,
            )
        return await original_send(request)

    from unittest.mock import patch

    with patch.object(
        postgrest_client.executor.session, "send", wraps=fake_send
    ) as _mock_send:
        query = (
            postgrest_client.from_("orchestral_sections")
            .select("name, instruments(name)")
            .order("name", desc=True, referenced_table="instruments")
        )
        res = await query.execute()

        assert res.data == [
            {"name": "strings", "instruments": [{"name": "violin"}, {"name": "harp"}]},
            {"name": "woodwinds", "instruments": []},
        ]
        assert retry_count > 0


async def test_get_retry_503_does_not_retry_when_disabled(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    from supabase_utils.http.headers import Headers
    from supabase_utils.http.request import Request, Response

    retry_count = 0
    original_send = postgrest_client.executor.session.send

    async def fake_send(request: Request) -> Response:
        nonlocal retry_count
        if retry_count > 0:
            assert request.headers["X-Retry-Count"] == str(retry_count)
        if retry_count < 3:
            retry_count += 1
            return Response(
                content=b"error",
                status_code=503,
                headers=Headers.empty(),
                request=request,
            )
        return await original_send(request)

    from unittest.mock import patch

    import pytest

    from postgrest.exceptions import PostgrestAPIError

    with patch.object(
        postgrest_client.executor.session, "send", wraps=fake_send
    ) as _mock_send:
        query = (
            postgrest_client.from_("orchestral_sections")
            .select("name, instruments(name)")
            .order("name", desc=True, referenced_table="instruments")
            .retry(False)
        )
        with pytest.raises(PostgrestAPIError):
            await query.execute()

        assert retry_count == 1


async def test_order_retry_400_doesnt_retry(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    from supabase_utils.http.headers import Headers
    from supabase_utils.http.request import Request, Response

    retry_count = 0
    original_send = postgrest_client.executor.session.send

    async def fake_send(request: Request) -> Response:
        nonlocal retry_count
        if retry_count < 3:
            retry_count += 1
            return Response(
                status_code=400,
                content=b'{"message": "JSON could not be generated", "code": "400", "hint": "Refer to full message for details", "details": ""}',
                headers=Headers.empty(),
                request=request,
            )
        return await original_send(request)

    from unittest.mock import patch

    import pytest

    from postgrest.exceptions import PostgrestAPIError

    with patch.object(
        postgrest_client.executor.session, "send", wraps=fake_send
    ) as _mock_send:
        query = (
            postgrest_client.from_("orchestral_sections")
            .select("name, instruments(name)")
            .order("name", desc=True, referenced_table="instruments")
        )
        with pytest.raises(PostgrestAPIError):
            await query.execute()

        assert retry_count == 1


async def test_rpc_returning_a_number(postgrest_client: AsyncPostgrestClient) -> None:
    res = await postgrest_client.rpc("count_stored_countries", {}).execute()

    assert isinstance(res.data, int)
    assert res.data > 0


async def test_rpc_returning_text(postgrest_client: AsyncPostgrestClient) -> None:
    res = await postgrest_client.rpc(
        "country_iso", {"search_name": "Albania"}
    ).execute()

    assert res.data == "AL"


async def test_rpc_returning_a_single_row(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.rpc("stored_country", {"search_name": "Albania"})
        .select("nicename, iso")
        .execute()
    )

    assert res.data == {"nicename": "Albania", "iso": "AL"}


async def test_rpc_as_csv(postgrest_client: AsyncPostgrestClient) -> None:
    res = await (
        postgrest_client.rpc("stored_country", {"search_name": "Albania"})
        .select("iso")
        .csv()
        .execute()
    )

    assert res.data == "iso\nAL"


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("data->>a.b", "dotted"),
        ("data->>a,b", "comma"),
        ('data->>"0"', "text zero"),
        ("data->items->>0", "first"),
        ("data->items->>-1", "second"),
        ("data->items->>0::text", "first"),
    ],
)
async def test_eq_on_a_json_path(
    postgrest_client: AsyncPostgrestClient, column: str, value: str
) -> None:
    res = await (
        postgrest_client.from_("documents").select("id").eq(column, value).execute()
    )

    assert res.data == [{"id": 1}]


@pytest.mark.parametrize(("column", "value"), [("limit", 100), ("offset", 0)])
async def test_eq_on_a_column_named_like_a_query_parameter(
    postgrest_client: AsyncPostgrestClient, column: str, value: int
) -> None:
    res = await postgrest_client.from_("plans").select("id").eq(column, value).execute()

    assert res.data == [{"id": 1}]


async def test_update_on_a_column_named_like_a_query_parameter(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("plans")
        .update({"offset": 0})
        .eq("limit", 100)
        .select("id")
        .execute()
    )

    assert res.data == [{"id": 1}]


async def test_eq_on_an_embedded_column_named_like_a_query_parameter(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    res = await (
        postgrest_client.from_("plans")
        .select("id, plan_features(id)")
        .eq("id", 1)
        .eq("plan_features.order", 2)
        .order("id", referenced_table="plan_features")
        .execute()
    )

    assert res.data == [{"id": 1, "plan_features": [{"id": 2}]}]


class FilesInsert(TypedDict):
    id: NotRequired[Annotated[UUID, Field(alias="id")]]
    name: Annotated[str, Field(alias="name")]
    content: NotRequired[Annotated[bytes | None, Field(alias="content")]]
    uploaded_at: NotRequired[Annotated[datetime | None, Field(alias="uploaded_at")]]
    uploaded_on: NotRequired[Annotated[date | None, Field(alias="uploaded_on")]]


class FilesUpdate(TypedDict, total=False):
    name: Annotated[str, Field(alias="name")]
    content: Annotated[bytes | None, Field(alias="content")]


async def test_writes_of_a_generated_row_round_trip(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    file_id = uuid4()
    row: FilesInsert = {
        "id": file_id,
        "name": "notes.txt",
        "content": b"\x00\xffab",
        "uploaded_at": datetime(2024, 5, 1, 12, 30, tzinfo=UTC),
        "uploaded_on": date(2024, 5, 1),
    }
    files = postgrest_client.from_("files")
    try:
        inserted = await files.insert(row).select().execute()
        assert inserted.data == [
            {
                "id": str(file_id),
                "name": "notes.txt",
                "content": "\\x00ff6162",
                "uploaded_at": "2024-05-01T12:30:00+00:00",
                "uploaded_on": "2024-05-01",
            }
        ]

        changes: FilesUpdate = {"content": b"xy"}
        updated = await files.update(changes).eq("id", str(file_id)).select().execute()
        assert updated.data == [{**inserted.data[0], "content": "\\x7879"}]

        upserted = await (
            files.upsert({"id": file_id, "name": "renamed.txt", "content": None})
            .select("name, content")
            .execute()
        )
        assert upserted.data == [{"name": "renamed.txt", "content": None}]
    finally:
        await files.delete().eq("id", str(file_id)).execute()


async def test_is_distinct(postgrest_client: AsyncPostgrestClient) -> None:
    response = await (
        postgrest_client.from_("books")
        .select("id")
        .is_distinct("isbn", "9780441013593")
        .lt("id", 100)
        .order("id")
        .execute()
    )

    assert response.data == [{"id": 2}, {"id": 3}]

    response = await (
        postgrest_client.from_("books")
        .select("id")
        .is_distinct("isbn", None)
        .lt("id", 100)
        .order("id")
        .execute()
    )

    assert response.data == [{"id": 1}, {"id": 2}]


async def test_geojson(postgrest_client: AsyncPostgrestClient) -> None:
    response = (
        await postgrest_client.from_("places")
        .select("*")
        .order("id")
        .geojson()
        .execute()
    )

    assert response.data["type"] == "FeatureCollection"
    features = response.data["features"]
    assert isinstance(features, list)
    assert len(features) == 2
    null_island = features[0]
    assert isinstance(null_island, dict)
    assert null_island["geometry"] == {"type": "Point", "coordinates": [0, 0]}


async def test_dry_run_of_an_insert(postgrest_client: AsyncPostgrestClient) -> None:
    books = postgrest_client.from_("books")

    response = (
        await books.insert({"title": "Ghost"}).select().single().dry_run().execute()
    )

    assert response.data["title"] == "Ghost"
    count = (
        await books.select("id").eq("title", "Ghost").count(CountMethod.EXACT).execute()
    )
    assert count.count == 0


async def test_dry_run_of_an_update(postgrest_client: AsyncPostgrestClient) -> None:
    books = postgrest_client.from_("books")
    inserted = (
        await books.insert({"title": "Draft", "pages": 10}).select().single().execute()
    )
    book_id = inserted.data["id"]
    try:
        response = await (
            books.update({"pages": 1})
            .eq("id", book_id)
            .dry_run()
            .select("pages")
            .execute()
        )

        assert response.data == [{"pages": 1}]
        stored = await books.select("pages").eq("id", book_id).single().execute()
        assert stored.data == {"pages": 10}
    finally:
        await books.delete().eq("id", book_id).execute()


async def test_maybe_single_write_of_more_than_one_row_rolls_back(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    books = postgrest_client.from_("books")
    before = await books.select("id, pages").lte("id", 2).order("id").execute()

    with pytest.raises(PostgrestAPIError) as exc_info:
        await books.update({"pages": 1}).lte("id", 2).select().maybe_single().execute()

    assert exc_info.value.code == "PGRST116"
    assert exc_info.value.details == "The result contains 2 rows"
    after = await books.select("id, pages").lte("id", 2).order("id").execute()
    assert after.data == before.data


async def test_maybe_single_write_of_no_row(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    response = await (
        postgrest_client.from_("books")
        .update({"pages": 1})
        .eq("id", 999999)
        .select()
        .maybe_single()
        .execute()
    )

    assert response is None


async def test_maybe_single_rpc_returning_an_array(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    response = (
        await postgrest_client.rpc("book_page_counts", {}).maybe_single().execute()
    )

    assert response is not None
    assert response.data == [10, 20]
