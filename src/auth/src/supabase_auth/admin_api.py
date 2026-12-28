from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from supabase_utils.http.headers import Headers
from supabase_utils.http.io import (
    AsyncHttpIO,
    AsyncHttpSession,
    HttpMethod,
    HttpSession,
    SyncHttpIO,
    handle_http_io,
)
from supabase_utils.http.query import URLQuery
from supabase_utils.http.request import EmptyRequest, JSONRequest
from yarl import URL

from ._sign_out import _check_sign_out_scope, _logout
from .helpers import (
    _handle_error_response,
    _redirect_to_as_query,
    _validate_adapter,
    _validate_model,
    _validate_paginated_model,
    _validate_path_segment,
    parse_link_response,
    parse_user_response,
)
from .types import (
    AdminUserAttributes,
    AuthMFAAdminDeleteFactorResponse,
    AuthMFAAdminListFactorsResponse,
    AuthMFAAdminListFactorsResponseParser,
    CreateCustomProviderParams,
    CreateOAuthClientParams,
    CreateSSOProviderParams,
    CustomOAuthProvider,
    CustomProviderType,
    Factor,
    GenerateLinkParams,
    GenerateLinkResponse,
    OAuthClient,
    OAuthClientListResponse,
    OAuthClientResponse,
    Passkey,
    SignOutScope,
    SSOProvider,
    UpdateCustomProviderParams,
    UpdateOAuthClientParams,
    UpdateSSOProviderParams,
    User,
    UserList,
    UserResponse,
    _CustomOAuthProviderList,
    _PasskeyList,
    _SSOProviderList,
)
from .version import __version__

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator, Mapping
    from types import TracebackType
    from uuid import UUID

    from supabase_utils.http.retry import RetryPolicy
    from supabase_utils.types import JSON


@dataclass
class SupabaseAuthAdminMFA[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the full multi-factor authentication administration API.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def delete_factor(
        self,
        *,
        user_id: UUID | str,
        factor_id: UUID | str,
    ) -> HttpMethod[AuthMFAAdminDeleteFactorResponse]:
        """
        Deletes a factor on a user.

        Sessions that reached `aal2` by verifying the deleted factor are
        downgraded to `aal1`.

        There's no need to delete unverified factors.
        """
        _validate_path_segment(user_id, "user_id")
        _validate_path_segment(factor_id, "factor_id")
        response = yield EmptyRequest(
            method="DELETE",
            path=["admin", "users", str(user_id), "factors", str(factor_id)],
        )
        return _validate_model(response, AuthMFAAdminDeleteFactorResponse)

    @handle_http_io
    def update_factor(
        self,
        *,
        user_id: UUID | str,
        factor_id: UUID | str,
        friendly_name: str | None = None,
        phone: str | None = None,
    ) -> HttpMethod[Factor]:
        """
        Updates the friendly name of a factor on a user, or the phone number
        of a phone factor, and returns the updated factor. Only the given
        fields change.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(user_id, "user_id")
        _validate_path_segment(factor_id, "factor_id")
        body: dict[str, JSON] = {}
        if friendly_name is not None:
            body["friendly_name"] = friendly_name
        if phone is not None:
            body["phone"] = phone
        response = yield JSONRequest(
            method="PUT",
            path=["admin", "users", str(user_id), "factors", str(factor_id)],
            body=body,
        )
        return _validate_model(response, Factor)

    @handle_http_io
    def list_factors(
        self, user_id: UUID | str
    ) -> HttpMethod[AuthMFAAdminListFactorsResponse]:
        """
        Lists all factors attached to a user.
        """
        _validate_path_segment(user_id, "user_id")
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "users", str(user_id), "factors"],
        )
        return _validate_adapter(response, AuthMFAAdminListFactorsResponseParser)


@dataclass
class SupabaseAuthAdminOAuth[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains all OAuth client administration methods.
    Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def list_clients(
        self,
        page: int | None = None,
        per_page: int | None = None,
    ) -> HttpMethod[OAuthClientListResponse]:
        """
        Lists all OAuth clients with optional pagination.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        query = URLQuery.from_mapping(
            {
                "page": page if page is not None else "",
                "per_page": per_page if per_page is not None else "",
            }
        )
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "oauth", "clients"],
            query=query,
        )

        return _validate_paginated_model(response, OAuthClientListResponse)

    @handle_http_io
    def create_client(
        self,
        params: CreateOAuthClientParams,
    ) -> HttpMethod[OAuthClientResponse]:
        """
        Creates a new OAuth client.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        response = yield JSONRequest(
            method="POST",
            path=["admin", "oauth", "clients"],
            body=params,
        )

        return OAuthClientResponse(client=_validate_model(response, OAuthClient))

    @handle_http_io
    def get_client(
        self,
        client_id: UUID | str,
    ) -> HttpMethod[OAuthClientResponse]:
        """
        Gets details of a specific OAuth client.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(client_id, "client_id")
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "oauth", "clients", str(client_id)],
        )
        return OAuthClientResponse(client=_validate_model(response, OAuthClient))

    @handle_http_io
    def update_client(
        self,
        client_id: UUID | str,
        params: UpdateOAuthClientParams,
    ) -> HttpMethod[OAuthClientResponse]:
        """
        Updates an OAuth client.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(client_id, "client_id")
        response = yield JSONRequest(
            method="PUT",
            path=["admin", "oauth", "clients", str(client_id)],
            body=params,
        )
        return OAuthClientResponse(client=_validate_model(response, OAuthClient))

    @handle_http_io
    def delete_client(
        self,
        client_id: UUID | str,
    ) -> HttpMethod[None]:
        """
        Deletes an OAuth client.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(client_id, "client_id")
        response = yield EmptyRequest(
            method="DELETE",
            path=["admin", "oauth", "clients", str(client_id)],
        )
        if not response.is_success:
            raise _handle_error_response(response)

    @handle_http_io
    def regenerate_client_secret(
        self,
        client_id: UUID | str,
    ) -> HttpMethod[OAuthClientResponse]:
        """
        Regenerates the secret for an OAuth client.
        Only relevant when the OAuth 2.1 server is enabled in Supabase Auth.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(client_id, "client_id")
        response = yield EmptyRequest(
            method="POST",
            path=["admin", "oauth", "clients", str(client_id), "regenerate_secret"],
        )
        return OAuthClientResponse(client=_validate_model(response, OAuthClient))


def _validate_provider_identifier(identifier: str) -> None:
    if identifier in ("", ".", "..") or "/" in identifier:
        raise ValueError(f"Invalid custom provider identifier: {identifier!r}")


@dataclass
class SupabaseAuthAdminCustomProviders[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the administration methods of custom OIDC and OAuth providers,
    the providers named with a `custom:` prefix, like `custom:mycompany`.
    These are distinct from the clients of the OAuth 2.1 server in `oauth`.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def list_providers(
        self, provider_type: CustomProviderType | None = None
    ) -> HttpMethod[list[CustomOAuthProvider]]:
        """
        Lists all custom providers, or only those of `provider_type`.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        query = (
            URLQuery.from_mapping({"type": provider_type})
            if provider_type
            else URLQuery.empty()
        )
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "custom-providers"],
            query=query,
        )
        return _validate_model(response, _CustomOAuthProviderList).providers

    @handle_http_io
    def create_provider(
        self, params: CreateCustomProviderParams
    ) -> HttpMethod[CustomOAuthProvider]:
        """
        Creates a custom OIDC or OAuth provider.

        For an OIDC provider, the server fetches and validates the discovery
        document of the issuer, or the one at `discovery_url`, and raises an
        `AuthAPIError` with the code `validation_failed` when it cannot.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        response = yield JSONRequest(
            method="POST",
            path=["admin", "custom-providers"],
            body=params,
        )
        return _validate_model(response, CustomOAuthProvider)

    @handle_http_io
    def get_provider(self, identifier: str) -> HttpMethod[CustomOAuthProvider]:
        """
        Gets a custom provider by its identifier, like `custom:mycompany`.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_provider_identifier(identifier)
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "custom-providers", identifier],
        )
        return _validate_model(response, CustomOAuthProvider)

    @handle_http_io
    def update_provider(
        self, identifier: str, params: UpdateCustomProviderParams
    ) -> HttpMethod[CustomOAuthProvider]:
        """
        Updates a custom provider by its identifier, like `custom:mycompany`.

        When the `issuer` or `discovery_url` of an OIDC provider changes, the
        server fetches and validates the discovery document again, and raises
        an `AuthAPIError` with the code `validation_failed` when it cannot.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_provider_identifier(identifier)
        response = yield JSONRequest(
            method="PUT",
            path=["admin", "custom-providers", identifier],
            body=params,
        )
        return _validate_model(response, CustomOAuthProvider)

    @handle_http_io
    def delete_provider(self, identifier: str) -> HttpMethod[None]:
        """
        Deletes a custom provider by its identifier, like `custom:mycompany`.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_provider_identifier(identifier)
        response = yield EmptyRequest(
            method="DELETE",
            path=["admin", "custom-providers", identifier],
        )
        if not response.is_success:
            raise _handle_error_response(response)


@dataclass
class SupabaseAuthAdminSSO[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains all single sign-on (SAML 2.0) identity provider administration
    methods.

    A provider is addressed by its UUID, or by `resource_<resource_id>` when it
    was registered with a resource ID.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def list_providers(
        self,
        resource_id: str | None = None,
        resource_id_prefix: str | None = None,
    ) -> HttpMethod[list[SSOProvider]]:
        """
        Lists the registered providers, optionally only those whose resource ID
        is `resource_id` or starts with `resource_id_prefix`. When both are
        given, the server filters by `resource_id` alone.

        The listed providers leave out `saml.metadata_xml`, use `get_provider`
        to read it.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        filters = {"resource_id": resource_id, "resource_id_prefix": resource_id_prefix}
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "sso", "providers"],
            query=URLQuery.from_mapping(
                {key: value for key, value in filters.items() if value is not None}
            ),
        )
        return _validate_model(response, _SSOProviderList).items

    @handle_http_io
    def create_provider(
        self,
        params: CreateSSOProviderParams,
    ) -> HttpMethod[SSOProvider]:
        """
        Registers a new SAML 2.0 identity provider.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        response = yield JSONRequest(
            method="POST",
            path=["admin", "sso", "providers"],
            body=params,
        )
        return _validate_model(response, SSOProvider)

    @handle_http_io
    def get_provider(self, provider_id: UUID | str) -> HttpMethod[SSOProvider]:
        """
        Gets a provider, including its metadata XML.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(provider_id, "provider_id")
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "sso", "providers", str(provider_id)],
        )
        return _validate_model(response, SSOProvider)

    @handle_http_io
    def update_provider(
        self,
        provider_id: UUID | str,
        params: UpdateSSOProviderParams,
    ) -> HttpMethod[SSOProvider]:
        """
        Applies `params` to a provider.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(provider_id, "provider_id")
        response = yield JSONRequest(
            method="PUT",
            path=["admin", "sso", "providers", str(provider_id)],
            body=params,
        )
        return _validate_model(response, SSOProvider)

    @handle_http_io
    def delete_provider(self, provider_id: UUID | str) -> HttpMethod[None]:
        """
        Removes a provider together with its domains.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(provider_id, "provider_id")
        response = yield EmptyRequest(
            method="DELETE",
            path=["admin", "sso", "providers", str(provider_id)],
        )
        if not response.is_success:
            raise _handle_error_response(response)


@dataclass
class SupabaseAuthAdminPasskey[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    """
    Contains the passkey administration methods.

    Passkeys must be enabled in Supabase Auth.
    """

    executor: HttpIO
    base_url: URL
    default_headers: Headers

    @handle_http_io
    def list_passkeys(self, user_id: UUID | str) -> HttpMethod[list[Passkey]]:
        """
        Lists the passkeys of a user.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.

        Args:
            user_id: The identifier of the user.

        Returns:
            The passkeys of the user.

        Raises:
            ValueError: `user_id` is not a single path segment.
        """
        _validate_path_segment(user_id, "user_id")
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "users", str(user_id), "passkeys"],
        )
        return _validate_adapter(response, _PasskeyList)

    @handle_http_io
    def delete_passkey(
        self,
        *,
        user_id: UUID | str,
        passkey_id: UUID | str,
    ) -> HttpMethod[None]:
        """
        Deletes a passkey of a user.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.

        Args:
            user_id: The identifier of the user.
            passkey_id: The identifier of the passkey.

        Returns:
            `None`, once the passkey is deleted.

        Raises:
            AuthAPIError: The passkey does not exist.
            ValueError: `user_id` or `passkey_id` is not a single path segment.
        """
        _validate_path_segment(user_id, "user_id")
        _validate_path_segment(passkey_id, "passkey_id")
        response = yield EmptyRequest(
            method="DELETE",
            path=["admin", "users", str(user_id), "passkeys", str(passkey_id)],
        )
        if not response.is_success:
            raise _handle_error_response(response)


class SupabaseAuthAdmin[HttpIO: (SyncHttpIO, AsyncHttpIO)]:
    def __init__(
        self, executor: HttpIO, base_url: URL, default_headers: Headers
    ) -> None:
        self.executor: HttpIO = executor
        self.base_url: URL = base_url
        supabase_headers = Headers.supabase_client_headers("supabase_auth", __version__)
        default_headers = supabase_headers.update(default_headers)
        self.default_headers: Headers = default_headers

        self.mfa: SupabaseAuthAdminMFA[HttpIO] = SupabaseAuthAdminMFA(
            self.executor, self.base_url, default_headers
        )
        self.oauth: SupabaseAuthAdminOAuth[HttpIO] = SupabaseAuthAdminOAuth(
            self.executor, self.base_url, default_headers
        )
        self.custom_providers: SupabaseAuthAdminCustomProviders[HttpIO] = (
            SupabaseAuthAdminCustomProviders(
                self.executor, self.base_url, default_headers
            )
        )
        self.sso: SupabaseAuthAdminSSO[HttpIO] = SupabaseAuthAdminSSO(
            self.executor, self.base_url, default_headers
        )
        self.passkey: SupabaseAuthAdminPasskey[HttpIO] = SupabaseAuthAdminPasskey(
            self.executor, self.base_url, default_headers
        )

    @handle_http_io
    def invite_user_by_email(
        self,
        email: str,
        redirect_to: str | None = None,
        data: JSON | None = None,
    ) -> HttpMethod[UserResponse]:
        """
        Sends an invite link to an email address.
        """
        response = yield JSONRequest(
            method="POST",
            path=["invite"],
            body={"email": email, "data": data},
            query=_redirect_to_as_query(redirect_to),
        )
        return parse_user_response(response)

    @handle_http_io
    def generate_link(
        self, params: GenerateLinkParams
    ) -> HttpMethod[GenerateLinkResponse]:
        """
        Generates email links and OTPs to be sent via a custom email provider.
        """
        response = yield JSONRequest(
            method="POST",
            path=["admin", "generate_link"],
            body=params.body,
            query=_redirect_to_as_query(params.redirect_to),
        )

        return parse_link_response(response)

    @handle_http_io
    def sign_out(self, jwt: str, scope: SignOutScope = "global") -> HttpMethod[None]:
        """
        Signs out the user the access token `jwt` belongs to. `scope` picks
        which of their sessions end: `"global"` ends all of them, `"local"`
        ends only the session of `jwt`, and `"others"` ends every session
        except the one of `jwt`.

        `jwt` must not have expired. An answer that the user is already gone
        counts as success, and so does one that the session is already gone
        for `"local"`. An access token stays valid until it expires, since
        only refresh tokens can be revoked.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _check_sign_out_scope(scope)
        yield from _logout(jwt, scope)

    @handle_http_io
    def create_user(self, attributes: AdminUserAttributes) -> HttpMethod[UserResponse]:
        """
        Creates a new user.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        response = yield JSONRequest(
            method="POST", path=["admin", "users"], body=attributes, exclude_none=True
        )
        return parse_user_response(response)

    @handle_http_io
    def list_users(
        self, page: int | None = None, per_page: int | None = None
    ) -> HttpMethod[UserList]:
        """
        Get a page of users, together with the next page, the last page and
        the total number of users.

        Use `iter_users` on the sync client or `aiter_users` on the async
        client to go through every user without handling pages.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        query = URLQuery.from_mapping(
            {
                "page": page if page is not None else "",
                "per_page": per_page if per_page is not None else "",
            }
        )
        response = yield EmptyRequest(
            method="GET",
            path=["admin", "users"],
            query=query,
        )
        return _validate_paginated_model(response, UserList)

    @handle_http_io
    def get_user_by_id(self, user_id: UUID | str) -> HttpMethod[UserResponse]:
        """
        Get user by id.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(user_id, "user_id")

        response = yield EmptyRequest(
            method="GET",
            path=["admin", "users", str(user_id)],
        )
        return parse_user_response(response)

    @handle_http_io
    def update_user_by_id(
        self,
        user_id: UUID | str,
        attributes: AdminUserAttributes,
    ) -> HttpMethod[UserResponse]:
        """
        Updates the user data.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(user_id, "user_id")
        response = yield JSONRequest(
            method="PUT",
            path=["admin", "users", str(user_id)],
            body=attributes,
        )
        return parse_user_response(response)

    @handle_http_io
    def delete_user(
        self, user_id: UUID | str, *, should_soft_delete: bool = False
    ) -> HttpMethod[None]:
        """
        Delete a user. Requires a `service_role` key.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        _validate_path_segment(user_id, "user_id")
        body = {"should_soft_delete": should_soft_delete}
        response = yield JSONRequest(
            method="DELETE", path=["admin", "users", str(user_id)], body=body
        )
        if not response.is_success:
            raise _handle_error_response(response)


class SyncSupabaseAuthAdmin(SupabaseAuthAdmin[SyncHttpIO]):
    def __init__(
        self,
        url: str,
        http_session: HttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        originate_traces: bool = True,
    ) -> None:
        super().__init__(
            executor=SyncHttpIO(
                session=http_session,
                request_timeout=request_timeout,
                retry=retry,
                originate_traces=originate_traces,
            ),
            base_url=URL(url),
            default_headers=Headers.from_mapping(headers)
            if headers
            else Headers.empty(),
        )

    def iter_users(self, per_page: int | None = None) -> Iterator[User]:
        """
        Iterate over every user, fetching one page at a time as the iteration
        reaches it. Pages are numbered, so users created or deleted while
        iterating can shift the pages and be skipped or returned twice.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        page: int | None = 1
        while page is not None:
            result = self.list_users(page=page, per_page=per_page)
            yield from result.users
            next_page = result.next_page
            page = (
                next_page if result.users and next_page and next_page > page else None
            )

    def close(self) -> None:
        """Close the HTTP session the client was created with."""
        self.executor.session.__exit__(None, None, None)

    def __enter__(self) -> Self:
        self.executor.session.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class AsyncSupabaseAuthAdmin(SupabaseAuthAdmin[AsyncHttpIO]):
    def __init__(
        self,
        url: str,
        http_session: AsyncHttpSession,
        *,
        headers: Mapping[str, str] | None = None,
        request_timeout: float | None = None,
        retry: RetryPolicy | None = None,
        originate_traces: bool = True,
    ) -> None:
        super().__init__(
            executor=AsyncHttpIO(
                session=http_session,
                request_timeout=request_timeout,
                retry=retry,
                originate_traces=originate_traces,
            ),
            base_url=URL(url),
            default_headers=Headers.from_mapping(headers)
            if headers
            else Headers.empty(),
        )

    async def aiter_users(self, per_page: int | None = None) -> AsyncIterator[User]:
        """
        Iterate over every user, fetching one page at a time as the iteration
        reaches it. Pages are numbered, so users created or deleted while
        iterating can shift the pages and be skipped or returned twice.

        This function should only be called on a server.
        Never expose your `service_role` key in the browser.
        """
        page: int | None = 1
        while page is not None:
            result = await self.list_users(page=page, per_page=per_page)
            for user in result.users:
                yield user
            next_page = result.next_page
            page = (
                next_page if result.users and next_page and next_page > page else None
            )

    async def aclose(self) -> None:
        """Close the HTTP session the client was created with."""
        await self.executor.session.__aexit__(None, None, None)

    async def __aenter__(self) -> Self:
        await self.executor.session.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()
