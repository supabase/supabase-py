"""The reading list of one user, on the typed API of the sync client.

Every query goes through the tables and functions generated into
`supabase_schema`. Row level security limits each user to their own items, so
no query here filters by owner.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from supabase import PostgrestAPIError

from .supabase_schema import (
    Functions,
    ReadlistItems,
    ReadlistItemsInsert,
    ReadlistItemsRow,
    ReadlistItemStatus,
    ReadlistStatusCounts,
    ReadlistTagCountsRow,
)

if TYPE_CHECKING:
    from collections.abc import Iterable

    from supabase import Client

UNIQUE_VIOLATION = "23505"


class DuplicateItemError(ValueError):
    """Raised when the list already has an item with the same URL."""


class ItemNotFoundError(LookupError):
    """Raised when the list has no item with the given id."""


class ReadingList:
    """What a signed in user can do with their reading list."""

    def __init__(self, client: Client) -> None:
        """Act through `client`, which must hold the session of the user."""
        self._client = client

    def add(
        self,
        url: str,
        title: str,
        *,
        note: str | None = None,
        tags: Iterable[str] = (),
    ) -> ReadlistItemsRow:
        """Add an unread item.

        Raises:
            DuplicateItemError: If the list already has an item with `url`.
        """
        row: ReadlistItemsInsert = {
            "url": url,
            "title": title,
            "tags": sorted(set(tags)),
        }
        if note is not None:
            row["note"] = note
        try:
            return (
                self._client.insert(ReadlistItems)
                .values(row)
                .returning()
                .single()
                .execute()
            )
        except PostgrestAPIError as error:
            if error.code == UNIQUE_VIOLATION:
                raise DuplicateItemError(f"{url} is already on the list") from error
            raise

    def items(
        self,
        *,
        status: ReadlistItemStatus | None = None,
        tag: str | None = None,
        search: str | None = None,
        limit: int | None = None,
    ) -> list[ReadlistItemsRow]:
        """The items of the list, the newest first.

        Args:
            status: Only items in this status.
            tag: Only items with this tag.
            search: Only items whose title, note or URL contain this text,
                case-insensitively.
            limit: At most this many items.
        """
        query = self._client.select(ReadlistItems)
        if status is not None:
            query = query.where(ReadlistItems.status == status)
        if tag is not None:
            query = query.where(ReadlistItems.tags.contains([tag]))
        if search is not None:
            pattern = f"%{search}%"
            query = query.where(
                ReadlistItems.title.ilike(pattern)
                | ReadlistItems.note.ilike(pattern)
                | ReadlistItems.url.ilike(pattern)
            )
        query = query.order(ReadlistItems.added_at.desc()).order(
            ReadlistItems.id.desc()
        )
        if limit is not None:
            query = query.limit(limit)
        return query.execute()

    def item(self, item_id: int) -> ReadlistItemsRow:
        """The item `item_id`.

        Raises:
            ItemNotFoundError: If the list has no such item.
        """
        item = (
            self._client.select(ReadlistItems)
            .where(ReadlistItems.id == item_id)
            .maybe_single()
            .execute()
        )
        if item is None:
            raise ItemNotFoundError(f"No item #{item_id}")
        return item

    def set_status(
        self,
        item_id: int,
        status: ReadlistItemStatus,
        *,
        rating: int | None = None,
    ) -> ReadlistItemsRow:
        """Move the item to `status`, with a `rating` when it is done.

        A trigger stamps `finished_at` when the item becomes done.

        Raises:
            ItemNotFoundError: If the list has no such item.
        """
        item = (
            self._client.update(ReadlistItems)
            .values({"status": status, "rating": rating})
            .where(ReadlistItems.id == item_id)
            .returning()
            .maybe_single()
            .execute()
        )
        if item is None:
            raise ItemNotFoundError(f"No item #{item_id}")
        return item

    def tag(self, item_id: int, tags: Iterable[str]) -> ReadlistItemsRow:
        """Add `tags` to the item, keeping the tags it has.

        Raises:
            ItemNotFoundError: If the list has no such item.
        """
        current = self.item(item_id)
        return (
            self._client.update(ReadlistItems)
            .values({"tags": sorted({*current.tags, *tags})})
            .where(ReadlistItems.id == item_id)
            .returning()
            .single()
            .execute()
        )

    def remove(self, item_id: int) -> ReadlistItemsRow:
        """Remove the item from the list.

        Raises:
            ItemNotFoundError: If the list has no such item.
        """
        item = (
            self._client.delete(ReadlistItems)
            .where(ReadlistItems.id == item_id)
            .returning()
            .maybe_single()
            .execute()
        )
        if item is None:
            raise ItemNotFoundError(f"No item #{item_id}")
        return item

    def status_counts(self) -> dict[ReadlistItemStatus, int]:
        """How many items are in each status, with a zero for empty ones."""
        counts = dict.fromkeys(ReadlistItemStatus, 0)
        for row in self._client.select(ReadlistStatusCounts).execute():
            counts[row.status] = row.item_count or 0
        return counts

    def tag_counts(self) -> list[ReadlistTagCountsRow]:
        """How many items carry each tag, the most used first."""
        return self._client.rpc(Functions.readlist_tag_counts(read_only=True)).execute()
