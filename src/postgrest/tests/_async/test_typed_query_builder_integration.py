from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from postgrest import (
    AsyncPostgrestClient,
    CountedResponse,
    CountMethod,
    DerivedExpression,
    Filter,
    Multirange,
    PostgrestAPIError,
    Range,
    Vector,
)
from tests.typed_schema import (
    Bookings,
    Books,
    BooksRow,
    BookTitles,
    BookTitlesRow,
    Embeddings,
    Events,
    Places,
    Prices,
)

DUNE = BooksRow(
    id=1,
    title="Dune",
    isbn="9780441013593",
    pages=412,
    published_on=date(1965, 8, 1),
    tags=["science fiction"],
    metadata={"awards": ["Hugo", "Nebula"]},
)


@pytest.fixture
async def client(
    postgrest_client: AsyncPostgrestClient,
) -> AsyncIterator[AsyncPostgrestClient]:
    """The client, which forgets the rows a test wrote to `books`: the seeded
    rows have ids below 100 and the written ones from 100 on."""
    yield postgrest_client
    await postgrest_client.delete(Books).where(Books.id >= 100).execute()


async def test_select_decodes_every_row(client: AsyncPostgrestClient) -> None:
    rows = await client.select(Books).order(Books.id).execute()

    assert [row.id for row in rows] == [1, 2, 3]
    assert rows[0] == DUNE
    assert rows[2].published_on is None


async def test_select_of_columns_reads_tuples(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.select(
            Books.id, Books.published_on, Books.title_upper, Books.next_publication
        )
        .where(Books.id == 1)
        .execute()
    )

    assert rows == [(1, date(1965, 8, 1), "DUNE", date(1966, 8, 1))]


async def test_select_of_every_column_decodes_each_value(
    client: AsyncPostgrestClient,
) -> None:
    rows = (
        await client.select(
            Books.id,
            Books.title,
            Books.isbn,
            Books.pages,
            Books.published_on,
            Books.tags,
            Books.metadata,
        )
        .where(Books.id == 3)
        .execute()
    )

    assert rows == [(3, "Untitled", None, 0, None, [], None)]


async def test_where_composes_filters(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.select(Books)
        .where((Books.pages.gt(300) | Books.isbn.is_null()) & ~Books.id.eq(1))
        .execute()
    )
    assert [row.id for row in rows] == [3]

    rows = (
        await client.select(Books)
        .where(Books.pages.gte(0))
        .where(Books.id.lte(2))
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1, 2]


async def test_array_and_json_filters(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.select(Books).where(Books.tags.contains(["cyberpunk"])).execute()
    )
    assert [row.id for row in rows] == [2]

    rows = (
        await client.select(Books)
        .where(Books.tags == ["science fiction"])
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1]

    rows = (
        await client.select(Books)
        .where(Books.metadata.contains({"awards": ["Nebula"]}))
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1, 2]


async def test_json_paths_filter_order_and_select(client: AsyncPostgrestClient) -> None:
    first_award = Books.metadata.json_object("awards").json_text_at(0)
    third_award = Books.metadata.json_object("awards").json_text_at(2)
    rows = (
        await client.select(Books.id, first_award, third_award)
        .where(~first_award.is_null())
        .order(third_award.desc().nulls_last())
        .execute()
    )

    assert rows == [(2, "Hugo", "Philip K. Dick"), (1, "Hugo", None)]


async def test_a_json_object_path_sends_its_operand_as_json(
    client: AsyncPostgrestClient,
) -> None:
    awards = Books.metadata.json_object("awards")
    rows = (
        await client.select(Books.id, awards)
        .where(awards.json_object_at(1).eq("Nebula"))
        .order(Books.id)
        .execute()
    )

    assert [book_id for book_id, _ in rows] == [1, 2]
    assert rows[0][1] == ["Hugo", "Nebula"]


async def test_a_json_path_whose_key_needs_quoting_or_shortening(
    client: AsyncPostgrestClient,
) -> None:
    quoted = Books.metadata.json_text('a "quoted", spaced key')
    long = Books.metadata.json_text("k" * 80)
    query = client.select(Books.id, quoted, long).where(Books.id == 1)
    rows = await query.execute()
    raw = await query.executor.execute(query.request)

    assert rows == [(1, None, None)]
    assert isinstance(raw.data, list)
    (row,) = raw.data
    assert isinstance(row, dict)
    assert row.keys() == {"id", quoted.response_key, long.response_key}


async def test_a_cast_reads_as_its_value_type(client: AsyncPostgrestClient) -> None:
    pages = Books.pages.cast("text", str)
    rows = await client.select(Books.pages, pages).where(Books.id == 1).execute()

    assert rows == [(412, "412")]


async def test_scalars_reads_the_values(client: AsyncPostgrestClient) -> None:
    ids = (
        await client.select(Books.id)
        .scalars()
        .where(Books.id <= 2)
        .order(Books.id)
        .execute()
    )
    total = await client.select(Books.pages.sum()).scalars().single().execute()
    new_ids = (
        await client.insert(Books)
        .values({"title": "D"}, {"title": "E"})
        .returning(Books.id)
        .scalars()
        .execute()
    )

    assert ids == [1, 2]
    assert total == 683
    assert len(new_ids) == 2
    assert all(book_id >= 100 for book_id in new_ids)


async def test_aggregates(client: AsyncPostgrestClient) -> None:
    row = (
        await client.select(
            Books.pages.sum(),
            Books.pages.avg(),
            Books.pages.min(),
            Books.published_on.max(),
            Books.isbn.count(),
            DerivedExpression.count_all(),
        )
        .single()
        .execute()
    )

    assert list(row) == [
        683,
        pytest.approx(683 / 3),
        0,
        date(1984, 7, 1),
        2,
        3,
    ]


async def test_order_limit_and_range(client: AsyncPostgrestClient) -> None:
    rows = await client.select(Books).order(Books.pages.desc()).execute()
    assert [row.id for row in rows] == [1, 2, 3]

    rows = (
        await client.select(Books)
        .order(Books.published_on.desc().nulls_first())
        .execute()
    )
    assert [row.id for row in rows] == [3, 2, 1]

    rows = await client.select(Books).order(Books.id).limit(2).execute()
    assert [row.id for row in rows] == [1, 2]

    rows = await client.select(Books).order(Books.id).range(1, 2).execute()
    assert [row.id for row in rows] == [2, 3]


async def test_single_and_maybe_single(client: AsyncPostgrestClient) -> None:
    row = await client.select(Books).where(Books.id.eq(2)).single().execute()
    assert row.title == "Neuromancer"

    maybe = await client.select(Books).where(Books.id.eq(2)).maybe_single().execute()
    assert maybe is not None
    assert maybe.title == "Neuromancer"

    assert (
        await client.select(Books).where(Books.id.eq(999)).maybe_single().execute()
        is None
    )

    with pytest.raises(PostgrestAPIError) as error:
        await client.select(Books).where(Books.id.lte(2)).maybe_single().execute()
    assert error.value.code == "PGRST116"

    with pytest.raises(PostgrestAPIError):
        await client.select(Books).where(Books.id.lte(2)).single().execute()


async def test_count(client: AsyncPostgrestClient) -> None:
    response = await client.select(Books).order(Books.id).limit(1).count().execute()
    assert response.count == 3
    assert [row.id for row in response.data] == [1]

    assert (
        await client.select(Books).where(Books.isbn.is_null()).count().head().execute()
        == 1
    )
    assert await client.select(Books).count(CountMethod.ESTIMATED).head().execute() == 3
    assert isinstance(
        await client.select(Books).count(CountMethod.PLANNED).head().execute(), int
    )


async def test_head(client: AsyncPostgrestClient) -> None:
    assert await client.select(Books).where(Books.id.eq(1)).head().execute() is None


async def test_csv(client: AsyncPostgrestClient) -> None:
    text = await client.select(Books.id, Books.title).order(Books.id).csv().execute()

    assert text.splitlines() == ["id,title", "1,Dune", "2,Neuromancer", "3,Untitled"]


async def test_explain(client: AsyncPostgrestClient) -> None:
    plan = await client.select(Books).where(Books.id.eq(1)).explain().execute()
    assert "Aggregate" in plan

    plan_json = (
        await client.select(Books).explain(analyze=True, format="json").execute()
    )
    assert isinstance(plan_json, list)

    plan = await client.insert(Books).values({"title": "Plan"}).explain().execute()
    assert "Insert on books" in plan
    assert await _count(client, Books.title == "Plan") == 0


async def test_geojson(postgrest_client: AsyncPostgrestClient) -> None:
    collection = (
        await postgrest_client.select(Places).order(Places.id).geojson().execute()
    )

    assert collection["type"] == "FeatureCollection"
    features = collection["features"]
    assert isinstance(features, list)
    assert len(features) == 2
    null_island = features[0]
    assert isinstance(null_island, dict)
    assert null_island["geometry"] == {"type": "Point", "coordinates": [0, 0]}


async def test_strip_nulls(client: AsyncPostgrestClient) -> None:
    rows = await client.select(Books).where(Books.id.eq(3)).strip_nulls().execute()
    assert rows[0].isbn is None
    assert rows[0].published_on is None

    partial = (
        await client.select(Books.id, Books.isbn)
        .where(Books.id == 3)
        .strip_nulls()
        .execute()
    )
    assert partial == [(3, None)]


async def test_a_view_reads_its_row_type(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    titles = (
        await postgrest_client.select(BookTitles)
        .order(BookTitles.id)
        .limit(2)
        .execute()
    )

    assert titles == [
        BookTitlesRow(id=1, title="Dune"),
        BookTitlesRow(id=2, title="Neuromancer"),
    ]


async def test_insert_one_row(client: AsyncPostgrestClient) -> None:
    assert (
        await client.insert(Books).values({"title": "Emma", "pages": 474}).execute()
        is None
    )

    row = (
        await client.insert(Books)
        .values({"title": "Persuasion", "published_on": date(1817, 12, 20)})
        .returning()
        .single()
        .execute()
    )
    assert row.id >= 100
    assert row.title == "Persuasion"
    assert row.pages == 0
    assert row.published_on == date(1817, 12, 20)
    assert row.tags == []

    assert await _count(client, Books.id >= 100) == 2


async def test_insert_rows_with_defaults(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.insert(Books)
        .values(
            {"title": "A"}, {"title": "B", "pages": 2}, {"title": "C", "isbn": None}
        )
        .returning()
        .order(Books.id)
        .execute()
    )

    assert [(row.title, row.pages, row.isbn) for row in rows] == [
        ("A", 0, None),
        ("B", 2, None),
        ("C", 0, None),
    ]


async def test_insert_returns_some_columns(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.insert(Books)
        .values({"title": "D"})
        .returning(Books.id, Books.title_upper)
        .execute()
    )

    ((book_id, title_upper),) = rows
    assert book_id >= 100
    assert title_upper == "D"


async def test_upsert(client: AsyncPostgrestClient) -> None:
    await (
        client.insert(Books)
        .values({"id": 1000, "title": "E", "isbn": "isbn-1000"})
        .on_conflict_do_update()
        .execute()
    )

    row = (
        await client.insert(Books)
        .values({"id": 1000, "title": "F"})
        .on_conflict_do_update()
        .returning()
        .single()
        .execute()
    )
    assert (row.id, row.title, row.isbn) == (1000, "F", "isbn-1000")

    row = (
        await client.insert(Books)
        .values({"title": "G", "isbn": "isbn-1000"})
        .on_conflict_do_update(Books.isbn)
        .returning()
        .single()
        .execute()
    )
    assert (row.id, row.title) == (1000, "G")

    ignored = (
        await client.insert(Books)
        .values({"id": 1000, "title": "H"})
        .on_conflict_do_nothing()
        .returning()
        .execute()
    )
    assert ignored == []
    row = await client.select(Books).where(Books.id.eq(1000)).single().execute()
    assert row.title == "G"


async def test_update(client: AsyncPostgrestClient) -> None:
    inserted = (
        await client.insert(Books).values({"title": "I"}).returning().single().execute()
    )

    assert (
        await client.update(Books)
        .values({"pages": 9})
        .where(Books.id == inserted.id)
        .execute()
        is None
    )

    rows = (
        await client.update(Books)
        .values({"title": "J"})
        .where(Books.id == inserted.id)
        .returning()
        .execute()
    )
    assert [(row.title, row.pages) for row in rows] == [("J", 9)]


async def test_writes_take_the_server_time(client: AsyncPostgrestClient) -> None:
    inserted = (
        await client.insert(Events)
        .values(
            {"name": "start", "happened_at": "now"},
            {"name": "stop", "happened_at": "now"},
        )
        .returning()
        .execute()
    )
    try:
        first, second = inserted
        assert first.happened_at == second.happened_at

        updated = (
            await client.update(Events)
            .values({"happened_at": "now"})
            .where(Events.id == first.id)
            .returning()
            .single()
            .execute()
        )
        assert updated.happened_at > first.happened_at
    finally:
        await (
            client.delete(Events)
            .where(Events.id.in_([row.id for row in inserted]))
            .execute()
        )


async def test_numeric_values_round_trip_exactly(
    client: AsyncPostgrestClient,
) -> None:
    inserted = (
        await client.insert(Prices)
        .values(
            {"amount": Decimal("12.50"), "ratio": Decimal("NaN")},
            {"amount": Decimal("0.10"), "ratio": Decimal("-Infinity")},
        )
        .returning()
        .execute()
    )
    ids = [row.id for row in inserted]
    try:
        first, second = inserted
        assert first.amount == Decimal("12.50")
        assert first.ratio is not None
        assert first.ratio.is_nan()
        assert second.ratio == Decimal("-Infinity")

        cheap = (
            await client.select(Prices)
            .where(Prices.id.in_(ids) & (Prices.amount < Decimal("1.00")))
            .execute()
        )
        average = (
            await client.select(Prices.amount.avg())
            .where(Prices.id.in_(ids))
            .scalars()
            .single()
            .execute()
        )
        assert [row.id for row in cheap] == [second.id]
        assert average == Decimal("6.30")
    finally:
        await client.delete(Prices).where(Prices.id.in_(ids)).execute()


async def test_vector_values_round_trip(client: AsyncPostgrestClient) -> None:
    inserted = (
        await client.insert(Embeddings)
        .values(
            {"embedding": [1.0, 0.0, 0.0], "half": [0.5, -0.25, 2.0]},
            {"embedding": [0.0, 1.0, 0.0]},
        )
        .returning()
        .execute()
    )
    ids = [row.id for row in inserted]
    try:
        first, second = inserted
        assert first.embedding == [1.0, 0.0, 0.0]
        assert first.half == [0.5, -0.25, 2.0]
        assert second.half is None

        matching = (
            await client.select(Embeddings.id)
            .where(
                Embeddings.id.in_(ids)
                & (Embeddings.embedding == Vector([0.0, 1.0, 0.0]))
            )
            .scalars()
            .execute()
        )
        halves = (
            await client.select(Embeddings.half)
            .where(Embeddings.id == first.id)
            .scalars()
            .single()
            .execute()
        )
        assert matching == [second.id]
        assert halves == [0.5, -0.25, 2.0]
        assert isinstance(halves, Vector)
    finally:
        await client.delete(Embeddings).where(Embeddings.id.in_(ids)).execute()


async def test_range_values_round_trip(client: AsyncPostgrestClient) -> None:
    during = Range(
        datetime(2024, 1, 1, 9, tzinfo=UTC), datetime(2024, 1, 1, 17, tzinfo=UTC)
    )
    inserted = (
        await client.insert(Bookings)
        .values(
            {
                "seats": Range(2, 25, "[]"),
                "during": during,
                "season": Range(date(2024, 6, 1), None),
                "price_band": Range(Decimal("9.99"), Decimal("19.99"), "[]"),
                "free_seats": Multirange([Range(5, 7), Range(1, 3)]),
                "stays": Multirange([during]),
            },
            {"seats": Range.empty()},
        )
        .returning()
        .execute()
    )
    ids = [row.id for row in inserted]
    try:
        first, second = inserted
        assert first.seats == Range(2, 26)
        assert first.during == during
        assert first.season == Range(date(2024, 6, 1), None)
        assert first.price_band == Range(Decimal("9.99"), Decimal("19.99"), "[]")
        assert first.free_seats == Multirange([Range(1, 3), Range(5, 7)])
        assert first.stays == Multirange([during])
        assert second.seats == Range.empty()
        assert second.during is None

        noon = datetime(2024, 1, 1, 12, tzinfo=UTC)
        matching = (
            await client.select(Bookings.id)
            .where(
                Bookings.id.in_(ids)
                & Bookings.during.overlaps(Range(noon, None))
                & Bookings.free_seats.contains(Multirange([Range(1, 2)]))
                & Bookings.season.contains(Range(date(2024, 7, 1), date(2024, 8, 1)))
            )
            .scalars()
            .execute()
        )
        empty = (
            await client.select(Bookings.id)
            .where(Bookings.id.in_(ids) & (Bookings.seats == Range[int].empty()))
            .scalars()
            .execute()
        )
        assert matching == [first.id]
        assert empty == [second.id]
    finally:
        await client.delete(Bookings).where(Bookings.id.in_(ids)).execute()


async def test_update_all_in_a_dry_run(client: AsyncPostgrestClient) -> None:
    rows = (
        await client.update(Books)
        .values({"pages": 1})
        .all()
        .dry_run()
        .returning()
        .order(Books.id)
        .execute()
    )
    assert [row.pages for row in rows] == [1, 1, 1]

    row = await client.select(Books).where(Books.id.eq(1)).single().execute()
    assert row.pages == 412


async def test_delete(client: AsyncPostgrestClient) -> None:
    await client.insert(Books).values({"title": "K"}, {"title": "L"}).execute()

    deleted = (
        await client.delete(Books)
        .where(Books.title.in_(["K", "L"]))
        .returning()
        .order(Books.title)
        .execute()
    )
    assert [row.title for row in deleted] == ["K", "L"]
    assert await client.select(Books).count().head().execute() == 3

    response = await client.delete(Books).all().dry_run().count().execute()
    assert response == CountedResponse(None, 3)
    assert await client.select(Books).count().head().execute() == 3


async def test_an_empty_string_in_an_in_filter_is_not_an_empty_list(
    client: AsyncPostgrestClient,
) -> None:
    await client.insert(Books).values({"title": ""}, {"title": "Emma"}).execute()
    written = Books.id >= 100

    assert await _titles(client, written & ~Books.title.in_([""])) == ["Emma"]
    assert await _titles(client, written & Books.title.in_([""])) == [""]
    assert await _titles(
        client, written & (~Books.title.in_([""]) | Books.id.eq(0))
    ) == ["Emma"]

    rows = (
        await client.from_("books")
        .select("title")
        .gte("id", 100)
        .not_.in_("title", [""])
        .execute()
    )
    assert rows.data == [{"title": "Emma"}]


async def test_an_empty_string_matches_inside_a_group(
    client: AsyncPostgrestClient,
) -> None:
    await client.insert(Books).values({"title": ""}, {"title": "Emma"}).execute()
    written = Books.id >= 100

    assert await _titles(client, written & (Books.title.eq("") | Books.id.eq(0))) == [
        ""
    ]


async def test_max_affected(client: AsyncPostgrestClient) -> None:
    await client.insert(Books).values({"title": "M"}, {"title": "M"}).execute()

    with pytest.raises(PostgrestAPIError) as error:
        await client.delete(Books).where(Books.title == "M").max_affected(1).execute()
    assert error.value.code == "PGRST124"

    response = (
        await client.delete(Books)
        .where(Books.title.eq("M"))
        .max_affected(2)
        .count()
        .execute()
    )
    assert response == CountedResponse(None, 2)


async def test_dry_run_of_an_insert(client: AsyncPostgrestClient) -> None:
    row = (
        await client.insert(Books)
        .values({"title": "Ghost"})
        .returning()
        .single()
        .dry_run()
        .execute()
    )
    assert row.title == "Ghost"

    assert await _count(client, Books.title == "Ghost") == 0


async def test_request_options_apply(client: AsyncPostgrestClient) -> None:
    rows = await client.select(Books).retry(False).request_timeout(10).execute()

    assert len(rows) == 3


async def test_an_error_answer_raises(client: AsyncPostgrestClient) -> None:
    with pytest.raises(PostgrestAPIError) as error:
        await client.select(Books).where(Books.title.raw("nonsense.x")).execute()

    assert error.value.status_code == 400


async def _count(client: AsyncPostgrestClient, filter: Filter[BooksRow]) -> int:
    return await client.select(Books).where(filter).count().head().execute()


async def _titles(client: AsyncPostgrestClient, filter: Filter[BooksRow]) -> list[str]:
    return (
        await client.select(Books.title)
        .where(filter)
        .order(Books.title)
        .scalars()
        .execute()
    )
