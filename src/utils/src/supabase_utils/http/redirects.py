from yarl import URL


def same_origin(source: URL, target: URL) -> bool:
    """Whether `target` has the origin of `source`: its scheme, host and port,
    as RFC 6454 defines it. A redirect is followed only within the origin of
    the request, so the headers and the body never reach another origin."""
    return (source.scheme, source.host, source.port) == (
        target.scheme,
        target.host,
        target.port,
    )
