from yarl import URL

from ._tracing import TRACE_HEADERS

CREDENTIAL_HEADERS = ("apikey", "authorization")


def keeps_credentials(source: URL, target: URL) -> bool:
    if source.host != target.host:
        return False
    if source.scheme == target.scheme:
        return source.port == target.port
    return (source.scheme, source.port, target.scheme, target.port) == (
        "http",
        80,
        "https",
        443,
    )


def dropped_headers(source: URL, target: URL) -> tuple[str, ...]:
    """The headers a redirect from `source` to `target` does not carry: the
    `CREDENTIAL_HEADERS` when it leaves the origin, and the `TRACE_HEADERS`
    as well when it leaves the host."""
    if keeps_credentials(source, target):
        return ()
    if source.host == target.host:
        return CREDENTIAL_HEADERS
    return (*CREDENTIAL_HEADERS, *TRACE_HEADERS)
