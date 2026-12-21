from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from postgrest import (
    CountedResponse,
    CountMethod,
    DerivedExpression,
    Filter,
    Multirange,
    PostgrestAPIError,
    Range,
    SyncPostgrestClient,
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
def client(
    postgrest_client: SyncPostgrestClient,
) -> Iterator[SyncPostgrestClient]:
    """The client, which forgets the rows a test wrote to `books`: the seeded
    rows have ids below 100 and the written ones from 100 on."""
    yield postgrest_client
    postgrest_client.delete(Books).where(Books.id >= 100).execute()


def test_select_decodes_every_row(client: SyncPostgrestClient) -> None:
    rows = client.select(Books).order(Books.id).execute()

    assert [row.id for row in rows] == [1, 2, 3]
    assert rows[0] == DUNE
    assert rows[2].published_on is None


def test_select_of_columns_reads_tuples(client: SyncPostgrestClient) -> None:
    rows = (
        client.select(
            Books.id, Books.published_on, Books.title_upper, Books.next_publication
        )
        .where(Books.id == 1)
        .execute()
    )

    assert rows == [(1, date(1965, 8, 1), "DUNE", date(1966, 8, 1))]


def test_select_of_every_column_decodes_each_value(
    client: SyncPostgrestClient,
) -> None:
    rows = (
        client.select(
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


def test_where_composes_filters(client: SyncPostgrestClient) -> None:
    rows = (
        client.select(Books)
        .where((Books.pages.gt(300) | Books.isbn.is_null()) & ~Books.id.eq(1))
        .execute()
    )
    assert [row.id for row in rows] == [3]

    rows = (
        client.select(Books)
        .where(Books.pages.gte(0))
        .where(Books.id.lte(2))
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1, 2]


def test_array_and_json_filters(client: SyncPostgrestClient) -> None:
    rows = client.select(Books).where(Books.tags.contains(["cyberpunk"])).execute()
    assert [row.id for row in rows] == [2]

    rows = (
        client.select(Books)
        .where(Books.tags == ["science fiction"])
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1]

    rows = (
        client.select(Books)
        .where(Books.metadata.contains({"awards": ["Nebula"]}))
        .order(Books.id)
        .execute()
    )
    assert [row.id for row in rows] == [1, 2]


def test_json_paths_filter_order_and_select(client: SyncPostgrestClient) -> None:
    first_award = Books.metadata.json_object("awards").json_text_at(0)
    third_award = Books.metadata.json_object("awards").json_text_at(2)
    rows = (
        client.select(Books.id, first_award, third_award)
        .where(~first_award.is_null())
        .order(third_award.desc().nulls_last())
        .execute()
    )

    assert rows == [(2, "Hugo", "Philip K. Dick"), (1, "Hugo", None)]


def test_a_json_object_path_sends_its_operand_as_json(
    client: SyncPostgrestClient,
) -> None:
    awards = Books.metadata.json_object("awards")
    rows = (
        client.select(Books.id, awards)
        .where(awards.json_object_at(1).eq("Nebula"))
        .order(Books.id)
        .execute()
    )

    assert [book_id for book_id, _ in rows] == [1, 2]
    assert rows[0][1] == ["Hugo", "Nebula"]


def test_a_json_path_whose_key_needs_quoting_or_shortening(
    client: SyncPostgrestClient,
) -> None:
    quoted = Books.metadata.json_text('a "quoted", spaced key')
    long = Books.metadata.json_text("k" * 80)
    query = client.select(Books.id, quoted, long).where(Books.id == 1)
    rows = query.execute()
    raw = query.executor.execute(query.request)

    assert rows == [(1, None, None)]
    assert isinstance(raw.data, list)
    (row,) = raw.data
    assert isinstance(row, dict)
    assert row.keys() == {"id", quoted.response_key, long.response_key}


def test_a_cast_reads_as_its_value_type(client: SyncPostgrestClient) -> None:
    pages = Books.pages.cast("text", str)
    rows = client.select(Books.pages, pages).where(Books.id == 1).execute()

    assert rows == [(412, "412")]


def test_scalars_reads_the_values(client: SyncPostgrestClient) -> None:
    ids = (
        client.select(Books.id).scalars().where(Books.id <= 2).order(Books.id).execute()
    )
    total = client.select(Books.pages.sum()).scalars().single().execute()
    new_ids = (
        client.insert(Books)
        .values({"title": "D"}, {"title": "E"})
        .returning(Books.id)
        .scalars()
        .execute()
    )

    assert ids == [1, 2]
    assert total == 683
    assert len(new_ids) == 2
    assert all(book_id >= 100 for book_id in new_ids)


def test_aggregates(client: SyncPostgrestClient) -> None:
    row = (
        client.select(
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


def test_order_limit_and_range(client: SyncPostgrestClient) -> None:
    rows = client.select(Books).order(Books.pages.desc()).execute()
    assert [row.id for row in rows] == [1, 2, 3]

    rows = client.select(Books).order(Books.published_on.desc().nulls_first()).execute()
    assert [row.id for row in rows] == [3, 2, 1]

    rows = client.select(Books).order(Books.id).limit(2).execute()
    assert [row.id for row in rows] == [1, 2]

    rows = client.select(Books).order(Books.id).range(1, 2).execute()
    assert [row.id for row in rows] == [2, 3]


def test_single_and_maybe_single(client: SyncPostgrestClient) -> None:
    row = client.select(Books).where(Books.id.eq(2)).single().execute()
    assert row.title == "Neuromancer"

    maybe = client.select(Books).where(Books.id.eq(2)).maybe_single().execute()
    assert maybe is not None
    assert maybe.title == "Neuromancer"

    assert client.select(Books).where(Books.id.eq(999)).maybe_single().execute() is None

    with pytest.raises(PostgrestAPIError) as error:
        client.select(Books).where(Books.id.lte(2)).maybe_single().execute()
    assert error.value.code == "PGRST116"

    with pytest.raises(PostgrestAPIError):
        client.select(Books).where(Books.id.lte(2)).single().execute()


def test_count(client: SyncPostgrestClient) -> None:
    response = client.select(Books).order(Books.id).limit(1).count().execute()
    assert response.count == 3
    assert [row.id for row in response.data] == [1]

    assert (
        client.select(Books).where(Books.isbn.is_null()).count().head().execute() == 1
    )
    assert client.select(Books).count(CountMethod.ESTIMATED).head().execute() == 3
    assert isinstance(
        client.select(Books).count(CountMethod.PLANNED).head().execute(), int
    )


def test_head(client: SyncPostgrestClient) -> None:
    assert client.select(Books).where(Books.id.eq(1)).head().execute() is None


def test_csv(client: SyncPostgrestClient) -> None:
    text = client.select(Books.id, Books.title).order(Books.id).csv().execute()

    assert text.splitlines() == ["id,title", "1,Dune", "2,Neuromancer", "3,Untitled"]


def test_explain(client: SyncPostgrestClient) -> None:
    plan = client.select(Books).where(Books.id.eq(1)).explain().execute()
    assert "Aggregate" in plan

    plan_json = client.select(Books).explain(analyze=True, format="json").execute()
    assert isinstance(plan_json, list)

    plan = client.insert(Books).values({"title": "Plan"}).explain().execute()
    assert "Insert on books" in plan
    assert _count(client, Books.title == "Plan") == 0


def test_geojson(postgrest_client: SyncPostgrestClient) -> None:
    collection = postgrest_client.select(Places).order(Places.id).geojson().execute()

    assert collection["type"] == "FeatureCollection"
    features = collection["features"]
    assert isinstance(features, list)
    assert len(features) == 2
    null_island = features[0]
    assert isinstance(null_island, dict)
    assert null_island["geometry"] == {"type": "Point", "coordinates": [0, 0]}


def test_strip_nulls(client: SyncPostgrestClient) -> None:
    rows = client.select(Books).where(Books.id.eq(3)).strip_nulls().execute()
    assert rows[0].isbn is None
    assert rows[0].published_on is None

    partial = (
        client.select(Books.id, Books.isbn).where(Books.id == 3).strip_nulls().execute()
    )
    assert partial == [(3, None)]


def test_a_view_reads_its_row_type(
    postgrest_client: SyncPostgrestClient,
) -> None:
    titles = postgrest_client.select(BookTitles).order(BookTitles.id).limit(2).execute()

    assert titles == [
        BookTitlesRow(id=1, title="Dune"),
        BookTitlesRow(id=2, title="Neuromancer"),
    ]


def test_insert_one_row(client: SyncPostgrestClient) -> None:
    assert (
        client.insert(Books).values({"title": "Emma", "pages": 474}).execute() is None
    )

    row = (
        client.insert(Books)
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

    assert _count(client, Books.id >= 100) == 2


def test_insert_rows_with_defaults(client: SyncPostgrestClient) -> None:
    rows = (
        client.insert(Books)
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


def test_insert_returns_some_columns(client: SyncPostgrestClient) -> None:
    rows = (
        client.insert(Books)
        .values({"title": "D"})
        .returning(Books.id, Books.title_upper)
        .execute()
    )

    ((book_id, title_upper),) = rows
    assert book_id >= 100
    assert title_upper == "D"


def test_upsert(client: SyncPostgrestClient) -> None:
    (
        client.insert(Books)
        .values({"id": 1000, "title": "E", "isbn": "isbn-1000"})
        .on_conflict_do_update()
        .execute()
    )

    row = (
        client.insert(Books)
        .values({"id": 1000, "title": "F"})
        .on_conflict_do_update()
        .returning()
        .single()
        .execute()
    )
    assert (row.id, row.title, row.isbn) == (1000, "F", "isbn-1000")

    row = (
        client.insert(Books)
        .values({"title": "G", "isbn": "isbn-1000"})
        .on_conflict_do_update(Books.isbn)
        .returning()
        .single()
        .execute()
    )
    assert (row.id, row.title) == (1000, "G")

    ignored = (
        client.insert(Books)
        .values({"id": 1000, "title": "H"})
        .on_conflict_do_nothing()
        .returning()
        .execute()
    )
    assert ignored == []
    row = client.select(Books).where(Books.id.eq(1000)).single().execute()
    assert row.title == "G"


def test_update(client: SyncPostgrestClient) -> None:
    inserted = (
        client.insert(Books).values({"title": "I"}).returning().single().execute()
    )

    assert (
        client.update(Books)
        .values({"pages": 9})
        .where(Books.id == inserted.id)
        .execute()
        is None
    )

    rows = (
        client.update(Books)
        .values({"title": "J"})
        .where(Books.id == inserted.id)
        .returning()
        .execute()
    )
    assert [(row.title, row.pages) for row in rows] == [("J", 9)]


def test_writes_take_the_server_time(client: SyncPostgrestClient) -> None:
    inserted = (
        client.insert(Events)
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
            client.update(Events)
            .values({"happened_at": "now"})
            .where(Events.id == first.id)
            .returning()
            .single()
            .execute()
        )
        assert updated.happened_at > first.happened_at
    finally:
        client.delete(Events).where(
            Events.id.in_([row.id for row in inserted])
        ).execute()


def test_numeric_values_round_trip_exactly(
    client: SyncPostgrestClient,
) -> None:
    inserted = (
        client.insert(Prices)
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
            client.select(Prices)
            .where(Prices.id.in_(ids) & (Prices.amount < Decimal("1.00")))
            .execute()
        )
        average = (
            client.select(Prices.amount.avg())
            .where(Prices.id.in_(ids))
            .scalars()
            .single()
            .execute()
        )
        assert [row.id for row in cheap] == [second.id]
        assert average == Decimal("6.30")
    finally:
        client.delete(Prices).where(Prices.id.in_(ids)).execute()


def test_vector_values_round_trip(client: SyncPostgrestClient) -> None:
    inserted = (
        client.insert(Embeddings)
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
            client.select(Embeddings.id)
            .where(
                Embeddings.id.in_(ids)
                & (Embeddings.embedding == Vector([0.0, 1.0, 0.0]))
            )
            .scalars()
            .execute()
        )
        halves = (
            client.select(Embeddings.half)
            .where(Embeddings.id == first.id)
            .scalars()
            .single()
            .execute()
        )
        assert matching == [second.id]
        assert halves == [0.5, -0.25, 2.0]
        assert isinstance(halves, Vector)
    finally:
        client.delete(Embeddings).where(Embeddings.id.in_(ids)).execute()


def test_range_values_round_trip(client: SyncPostgrestClient) -> None:
    during = Range(
        datetime(2024, 1, 1, 9, tzinfo=UTC), datetime(2024, 1, 1, 17, tzinfo=UTC)
    )
    inserted = (
        client.insert(Bookings)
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
            client.select(Bookings.id)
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
            client.select(Bookings.id)
            .where(Bookings.id.in_(ids) & (Bookings.seats == Range[int].empty()))
            .scalars()
            .execute()
        )
        assert matching == [first.id]
        assert empty == [second.id]
    finally:
        client.delete(Bookings).where(Bookings.id.in_(ids)).execute()


def test_update_all_in_a_dry_run(client: SyncPostgrestClient) -> None:
    rows = (
        client.update(Books)
        .values({"pages": 1})
        .all()
        .dry_run()
        .returning()
        .order(Books.id)
        .execute()
    )
    assert [row.pages for row in rows] == [1, 1, 1]

    row = client.select(Books).where(Books.id.eq(1)).single().execute()
    assert row.pages == 412


def test_delete(client: SyncPostgrestClient) -> None:
    client.insert(Books).values({"title": "K"}, {"title": "L"}).execute()

    deleted = (
        client.delete(Books)
        .where(Books.title.in_(["K", "L"]))
        .returning()
        .order(Books.title)
        .execute()
    )
    assert [row.title for row in deleted] == ["K", "L"]
    assert client.select(Books).count().head().execute() == 3

    response = client.delete(Books).all().dry_run().count().execute()
    assert response == CountedResponse(None, 3)
    assert client.select(Books).count().head().execute() == 3


def test_an_empty_string_in_an_in_filter_is_not_an_empty_list(
    client: SyncPostgrestClient,
) -> None:
    client.insert(Books).values({"title": ""}, {"title": "Emma"}).execute()
    written = Books.id >= 100

    assert _titles(client, written & ~Books.title.in_([""])) == ["Emma"]
    assert _titles(client, written & Books.title.in_([""])) == [""]
    assert _titles(client, written & (~Books.title.in_([""]) | Books.id.eq(0))) == [
        "Emma"
    ]

    rows = (
        client.from_("books")
        .select("title")
        .gte("id", 100)
        .not_.in_("title", [""])
        .execute()
    )
    assert rows.data == [{"title": "Emma"}]


def test_an_empty_string_matches_inside_a_group(
    client: SyncPostgrestClient,
) -> None:
    client.insert(Books).values({"title": ""}, {"title": "Emma"}).execute()
    written = Books.id >= 100

    assert _titles(client, written & (Books.title.eq("") | Books.id.eq(0))) == [""]


def test_max_affected(client: SyncPostgrestClient) -> None:
    client.insert(Books).values({"title": "M"}, {"title": "M"}).execute()

    with pytest.raises(PostgrestAPIError) as error:
        client.delete(Books).where(Books.title == "M").max_affected(1).execute()
    assert error.value.code == "PGRST124"

    response = (
        client.delete(Books)
        .where(Books.title.eq("M"))
        .max_affected(2)
        .count()
        .execute()
    )
    assert response == CountedResponse(None, 2)


def test_dry_run_of_an_insert(client: SyncPostgrestClient) -> None:
    row = (
        client.insert(Books)
        .values({"title": "Ghost"})
        .returning()
        .single()
        .dry_run()
        .execute()
    )
    assert row.title == "Ghost"

    assert _count(client, Books.title == "Ghost") == 0


def test_request_options_apply(client: SyncPostgrestClient) -> None:
    rows = client.select(Books).retry(False).request_timeout(10).execute()

    assert len(rows) == 3


def test_an_error_answer_raises(client: SyncPostgrestClient) -> None:
    with pytest.raises(PostgrestAPIError) as error:
        client.select(Books).where(Books.title.raw("nonsense.x")).execute()

    assert error.value.status_code == 400


def _count(client: SyncPostgrestClient, filter: Filter[BooksRow]) -> int:
    return client.select(Books).where(filter).count().head().execute()


def _titles(client: SyncPostgrestClient, filter: Filter[BooksRow]) -> list[str]:
    return (
        client.select(Books.title).where(filter).order(Books.title).scalars().execute()
    )
