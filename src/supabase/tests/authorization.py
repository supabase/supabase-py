from postgrest import AsyncPostgrestClient, SyncPostgrestClient
from storage3 import AsyncStorageClient, SyncStorageClient
from supabase_functions import AsyncFunctionsClient, SyncFunctionsClient

from supabase._authorization import (
    _AsyncAuthorizingHttpSession,
    _AuthorizingHttpSession,
)


def sent_authorization(
    service: SyncPostgrestClient | SyncStorageClient | SyncFunctionsClient,
) -> str | None:
    """The `Authorization` header that a request of `service` is sent with."""
    session = service.executor.session
    assert isinstance(session, _AuthorizingHttpSession)
    return session.authorization()


async def async_sent_authorization(
    service: AsyncPostgrestClient | AsyncStorageClient | AsyncFunctionsClient,
) -> str | None:
    """The `Authorization` header that a request of `service` is sent with."""
    session = service.executor.session
    assert isinstance(session, _AsyncAuthorizingHttpSession)
    return await session.authorization()
