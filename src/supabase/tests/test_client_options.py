from supabase_auth import AsyncMemoryStorage, SyncMemoryStorage

from supabase import AClientOptions, ClientOptions


class TestClientOptions:
    async def test_replace_returns_updated_aclient_options(self) -> None:
        storage = AsyncMemoryStorage()
        await storage.set_item("key", "value")
        options = AClientOptions(
            schema="schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        actual = options.replace(schema="new schema")
        expected = AClientOptions(
            schema="new schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        assert actual == expected

    def test_replace_returns_updated_options(self) -> None:
        storage = SyncMemoryStorage()
        storage.set_item("key", "value")
        options = ClientOptions(
            schema="schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        actual = options.replace(schema="new schema")
        assert actual
        expected = ClientOptions(
            schema="new schema",
            headers={"key": "value"},
            auto_refresh_token=False,
            persist_session=False,
            storage=storage,
        )

        assert actual == expected

    def test_replace_keeps_custom_function_client_timeout(self) -> None:
        options = ClientOptions(function_client_timeout=120)

        actual = options.replace(schema="new schema")

        assert actual.function_client_timeout == 120

    def test_replace_overrides_function_client_timeout_when_given(self) -> None:
        options = ClientOptions(function_client_timeout=120)

        actual = options.replace(function_client_timeout=30)

        assert actual.function_client_timeout == 30

    def test_replace_keeps_custom_timeouts(self) -> None:
        options = ClientOptions(
            postgrest_client_timeout=120,
            storage_client_timeout=180,
        )

        actual = options.replace(schema="new schema")

        assert actual.postgrest_client_timeout == 120
        assert actual.storage_client_timeout == 180

    async def test_async_replace_keeps_custom_timeouts(self) -> None:
        options = AClientOptions(
            postgrest_client_timeout=120,
            storage_client_timeout=180,
        )

        actual = options.replace(schema="new schema")

        assert actual.postgrest_client_timeout == 120
        assert actual.storage_client_timeout == 180

    def test_replace_updates_only_new_options(self) -> None:
        # Arrange
        storage = SyncMemoryStorage()
        storage.set_item("key", "value")
        options = ClientOptions(storage=storage)
        new_options = options.replace()

        # Act
        new_options.storage.set_item("key", "new_value")

        # Assert
        assert options.storage.get_item("key") == "new_value"
        assert new_options.storage.get_item("key") == "new_value"
