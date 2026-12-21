"""The generated modules at run time: rows written through a generated table
go out under their column names, function arguments are sent as JSON, and
responses decode into the generated models."""

from __future__ import annotations

import datetime
import decimal
import json
import uuid
from collections.abc import Callable
from typing import TYPE_CHECKING

from httpx import Client, MockTransport, Request, Response
from postgrest import Projection, SyncPostgrestClient
from supabase_utils.http.adapters.httpx import HttpxSession

from .goldens.hostile_schema import (
    Address,
    Checks,
    ChecksInsert,
    ChecksKind_,
    ChecksLevel,
    ChecksOptions,
    Class,
    ClassInsert,
    ClassRow,
    ClassUpdate,
    Functions_,
    Geo,
    Status,
)
from .goldens.supabase_schema import (
    BookPrices,
    Books,
    BooksRow,
    Functions,
    Mood,
    Profiles,
    ProfilesInsert,
    ProfilesRow,
    ProfilesSettings,
    ProfilesSettingsShortcutsItem,
    ProfilesStatus,
    ProfilesUpdate,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

Query = Callable[[SyncPostgrestClient], object]


def run(query: Query, response: object = None) -> tuple[Request, object]:
    """The request `query` sends, answered with `response`, and its result."""
    sent: list[Request] = []

    def handler(request: Request) -> Response:
        sent.append(request)
        return Response(200, json=response)

    with Client(transport=MockTransport(handler)) as http:
        result = query(
            SyncPostgrestClient(
                "https://example.com", http_session=HttpxSession(client=http)
            )
        )
    return sent[0], result


def send(query: Query, response: object = None) -> Request:
    return run(query, response)[0]


def body(request: Request) -> object:
    return json.loads(request.content)


def test_insert_sends_aliased_columns_under_their_names() -> None:
    row: ClassInsert = {
        "name": "Ada",
        "created_at": datetime.datetime(2024, 5, 1, 12, tzinfo=datetime.UTC),
        "victory_road_victory_road": "won",
        "victory_road": "lost",
        "n_2fa": True,
        "statuses": [Status.HAPPY, Status.SAY_HI],
        "address": Address.model_validate(
            {"class": "first", "geo": Geo(lat=decimal.Decimal("1.5"))}
        ),
    }

    request = send(lambda client: client.insert(Class).values(row).execute())

    assert request.url.path == "/class"
    assert body(request) == {
        "name": "Ada",
        "createdAt": "2024-05-01T12:00:00Z",
        "victory road": "won",
        "victory_road": "lost",
        "2fa": True,
        "statuses": ["happy", 'say "hi"'],
        "address": {"class": "first", "geo": {"lat": "1.5"}},
    }


def test_update_sends_aliased_columns_under_their_names() -> None:
    changes: ClassUpdate = {"datetime_": datetime.date(2024, 5, 1), "str_": None}

    request = send(
        lambda client: client.update(Class)
        .values(changes)
        .where(Class.victory_road_victory_road == "won")
        .execute()
    )

    assert body(request) == {"datetime": "2024-05-01", "str": None}
    assert request.url.params["victory road"] == "eq.won"


def test_writes_send_now_as_is() -> None:
    rows: list[ClassInsert] = [
        {"name": "Ada", "created_at": "now", "starts": "now"},
        {"name": "Grace", "created_at": "now", "datetime_": "now", "holidays": ["now"]},
    ]
    changes: ClassUpdate = {"created_at": "now"}

    inserted = send(lambda client: client.insert(Class).values(*rows).execute())
    updated = send(lambda client: client.update(Class).values(changes).all().execute())

    assert body(inserted) == [
        {"name": "Ada", "createdAt": "now", "starts": "now"},
        {"name": "Grace", "createdAt": "now", "datetime": "now", "holidays": ["now"]},
    ]
    assert body(updated) == {"createdAt": "now"}


def test_json_values_are_sent_as_given() -> None:
    settings: dict[str, list[str]] = {"tags": ["a", "b"]}
    layers: list[dict[str, list[str]]] = [settings]
    read: list[JsonValue] = [{"tags": ["a", "b"]}, None]
    row: ClassInsert = {
        "name": "Ada",
        "created_at": "now",
        "json_": settings,
        "layers": layers,
    }
    changes: ClassUpdate = {"json_": ("a", 1), "layers": read}

    inserted = send(lambda client: client.insert(Class).values(row).execute())
    updated = send(lambda client: client.update(Class).values(changes).all().execute())
    called = send(
        lambda client: client.rpc(
            Functions_.merge_settings(settings=settings, layers=layers)
        ).execute()
    )

    assert body(inserted) == {
        "name": "Ada",
        "createdAt": "now",
        "json": {"tags": ["a", "b"]},
        "layers": [{"tags": ["a", "b"]}],
    }
    assert body(updated) == {"json": ["a", 1], "layers": [{"tags": ["a", "b"]}, None]}
    assert body(called) == {
        "settings": {"tags": ["a", "b"]},
        "layers": [{"tags": ["a", "b"]}],
    }


def test_select_decodes_columns_into_the_row_model() -> None:
    record = {
        "2fa": False,
        "Name": None,
        "createdAt": "2024-05-01T12:00:00+00:00",
        "from": 7,
        "id": "6f1b6c1e-1d2f-4e8b-9a43-6b3c2f0a7d11",
        "name": "Ada",
        "schema": "s",
        "статус": "very-happy",
        "statuses": ["2nd"],
        "amounts": [1.25, "Infinity"],
        "owner": "16384",
        "ip": "192.168.0.1/24",
        "search": "'dune':1",
    }

    request, rows = run(lambda client: client.select(Class).execute(), [record])

    row = ClassRow.model_validate(record)
    assert request.url.params["select"] == "*"
    assert rows == [row]
    assert row.from_ == 7
    assert row.id == uuid.UUID("6f1b6c1e-1d2f-4e8b-9a43-6b3c2f0a7d11")
    assert row.статус is Status.VERY_HAPPY
    assert row.statuses == [Status.N_2ND]
    assert row.amounts is not None
    assert row.amounts[0] == decimal.Decimal("1.25")
    assert row.amounts[1].is_infinite()
    assert row.owner == 16384
    assert row.ip == "192.168.0.1/24"
    assert row.search == "'dune':1"


def test_select_decodes_the_infinities_as_the_max_and_min() -> None:
    record = {
        "2fa": False,
        "createdAt": "infinity",
        "from": 7,
        "id": "6f1b6c1e-1d2f-4e8b-9a43-6b3c2f0a7d11",
        "name": "Ada",
        "schema": "s",
        "статус": "very-happy",
        "datetime": "-infinity",
        "holidays": ["infinity"],
    }

    _, rows = run(lambda client: client.select(Class).execute(), [record])

    row = ClassRow.model_validate(record)
    assert rows == [row]
    assert row.created_at == datetime.datetime.max.replace(tzinfo=datetime.UTC)
    assert row.datetime_ == datetime.date.min
    assert row.holidays == [datetime.date.max]


def test_writes_send_the_infinities_and_values_read_from_them() -> None:
    read = ClassRow.model_validate(
        {
            "2fa": False,
            "createdAt": "infinity",
            "from": 7,
            "id": "6f1b6c1e-1d2f-4e8b-9a43-6b3c2f0a7d11",
            "name": "Ada",
            "schema": "s",
            "статус": "very-happy",
        }
    )
    changes: ClassUpdate = {
        "created_at": read.created_at,
        "datetime_": "-infinity",
        "holidays": [datetime.date.max],
    }

    request = send(lambda client: client.update(Class).values(changes).all().execute())

    assert body(request) == {
        "createdAt": "infinity",
        "datetime": "-infinity",
        "holidays": ["9999-12-31"],
    }


def test_a_computed_field_decodes_through_its_type() -> None:
    _, rows = run(
        lambda client: client.select(Class.scores).execute(),
        [{"scores": [2.5, "Infinity"]}],
    )

    assert rows == [([decimal.Decimal("2.5"), decimal.Decimal("Infinity")],)]


def test_a_projection_declares_a_numeric_as_a_decimal() -> None:
    class PriceTag(Projection[BookPrices]):
        id: int
        price: decimal.Decimal | None

    request, rows = run(
        lambda client: client.select(PriceTag).execute(), [{"id": 1, "price": 9.5}]
    )

    assert request.url.params["select"] == "id,price"
    assert rows == [PriceTag(id=1, price=decimal.Decimal("9.5"))]


def test_numeric_values_are_sent_as_their_exact_text() -> None:
    inserted = send(
        lambda client: client.insert(BookPrices)
        .values({"id": 1, "price": decimal.Decimal("12.50")})
        .execute()
    )
    written_nan = send(
        lambda client: client.update(BookPrices)
        .values({"price": decimal.Decimal("NaN")})
        .all()
        .execute()
    )
    filtered = send(
        lambda client: client.rpc(
            Functions.search_books(
                query="dune", max_price=decimal.Decimal("9.90"), read_only=True
            )
        )
        .where(Books.price > decimal.Decimal("0.10"))
        .execute(),
        [],
    )
    called = send(
        lambda client: client.rpc(
            Functions.search_books(query="dune", max_price=decimal.Decimal("9.90"))
        ).execute(),
        [],
    )

    assert body(inserted) == {"id": 1, "price": "12.50"}
    assert body(written_nan) == {"price": "NaN"}
    assert filtered.url.params["max_price"] == "9.90"
    assert filtered.url.params["price"] == "gt.0.10"
    assert body(called) == {"query": "dune", "max_price": "9.90"}


def test_a_key_is_never_the_name_of_another_column() -> None:
    changes: ClassUpdate = {"table_": "kept"}

    request = send(lambda client: client.update(Class).values(changes).all().execute())

    assert body(request) == {"table_": "kept"}


def test_function_arguments_are_sent_as_json() -> None:
    request = send(
        lambda client: client.rpc(
            Functions_.search_with_payload_and_place_and_status_and_when(
                payload=b"ab",
                place=Address.model_validate({"class": "first"}),
                status=Status.BACK_SLASH,
                when=datetime.datetime(2024, 5, 1, tzinfo=datetime.UTC),
            )
        ).execute()
    )

    assert request.url.path == "/rpc/search"
    assert body(request) == {
        "payload": "\\x6162",
        "place": {"street": None, "class": "first", "geo": None, "moved_on": None},
        "status": "back\\slash",
        "when": "2024-05-01T00:00:00+00:00",
    }


def test_optional_arguments_left_out_are_not_sent() -> None:
    request = send(
        lambda client: client.rpc(
            Functions_.search_with_arguments_and_from_and_ids_and_limit_and_read_only_and_type(
                arguments_="a",
                type_="t",
                ids=[uuid.UUID(int=1)],
                read_only_=False,
            )
        ).execute(),
        [],
    )

    assert body(request) == {
        "arguments": "a",
        "type": "t",
        "ids": ["00000000-0000-0000-0000-000000000001"],
        "read_only": False,
    }


def test_read_only_call_is_a_get() -> None:
    request = send(
        lambda client: client.rpc(
            Functions.search_books(query="dune", mood=Mood.VERY_HAPPY, read_only=True)
        )
        .where(Books.in_print.eq(True))
        .execute(),
        [],
    )

    assert request.method == "GET"
    assert request.url.params["query"] == "dune"
    assert request.url.params["mood"] == "very happy"
    assert request.url.params["in_print"] == "eq.true"


BOOK = {
    "author_id": 1,
    "cover_image": "\\xff00",
    "created_at": "2024-05-01T12:00:00+00:00",
    "id": 7,
    "in_print": True,
    "title": "Dune",
}


def test_select_decodes_bytea_into_bytes() -> None:
    _, rows = run(lambda client: client.select(Books).execute(), [BOOK])

    assert rows == [BooksRow.model_validate(BOOK)]
    assert BooksRow.model_validate(BOOK).cover_image == b"\xff\x00"


def test_a_row_argument_sends_bytea_in_the_hex_form() -> None:
    book = BooksRow.model_validate(BOOK)

    request = send(
        lambda client: client.rpc(Functions.mood_or_default(book=book)).execute(),
        "happy",
    )

    sent = body(request)
    assert isinstance(sent, dict)
    assert sent["book"]["cover_image"] == "\\xff00"


PROFILE = {
    "id": 1,
    "status": "on hold",
    "settings": {
        "theme": "dark",
        "notifications": {"email": True},
        "shortcuts": [{"key": "k", "action": "open"}],
        "beta": {"enabled": True},
    },
}


def test_select_decodes_check_constraints_into_their_types() -> None:
    _, rows = run(lambda client: client.select(Profiles).execute(), [PROFILE])

    row = ProfilesRow.model_validate(PROFILE)
    assert rows == [row]
    assert row.status is ProfilesStatus.ON_HOLD
    assert row.settings is not None
    assert row.settings.theme == "dark"
    assert row.settings.font_size is None
    assert row.settings.notifications is not None
    assert row.settings.notifications.email
    assert row.settings.shortcuts == [
        ProfilesSettingsShortcutsItem(key="k", action="open")
    ]
    assert row.settings.model_extra == {"beta": {"enabled": True}}


def test_a_selected_json_schema_column_decodes_into_its_model() -> None:
    _, rows = run(
        lambda client: client.select(Profiles.settings).execute(),
        [{"settings": PROFILE["settings"]}],
    )

    assert rows == [(ProfilesSettings.model_validate(PROFILE["settings"]),)]


def test_json_schema_objects_are_written_as_given() -> None:
    row: ProfilesInsert = {
        "status": ProfilesStatus.SUSPENDED,
        "settings": {"theme": "light", "shortcuts": [{"key": "s", "action": "save"}]},
    }
    read = ProfilesRow.model_validate(PROFILE).settings
    changes: ProfilesUpdate = {"settings": read}

    inserted = send(lambda client: client.insert(Profiles).values(row).execute())
    updated = send(
        lambda client: client.update(Profiles).values(changes).all().execute()
    )

    assert body(inserted) == {
        "status": "suspended",
        "settings": {"theme": "light", "shortcuts": [{"key": "s", "action": "save"}]},
    }
    assert body(updated) == {"settings": PROFILE["settings"]}


def test_a_json_schema_model_leaves_out_a_none_its_schema_does_not_allow() -> None:
    changes: ProfilesUpdate = {
        "settings": ProfilesSettings(theme="dark", font_size=None)
    }
    row = ProfilesRow.model_validate(PROFILE)

    request = send(
        lambda client: client.update(Profiles).values(changes).all().execute()
    )

    assert body(request) == {"settings": {"theme": "dark"}}
    assert row.model_dump(mode="json", by_alias=True)["settings"] == {
        "theme": "dark",
        "notifications": {"email": True, "digest": None},
        "shortcuts": [{"key": "k", "action": "open"}],
        "extra": None,
        "beta": {"enabled": True},
    }


def test_json_schema_properties_are_sent_under_their_names() -> None:
    row: ChecksInsert = {
        "kind": ChecksKind_.ONLY,
        "level": ChecksLevel.SAY_HI,
        "nickname": "n",
        "size": "s",
        "strict": None,
        "options": {
            "class_": "first",
            "it_s": 1,
            "str_": 2**53 + 1,
            "dict_": {"deep": [[{"x": None}]]},
            "mood": "Mapping",
            "maybe": None,
        },
    }

    request = send(lambda client: client.insert(Checks).values(row).execute())
    options = ChecksOptions.model_validate(
        {"class": "first", "str": 2**53 + 1, "dict": {}, "maybe": {"n": "x"}}
    )

    sent = body(request)
    assert isinstance(sent, dict)
    assert sent["level"] == 'say "hi"'
    assert sent["options"] == {
        "class": "first",
        "it's": 1,
        "str": 2**53 + 1,
        "dict": {"deep": [[{"x": None}]]},
        "mood": "Mapping",
        "maybe": None,
    }
    assert options.class_ == "first"
    assert options.str_ == 2**53 + 1
    assert options.maybe is not None
