from collections.abc import AsyncIterable
from typing import Any, assert_type

import pytest
from httpx import AsyncClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import AsyncHttpIO
from supabase_utils.http.request import Request, Response
from supabase_utils.types import JSON, JSONParser
from yarl import URL

from postgrest.request_builder import (
    APIResponse,
    ExplainRequestBuilder,
    MaybeSingleRequestBuilder,
    MutationRequestBuilder,
    PostgrestRequest,
    QueryRequestBuilder,
    RequestBuilder,
    SingleAPIResponse,
    SingleRequestBuilder,
    TextAPIResponse,
    TextRequestBuilder,
)
from postgrest.types import CountMethod, Mutation, ReturnMethod, TextSearchType


def accept_header(request: PostgrestRequest) -> str | None:
    return request.finalize(URL("/"), Headers.empty()).headers.get("accept")


@pytest.fixture
async def request_builder() -> AsyncIterable[RequestBuilder[AsyncHttpIO]]:
    async with AsyncClient() as client:
        yield RequestBuilder(
            executor=AsyncHttpIO(session=AsyncHttpxSession(client=client)),
            base_url=URL("/example_table"),
            default_headers=Headers.empty(),
        )


class TestSelect:
    def test_select(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.select("col1", "col2")

        assert builder.request.query["select"] == "col1,col2"
        assert builder.request.headers.get("prefer") is None
        assert builder.request.method == "GET"
        assert builder.request.body == {}

    def test_select_with_count(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.select(count=CountMethod.EXACT)

        assert builder.request.query["select"] == "*"
        assert builder.request.headers["prefer"] == "count=exact"
        assert builder.request.method == "GET"
        assert builder.request.body == {}

    def test_select_with_head(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.select("col1", "col2", head=True)

        assert builder.request.query.get("select") == "col1,col2"
        assert builder.request.headers.get("prefer") is None
        assert builder.request.method == "HEAD"
        assert builder.request.body == {}

    def test_select_as_csv(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.select("*").csv()

        assert accept_header(builder.request) == "text/csv"
        assert isinstance(builder, TextRequestBuilder)


class TestInsert:
    def test_insert(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.insert({"key1": "val1"})

        assert builder.request.headers.get_list("prefer") == ["return=representation"]
        assert builder.request.method == "POST"
        assert builder.request.body == {"key1": "val1"}

    def test_insert_with_count(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}, count=CountMethod.EXACT)

        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "count=exact",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == {"key1": "val1"}

    def test_insert_with_upsert(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}, upsert=True)

        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "resolution=merge-duplicates",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == {"key1": "val1"}

    def test_upsert_with_default_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.upsert([{"key1": "val1"}], default_to_null=False)
        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "resolution=merge-duplicates",
            "missing=default",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == [{"key1": "val1"}]
        assert builder.request.query.get("columns") == '"key1"'

    def test_bulk_insert_using_default(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert(
            [{"key1": "val1", "key2": "val2"}, {"key3": "val3"}], default_to_null=False
        )
        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "missing=default",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == [
            {"key1": "val1", "key2": "val2"},
            {"key3": "val3"},
        ]
        assert set(builder.request.query["columns"].split(",")) == {
            '"key1"',
            '"key2"',
            '"key3"',
        }

    @pytest.mark.parametrize("rows", [[], [{}]])
    def test_bulk_insert_without_columns(
        self, request_builder: RequestBuilder[AsyncHttpIO], rows: list[dict[str, str]]
    ) -> None:
        builder = request_builder.insert(rows)
        assert builder.request.method == "POST"
        assert builder.request.body == rows
        assert builder.request.query.get("columns") is None

    def test_upsert(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.upsert({"key1": "val1"})

        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "resolution=merge-duplicates",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == {"key1": "val1"}

    def test_insert_with_select(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}).select("id", "key1")

        assert builder.request.query["select"] == "id,key1"
        assert builder.request.headers.get_list("prefer") == ["return=representation"]

    def test_insert_with_select_forces_representation(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert(
            {"key1": "val1"}, returning=ReturnMethod.MINIMAL
        ).select("id")

        assert builder.request.query["select"] == "id"
        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
        ]

    def test_insert_with_select_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}).select("id").single()

        assert isinstance(builder, SingleRequestBuilder)
        assert builder.request.query["select"] == "id"
        assert accept_header(builder.request) == "application/vnd.pgrst.object+json"
        assert builder.request.headers.get_list("prefer") == ["return=representation"]
        assert builder.request.method == "POST"

    def test_insert_with_select_maybe_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}).select("id").maybe_single()

        assert isinstance(builder, MaybeSingleRequestBuilder)
        assert builder.request.query["select"] == "id"
        assert accept_header(builder.request) == "application/vnd.pgrst.object+json"
        assert builder.request.method == "POST"

    def test_upsert_with_select_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.upsert({"key1": "val1"}).select("id").single()

        assert isinstance(builder, SingleRequestBuilder)
        assert builder.request.query["select"] == "id"
        assert accept_header(builder.request) == "application/vnd.pgrst.object+json"
        assert builder.request.method == "POST"

    def test_insert_rejects_filters_and_transforms(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"})

        assert_type(builder, QueryRequestBuilder[AsyncHttpIO])
        with pytest.raises(AttributeError):
            builder.eq("id", 1)  # pyrefly: ignore[missing-attribute]
        with pytest.raises(AttributeError):
            builder.order("id")  # pyrefly: ignore[missing-attribute]

    def test_upsert_rejects_filters_and_transforms(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.upsert({"key1": "val1"})

        assert_type(builder, QueryRequestBuilder[AsyncHttpIO])
        with pytest.raises(AttributeError):
            builder.eq("id", 1)  # pyrefly: ignore[missing-attribute]
        with pytest.raises(AttributeError):
            builder.limit(1)  # pyrefly: ignore[missing-attribute]

    def test_insert_with_csv(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}).csv()

        assert isinstance(builder, TextRequestBuilder)
        assert accept_header(builder.request) == "text/csv"
        assert builder.request.method == "POST"

    def test_insert_with_explain(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.insert({"key1": "val1"}).explain()

        assert isinstance(builder, ExplainRequestBuilder)
        assert accept_header(builder.request) == (
            "application/vnd.pgrst.plan+text; options="
        )
        assert builder.request.method == "POST"

    def test_bulk_upsert_with_default(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.upsert(
            [{"key1": "val1", "key2": "val2"}, {"key3": "val3"}], default_to_null=False
        )
        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "resolution=merge-duplicates",
            "missing=default",
        ]
        assert builder.request.method == "POST"
        assert builder.request.body == [
            {"key1": "val1", "key2": "val2"},
            {"key3": "val3"},
        ]
        assert set(builder.request.query["columns"].split(",")) == {
            '"key1"',
            '"key2"',
            '"key3"',
        }

    @pytest.mark.parametrize("rows", [[], [{}]])
    def test_bulk_upsert_without_columns(
        self, request_builder: RequestBuilder[AsyncHttpIO], rows: list[dict[str, str]]
    ) -> None:
        builder = request_builder.upsert(rows, on_conflict="id")
        assert builder.request.method == "POST"
        assert builder.request.body == rows
        assert builder.request.query.get("columns") is None
        assert builder.request.query.get("on_conflict") == "id"


class TestUpdate:
    def test_update(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.update({"key1": "val1"})

        assert_type(builder, MutationRequestBuilder[AsyncHttpIO])
        assert builder.request.headers.get_list("prefer") == ["return=representation"]
        assert builder.request.method == "PATCH"
        assert builder.request.body == {"key1": "val1"}
        assert builder.request.filter_required_by is Mutation.UPDATE

    def test_update_with_count(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.update({"key1": "val1"}, count=CountMethod.EXACT)

        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "count=exact",
        ]
        assert builder.request.method == "PATCH"
        assert builder.request.body == {"key1": "val1"}

    def test_update_with_max_affected(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.update({"key1": "val1"}).max_affected(5)

        assert "handling=strict" in builder.request.headers["prefer"]
        assert "max-affected=5" in builder.request.headers["prefer"]
        assert "return=representation" in builder.request.headers["prefer"]
        assert builder.request.method == "PATCH"
        assert builder.request.body == {"key1": "val1"}
        assert builder.request.filter_required_by is Mutation.UPDATE

    def test_update_with_select(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.update({"key1": "val1"}).eq("id", 1).select("id")

        assert builder.request.query["id"] == "eq.1"
        assert builder.request.query["select"] == "id"
        assert builder.request.filter_required_by is None

    def test_update_with_select_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.update({"key1": "val1"}).eq("id", 1).select().single()

        assert isinstance(builder, SingleRequestBuilder)
        assert builder.request.query["id"] == "eq.1"
        assert accept_header(builder.request) == "application/vnd.pgrst.object+json"
        assert builder.request.method == "PATCH"

    def test_update_with_order_and_limit(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.update({"key1": "val1"}).order("id").limit(1)

        assert builder.request.query["order"] == "id.asc"
        assert builder.request.query["limit"] == "1"
        assert builder.request.method == "PATCH"
        assert builder.request.filter_required_by is Mutation.UPDATE

    def test_update_all(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.update({"key1": "val1"}).all()

        assert builder.request.filter_required_by is None
        assert len(builder.request.query) == 0
        assert builder.request.method == "PATCH"
        assert builder.request.body == {"key1": "val1"}


class TestDelete:
    def test_delete(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.delete()

        assert_type(builder, MutationRequestBuilder[AsyncHttpIO])
        assert builder.request.headers.get_list("prefer") == ["return=representation"]
        assert builder.request.method == "DELETE"
        assert builder.request.body == {}
        assert builder.request.filter_required_by is Mutation.DELETE

    def test_delete_with_count(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.delete(count=CountMethod.EXACT)

        assert builder.request.headers.get_list("prefer") == [
            "return=representation",
            "count=exact",
        ]
        assert builder.request.method == "DELETE"
        assert builder.request.body == {}

    def test_delete_with_max_affected(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.delete().max_affected(10)

        assert "handling=strict" in builder.request.headers["prefer"]
        assert "max-affected=10" in builder.request.headers["prefer"]
        assert "return=representation" in builder.request.headers["prefer"]
        assert builder.request.method == "DELETE"
        assert builder.request.body == {}
        assert builder.request.filter_required_by is Mutation.DELETE

    def test_delete_with_select(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.delete().eq("id", 1).select("id")

        assert builder.request.query["id"] == "eq.1"
        assert builder.request.query["select"] == "id"
        assert builder.request.filter_required_by is None

    def test_delete_with_select_single(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.delete().eq("id", 1).select("id").single()

        assert isinstance(builder, SingleRequestBuilder)
        assert builder.request.query["id"] == "eq.1"
        assert accept_header(builder.request) == "application/vnd.pgrst.object+json"
        assert builder.request.method == "DELETE"

    def test_delete_all(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.delete().all()

        assert builder.request.filter_required_by is None
        assert len(builder.request.query) == 0
        assert builder.request.method == "DELETE"
        assert builder.request.body == {}


class TestTextSearch:
    @pytest.mark.parametrize("mode", [None, *TextSearchType])
    def test_text_search_allows_filters_and_modifiers(
        self, request_builder: RequestBuilder[AsyncHttpIO], mode: TextSearchType | None
    ) -> None:
        builder = (
            request_builder.select("id")
            .text_search("content", "python", type=mode, config="english")
            .eq("published", True)
            .order("id")
            .limit(10)
        )

        operator = {
            None: "fts",
            TextSearchType.PLAIN: "plfts",
            TextSearchType.PHRASE: "phfts",
            TextSearchType.WEB_SEARCH: "wfts",
        }[mode]
        assert builder.request.query["content"] == f"{operator}(english).python"
        assert builder.request.query["published"] == "eq.true"
        assert builder.request.query["order"] == "id.asc"
        assert builder.request.query["limit"] == "10"
        assert builder.request.query["select"] == "id"

    @pytest.mark.parametrize(
        ("mode", "operator"),
        [
            (None, "fts"),
            (TextSearchType.PLAIN, "plfts"),
            (TextSearchType.PHRASE, "phfts"),
            (TextSearchType.WEB_SEARCH, "wfts"),
        ],
    )
    @pytest.mark.parametrize("config", [None, "english"])
    @pytest.mark.parametrize("negate", [False, True])
    def test_negation_is_applied_only_to_text_search(
        self,
        request_builder: RequestBuilder[AsyncHttpIO],
        mode: TextSearchType | None,
        operator: str,
        config: str | None,
        negate: bool,
    ) -> None:
        selected = request_builder.select("content")
        if negate:
            selected = selected.not_

        builder = selected.text_search("content", "fat cat", type=mode, config=config)

        expected_operator = ("not." if negate else "") + operator
        if config:
            expected_operator += f"({config})"
        assert builder.request.query["content"] == f"{expected_operator}.fat cat"
        assert builder.eq("published", "true").request.query["published"] == "eq.true"

    def test_text_search(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.select("catchphrase").text_search(
            "catchphrase",
            "'fat' & 'cat'",
            type=TextSearchType.PLAIN,
            config="english",
        )
        assert builder.request.query.get("select") == "catchphrase"
        assert (
            builder.request.query.get("catchphrase") == "plfts(english).'fat' & 'cat'"
        )

    def test_text_search_accepts_the_value_of_a_type(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.select("*").text_search(
            "content",
            "cat",
            type="web_search",  # pyrefly: ignore[bad-argument-type]
        )

        assert builder.request.query["content"] == "wfts.cat"

    def test_text_search_rejects_an_unknown_type(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        with pytest.raises(ValueError, match="websearch"):
            request_builder.select("*").text_search(
                "content",
                "cat",
                type="websearch",  # pyrefly: ignore[bad-argument-type]
            )


class TestExplain:
    def test_explain_plain(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.select("*").explain()
        assert builder.request.query["select"] == "*"
        assert accept_header(builder.request) == (
            "application/vnd.pgrst.plan+text; options="
        )

    def test_explain_options(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.select("*").explain(
            analyze=True,
            verbose=True,
            buffers=True,
            settings=False,
            wal=True,
            format="json",
        )
        assert builder.request.query["select"] == "*"
        assert accept_header(builder.request) == (
            "application/vnd.pgrst.plan+json; options=analyze|verbose|buffers|wal"
        )


class TestOrder:
    def test_order(self, request_builder: RequestBuilder[AsyncHttpIO]) -> None:
        builder = request_builder.select().order("country_name", desc=True)
        assert builder.request.query.get("select") == "*"
        assert builder.request.query.get("order") == "country_name.desc"

    def test_multiple_orders(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = (
            request_builder.select()
            .order("country_name", desc=True)
            .order("iso", desc=True)
        )
        assert builder.request.query.get("select") == "*"
        assert builder.request.query.get_list("order") == [
            "country_name.desc",
            "iso.desc",
        ]

    def test_multiple_orders_on_foreign_table(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        foreign_table = "cities"
        builder = (
            request_builder.select()
            .order("city_name", desc=True, foreign_table=foreign_table)
            .order("id", desc=True, foreign_table=foreign_table)
        )
        assert builder.request.query.get("select") == "*"
        assert builder.request.query.get_list("cities.order") == [
            "city_name.desc",
            "id.desc",
        ]


class TestRange:
    def test_range_on_own_table(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        builder = request_builder.select("*").range(0, 1)
        assert builder.request.query["select"] == "*"
        assert builder.request.query["limit"] == "2"
        assert builder.request.query["offset"] == "0"

    def test_range_on_foreign_table(
        self, request_builder: RequestBuilder[AsyncHttpIO]
    ) -> None:
        foreign_table = "cities"
        builder = request_builder.select("*").range(1, 2, foreign_table)
        assert builder.request.query["select"] == "*"
        assert builder.request.query[f"{foreign_table}.limit"] == "2"
        assert builder.request.query[f"{foreign_table}.offset"] == "1"


@pytest.fixture
def csv_api_response() -> str:
    return "id,name\n1,foo\n"


@pytest.fixture
def api_response_with_error() -> dict[str, Any]:
    return {
        "message": "Route GET:/countries?select=%2A not found",
        "error": "Not Found",
        "statusCode": 404,
    }


@pytest.fixture
def api_response() -> list[dict[str, JSON]]:
    return [
        {
            "id": 1,
            "name": "Bonaire, Sint Eustatius and Saba",
            "iso2": "BQ",
            "iso3": "BES",
            "local_name": None,
            "continent": None,
        },
        {
            "id": 2,
            "name": "Curaçao",
            "iso2": "CW",
            "iso3": "CUW",
            "local_name": None,
            "continent": None,
        },
    ]


@pytest.fixture
def single_api_response() -> dict[str, JSON]:
    return {
        "id": 1,
        "name": "Bonaire, Sint Eustatius and Saba",
        "iso2": "BQ",
        "iso3": "BES",
        "local_name": None,
        "continent": None,
    }


@pytest.fixture
def content_range_header_with_count() -> str:
    return "0-1/2"


@pytest.fixture
def content_range_header_without_count() -> str:
    return "0-1"


@pytest.fixture
def prefer_header_with_count() -> str:
    return "count=exact"


@pytest.fixture
def prefer_header_without_count() -> str:
    return "random prefer header"


@pytest.fixture
def request_response_without_prefer_header() -> Response:
    return Response(
        status_code=200,
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            content=None,
            headers=Headers.empty(),
            delay=None,
        ),
        content=b"",
        headers=Headers.empty(),
    )


@pytest.fixture
def request_response_with_prefer_header_without_count(
    prefer_header_without_count: str,
) -> Response:
    return Response(
        status_code=200,
        headers=Headers.empty(),
        content=b"",
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            headers=Headers.from_mapping({"prefer": prefer_header_without_count}),
            content=None,
            delay=None,
        ),
    )


@pytest.fixture
def request_response_with_prefer_header_with_count_and_content_range(
    prefer_header_with_count: str, content_range_header_with_count: str
) -> Response:
    return Response(
        status_code=200,
        headers=Headers.from_mapping(
            {"content-range": content_range_header_with_count}
        ),
        content=b"",
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            headers=Headers.from_mapping({"prefer": prefer_header_with_count}),
            content=None,
            delay=None,
        ),
    )


@pytest.fixture
def request_response_with_data(
    prefer_header_with_count: str,
    content_range_header_with_count: str,
    api_response: list[dict[str, JSON]],
) -> Response:
    return Response(
        status_code=200,
        headers=Headers.from_mapping(
            {"content-range": content_range_header_with_count}
        ),
        content=JSONParser.dump_json(api_response),
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            headers=Headers.from_mapping({"prefer": prefer_header_with_count}),
            content=None,
            delay=None,
        ),
    )


@pytest.fixture
def request_response_with_single_data(
    prefer_header_with_count: str,
    content_range_header_with_count: str,
    single_api_response: dict[str, JSON],
) -> Response:
    return Response(
        status_code=200,
        headers=Headers.from_mapping(
            {"content-range": content_range_header_with_count}
        ),
        content=JSONParser.dump_json(single_api_response),
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            headers=Headers.from_mapping({"prefer": prefer_header_with_count}),
            content=None,
            delay=None,
        ),
    )


@pytest.fixture
def request_response_with_csv_data(csv_api_response: str) -> Response:
    return Response(
        status_code=200,
        content=csv_api_response.encode("utf-8"),
        headers=Headers.empty(),
        request=Request(
            method="GET",
            url=URL("http://example.com"),
            headers=Headers.empty(),
            content=None,
            delay=None,
        ),
    )


class TestApiResponse:
    def test_parses_valid_response_only_data(
        self, api_response: list[dict[str, JSON]]
    ) -> None:
        result = APIResponse(data=api_response)
        assert result.data == api_response

    def test_parses_valid_response_data_and_count(
        self, api_response: list[dict[str, JSON]]
    ) -> None:
        count = len(api_response)
        result = APIResponse(data=api_response, count=count)
        assert result.data == api_response
        assert result.count == count

    def test_get_count_from_content_range_header_with_count(
        self, content_range_header_with_count: str
    ) -> None:
        assert (
            APIResponse._get_count_from_content_range_header(
                content_range_header_with_count
            )
            == 2
        )

    def test_get_count_from_content_range_header_without_count(
        self, content_range_header_without_count: str
    ) -> None:
        assert (
            APIResponse._get_count_from_content_range_header(
                content_range_header_without_count
            )
            is None
        )

    def test_is_count_in_prefer_header_true(
        self, prefer_header_with_count: str
    ) -> None:
        assert APIResponse._is_count_in_prefer_header(prefer_header_with_count)

    def test_is_count_in_prefer_header_false(
        self, prefer_header_without_count: str
    ) -> None:
        assert not APIResponse._is_count_in_prefer_header(prefer_header_without_count)

    def test_get_count_from_http_request_response_without_prefer_header(
        self, request_response_without_prefer_header: Response
    ) -> None:
        assert (
            APIResponse._get_count_from_http_request_response(
                request_response_without_prefer_header
            )
            is None
        )

    def test_get_count_from_http_request_response_with_prefer_header_without_count(
        self, request_response_with_prefer_header_without_count: Response
    ) -> None:
        assert (
            APIResponse._get_count_from_http_request_response(
                request_response_with_prefer_header_without_count
            )
            is None
        )

    def test_get_count_from_http_request_response_with_count_and_content_range(
        self, request_response_with_prefer_header_with_count_and_content_range: Response
    ) -> None:
        assert (
            APIResponse._get_count_from_http_request_response(
                request_response_with_prefer_header_with_count_and_content_range
            )
            == 2
        )

    def test_from_http_request_response_constructor(
        self, request_response_with_data: Response, api_response: list[dict[str, Any]]
    ) -> None:
        result = APIResponse.from_http_request_response(request_response_with_data)
        assert result.data == api_response
        assert result.count == 2

    def test_single_from_http_request_response_constructor(
        self,
        request_response_with_single_data: Response,
        single_api_response: dict[str, Any],
    ) -> None:
        result = SingleAPIResponse.from_http_request_response(
            request_response_with_single_data
        )
        assert isinstance(result.data, dict)
        assert result.data == single_api_response
        assert result.count == 2

    def test_text_from_http_request_response_constructor(
        self, request_response_with_csv_data: Response, csv_api_response: str
    ) -> None:
        result = TextAPIResponse.from_http_request_response(
            request_response_with_csv_data
        )
        assert result.data == csv_api_response
        assert result.count is None
