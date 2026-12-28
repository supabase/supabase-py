import json
from collections.abc import Callable
from typing import Any

import pytest
from httpx import Request, Response

from storage3 import StorageAPIError, StorageError

from .utils import call_with_client, use_async

VectorAction = Callable[[Any], Any]

GET_ACTIONS: dict[str, VectorAction] = {
    "get_bucket": lambda client: client.vectors().get_bucket("catalog"),
    "get_index": lambda client: client.vectors().from_("catalog").get_index("products"),
}


def _error(status: int, code: str) -> Callable[[Request], Response]:
    def handler(request: Request) -> Response:
        return Response(
            status,
            json={"statusCode": "404", "code": code, "error": code, "message": code},
            request=request,
        )

    return handler


@use_async
@pytest.mark.parametrize("action", GET_ACTIONS.values(), ids=GET_ACTIONS.keys())
async def test_get_returns_none_when_not_found(
    use_async: bool, action: VectorAction
) -> None:
    result = await call_with_client(use_async, _error(400, "NotFoundException"), action)

    assert result is None


@use_async
@pytest.mark.parametrize("action", GET_ACTIONS.values(), ids=GET_ACTIONS.keys())
@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "InvalidJWT"), (400, "InvalidRequest"), (500, "InternalError")],
)
async def test_get_raises_for_other_errors(
    use_async: bool, action: VectorAction, status: int, code: str
) -> None:
    with pytest.raises(StorageAPIError) as exc_info:
        await call_with_client(use_async, _error(status, code), action)

    assert exc_info.value.code == code
    assert exc_info.value.status_code == status


def _token_pages_handler(
    items_key: str, bodies: list[dict[str, Any]]
) -> Callable[[Request], Response]:
    pages: dict[str | None, dict[str, Any]] = {
        None: {items_key: [], "nextToken": "page-2"},
        "page-2": {items_key: [], "nextToken": "page-3"},
        "page-3": {items_key: []},
    }

    def handler(request: Request) -> Response:
        body = json.loads(request.content)
        bodies.append(body)
        return Response(200, json=pages[body.get("nextToken")], request=request)

    return handler


PageCall = Callable[[Any], Any]

PAGE_CALLS: dict[str, tuple[str, PageCall]] = {
    "bucket_pages": (
        "vectorBuckets",
        lambda client: client.vectors().bucket_pages(prefix="cat", max_results=1),
    ),
    "index_pages": (
        "indexes",
        lambda client: client.vectors()
        .from_("catalog")
        .index_pages(prefix="prod", max_results=1),
    ),
    "pages": (
        "vectors",
        lambda client: client.vectors()
        .from_("catalog")
        .index("products")
        .pages(max_results=1, segment_count=2, segment_index=1),
    ),
}


def _collect(use_async: bool, call: PageCall) -> VectorAction:
    if use_async:

        async def collect(client: Any) -> list[Any]:
            return [page async for page in call(client)]

        return collect
    return lambda client: list(call(client))


@use_async
@pytest.mark.parametrize(
    ("items_key", "call"), PAGE_CALLS.values(), ids=PAGE_CALLS.keys()
)
async def test_pages_follow_the_token_of_each_page(
    use_async: bool, items_key: str, call: PageCall
) -> None:
    bodies: list[dict[str, Any]] = []

    pages = await call_with_client(
        use_async, _token_pages_handler(items_key, bodies), _collect(use_async, call)
    )

    assert len(pages) == 3
    assert [body.get("nextToken") for body in bodies] == [None, "page-2", "page-3"]
    assert all(body["maxResults"] == 1 for body in bodies)


@use_async
async def test_pages_forward_the_list_options(use_async: bool) -> None:
    bodies: list[dict[str, Any]] = []

    await call_with_client(
        use_async,
        _token_pages_handler("vectors", bodies),
        _collect(use_async, PAGE_CALLS["pages"][1]),
    )

    assert bodies[0] == {
        "vectorBucketName": "catalog",
        "indexName": "products",
        "maxResults": 1,
        "returnData": True,
        "returnMetadata": True,
        "segmentCount": 2,
        "segmentIndex": 1,
    }


@use_async
async def test_pages_raise_when_the_token_does_not_advance(use_async: bool) -> None:
    def handler(request: Request) -> Response:
        return Response(200, json={"vectorBuckets": [], "nextToken": "same"})

    with pytest.raises(StorageError, match="did not advance"):
        await call_with_client(
            use_async,
            handler,
            _collect(use_async, PAGE_CALLS["bucket_pages"][1]),
        )


@use_async
async def test_get_vectors_sends_the_keys(use_async: bool) -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: Request) -> Response:
        bodies.append(json.loads(request.content))
        return Response(200, json={"vectors": []}, request=request)

    await call_with_client(
        use_async,
        handler,
        lambda client: client.vectors()
        .from_("catalog")
        .index("products")
        .get(["a", "b"], return_data=False),
    )

    assert bodies[0]["keys"] == ["a", "b"]
    assert bodies[0]["returnData"] is False


@use_async
async def test_list_buckets_omits_the_unset_options(use_async: bool) -> None:
    bodies: list[dict[str, Any]] = []

    await call_with_client(
        use_async,
        _token_pages_handler("vectorBuckets", bodies),
        lambda client: client.vectors().list_buckets(),
    )

    assert bodies == [{}]


KEPT_SCOPES: dict[str, Callable[[Any], Any]] = {
    "vectors": lambda client: client.vectors(),
    "bucket": lambda client: client.vectors().from_("catalog"),
    "index": lambda client: client.vectors().from_("catalog").index("products"),
}

KEPT_SCOPE_ACTIONS: dict[str, VectorAction] = {
    "vectors": lambda scope: scope.delete_bucket("catalog"),
    "bucket": lambda scope: scope.delete_index("products"),
    "index": lambda scope: scope.delete(["a"]),
}


@use_async
@pytest.mark.parametrize("name", KEPT_SCOPES.keys())
async def test_a_kept_vectors_client_sends_the_headers_the_client_has_now(
    use_async: bool, name: str
) -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(200, json={})

    def action(client: Any) -> Any:
        scope = KEPT_SCOPES[name](client)
        client.default_headers = client.default_headers.override(
            "Authorization", "Bearer refreshed"
        )
        return KEPT_SCOPE_ACTIONS[name](scope)

    await call_with_client(use_async, handler, action)

    assert requests[0].headers["Authorization"] == "Bearer refreshed"


@use_async
@pytest.mark.parametrize("count", [0, 501])
async def test_delete_leaves_the_batch_size_to_the_service(
    use_async: bool, count: int
) -> None:
    keys = [str(index) for index in range(count)]

    with pytest.raises(StorageAPIError) as exc_info:
        await call_with_client(
            use_async,
            _error(400, "InvalidRequest"),
            lambda client: client.vectors()
            .from_("catalog")
            .index("products")
            .delete(keys),
        )

    assert exc_info.value.code == "InvalidRequest"
