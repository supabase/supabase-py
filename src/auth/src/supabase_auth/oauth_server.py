from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import Discriminator, Tag, TypeAdapter
from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    HttpMethod,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import EmptyRequest, JSONRequest
from yarl import URL

from .helpers import (
    _handle_error_response,
    _validate_adapter,
    _validate_model,
    _validate_path_segment,
)
from .session import _AsyncSessionManager, _SyncSessionManager
from .types import (
    OAuthAuthorizationDetails,
    OAuthGrant,
    OAuthRedirect,
    Session,
)

if TYPE_CHECKING:
    from uuid import UUID


def _authorization_details_kind(value: object) -> str:
    return (
        "redirect" if isinstance(value, dict) and "redirect_url" in value else "details"
    )


_AuthorizationDetailsParser: TypeAdapter[OAuthAuthorizationDetails | OAuthRedirect] = (
    TypeAdapter(
        Annotated[
            Annotated[OAuthAuthorizationDetails, Tag("details")]
            | Annotated[OAuthRedirect, Tag("redirect")],
            Discriminator(_authorization_details_kind),
        ]
    )
)
_GrantListParser: TypeAdapter[list[OAuthGrant]] = TypeAdapter(list[OAuthGrant])


@dataclass
class SupabaseAuthOAuthServerHttpClient[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the HTTP calls of the OAuth 2.1 server consent API.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def _get_authorization_details(
        self, session: Session, authorization_id: str
    ) -> HttpMethod[OAuthAuthorizationDetails | OAuthRedirect]:
        _validate_path_segment(authorization_id, "authorization_id")
        response = yield EmptyRequest(
            method="GET",
            path=["oauth", "authorizations", authorization_id],
            headers=session.encode_access_token(),
        )
        return _validate_adapter(response, _AuthorizationDetailsParser)

    @handle_http_io
    def _consent(
        self,
        session: Session,
        authorization_id: str,
        action: Literal["approve", "deny"],
    ) -> HttpMethod[OAuthRedirect]:
        _validate_path_segment(authorization_id, "authorization_id")
        response = yield JSONRequest(
            method="POST",
            path=["oauth", "authorizations", authorization_id, "consent"],
            body={"action": action},
            headers=session.encode_access_token(),
        )
        return _validate_model(response, OAuthRedirect)

    @handle_http_io
    def _list_grants(self, session: Session) -> HttpMethod[list[OAuthGrant]]:
        response = yield EmptyRequest(
            method="GET",
            path=["user", "oauth", "grants"],
            headers=session.encode_access_token(),
        )
        return _validate_adapter(response, _GrantListParser)

    @handle_http_io
    def _revoke_grant(
        self, session: Session, client_id: UUID | str
    ) -> HttpMethod[None]:
        response = yield EmptyRequest(
            method="DELETE",
            path=["user", "oauth", "grants"],
            query=URLQuery.from_mapping({"client_id": str(client_id)}),
            headers=session.encode_access_token(),
        )
        if not response.is_success:
            raise _handle_error_response(response)


@dataclass
class AsyncSupabaseAuthOAuthServerClient(
    SupabaseAuthOAuthServerHttpClient[AsyncHttpIO]
):
    """
    Handles the consent step of the OAuth 2.1 server for the signed-in user.

    When the project acts as an OAuth 2.1 server, a third-party client sends
    the user to the authorization path of the app with an `authorization_id`
    query parameter. The app shows the request from
    `get_authorization_details` on a consent screen, then calls
    `approve_authorization` or `deny_authorization` and sends the user to
    the returned `redirect_url`.

    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    _session_manager: _AsyncSessionManager

    async def get_authorization_details(
        self, authorization_id: str
    ) -> OAuthAuthorizationDetails | OAuthRedirect:
        """
        Fetches a pending OAuth authorization request.

        Args:
            authorization_id: The `authorization_id` query parameter the
                client sent the user with.

        Returns:
            The request to show on a consent screen, or an `OAuthRedirect`
            when the user already consented to the client, so they can be
            sent to its `redirect_url` right away.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._get_authorization_details(session, authorization_id)

    async def approve_authorization(self, authorization_id: str) -> OAuthRedirect:
        """
        Approves a pending OAuth authorization request for the signed-in user.

        Args:
            authorization_id: The identifier of the request.

        Returns:
            The URL to send the user to, which carries the authorization code
            to the client.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._consent(session, authorization_id, "approve")

    async def deny_authorization(self, authorization_id: str) -> OAuthRedirect:
        """
        Denies a pending OAuth authorization request for the signed-in user.

        Args:
            authorization_id: The identifier of the request.

        Returns:
            The URL to send the user to, which carries the error to the
            client.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._consent(session, authorization_id, "deny")

    async def list_grants(self) -> list[OAuthGrant]:
        """
        Lists the OAuth clients the signed-in user has given consent to.

        Returns:
            The active grants of the user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        return await self._list_grants(session)

    async def revoke_grant(self, client_id: UUID | str) -> None:
        """
        Revokes the consent of the signed-in user to an OAuth client, and
        ends the sessions the client holds for them.

        Args:
            client_id: The identifier of the OAuth client.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = await self._session_manager.get_session_or_raise()
        await self._revoke_grant(session, client_id)


@dataclass
class SyncSupabaseAuthOAuthServerClient(SupabaseAuthOAuthServerHttpClient[SyncHttpIO]):
    """
    Handles the consent step of the OAuth 2.1 server for the signed-in user.

    When the project acts as an OAuth 2.1 server, a third-party client sends
    the user to the authorization path of the app with an `authorization_id`
    query parameter. The app shows the request from
    `get_authorization_details` on a consent screen, then calls
    `approve_authorization` or `deny_authorization` and sends the user to
    the returned `redirect_url`.

    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    _session_manager: _SyncSessionManager

    def get_authorization_details(
        self, authorization_id: str
    ) -> OAuthAuthorizationDetails | OAuthRedirect:
        """
        Fetches a pending OAuth authorization request.

        Args:
            authorization_id: The `authorization_id` query parameter the
                client sent the user with.

        Returns:
            The request to show on a consent screen, or an `OAuthRedirect`
            when the user already consented to the client, so they can be
            sent to its `redirect_url` right away.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = self._session_manager.get_session_or_raise()
        return self._get_authorization_details(session, authorization_id)

    def approve_authorization(self, authorization_id: str) -> OAuthRedirect:
        """
        Approves a pending OAuth authorization request for the signed-in user.

        Args:
            authorization_id: The identifier of the request.

        Returns:
            The URL to send the user to, which carries the authorization code
            to the client.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = self._session_manager.get_session_or_raise()
        return self._consent(session, authorization_id, "approve")

    def deny_authorization(self, authorization_id: str) -> OAuthRedirect:
        """
        Denies a pending OAuth authorization request for the signed-in user.

        Args:
            authorization_id: The identifier of the request.

        Returns:
            The URL to send the user to, which carries the error to the
            client.

        Raises:
            AuthSessionMissingError: There is no session.
            ValueError: `authorization_id` is not a single path segment.
        """
        session = self._session_manager.get_session_or_raise()
        return self._consent(session, authorization_id, "deny")

    def list_grants(self) -> list[OAuthGrant]:
        """
        Lists the OAuth clients the signed-in user has given consent to.

        Returns:
            The active grants of the user.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        return self._list_grants(session)

    def revoke_grant(self, client_id: UUID | str) -> None:
        """
        Revokes the consent of the signed-in user to an OAuth client, and
        ends the sessions the client holds for them.

        Args:
            client_id: The identifier of the OAuth client.

        Raises:
            AuthSessionMissingError: There is no session.
        """
        session = self._session_manager.get_session_or_raise()
        self._revoke_grant(session, client_id)
