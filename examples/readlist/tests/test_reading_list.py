from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from supabase import PostgrestAPIError

from readlist.reading_list import DuplicateItemError, ItemNotFoundError
from readlist.supabase_schema import ReadlistItems, ReadlistItemStatus

if TYPE_CHECKING:
    from .conftest import User

PEP = "https://peps.python.org/pep-0695/"
RLS = "https://supabase.com/docs/guides/database/postgres/row-level-security"


def test_add_returns_the_row_with_defaults(alice: User) -> None:
    item = alice.readlist.add(PEP, "PEP 695", tags=["typing", "python", "typing"])

    assert item.status is ReadlistItemStatus.UNREAD
    assert item.tags == ["python", "typing"]
    assert item.note is None
    assert item.finished_at is None
    assert item.added_at.tzinfo is not None


def test_add_rejects_a_url_twice(alice: User) -> None:
    alice.readlist.add(PEP, "PEP 695")

    with pytest.raises(DuplicateItemError):
        alice.readlist.add(PEP, "Again")


def test_add_lets_the_database_check_the_url(alice: User) -> None:
    with pytest.raises(PostgrestAPIError) as raised:
        alice.readlist.add("ftp://example.com", "Not a web page")

    assert raised.value.code == "23514"


def test_items_filter_by_status_tag_and_search(alice: User) -> None:
    pep = alice.readlist.add(PEP, "PEP 695", tags=["python"])
    rls = alice.readlist.add(RLS, "Row level security", note="Policies for Readlist")
    alice.readlist.set_status(pep.id, ReadlistItemStatus.READING)

    assert [i.id for i in alice.readlist.items()] == [rls.id, pep.id]
    assert [i.id for i in alice.readlist.items(limit=1)] == [rls.id]
    reading = alice.readlist.items(status=ReadlistItemStatus.READING)
    assert [i.id for i in reading] == [pep.id]
    assert [i.id for i in alice.readlist.items(tag="python")] == [pep.id]
    assert [i.id for i in alice.readlist.items(search="READLIST")] == [rls.id]
    assert [i.id for i in alice.readlist.items(search="peps.python")] == [pep.id]
    assert alice.readlist.items(search="nothing matches") == []


def test_done_stamps_finished_at_and_reopening_clears_it(alice: User) -> None:
    item = alice.readlist.add(PEP, "PEP 695")

    done = alice.readlist.set_status(item.id, ReadlistItemStatus.DONE, rating=5)
    assert done.finished_at is not None
    assert done.rating == 5

    reopened = alice.readlist.set_status(item.id, ReadlistItemStatus.READING)
    assert reopened.finished_at is None
    assert reopened.rating is None


def test_tag_keeps_the_tags_an_item_has(alice: User) -> None:
    item = alice.readlist.add(PEP, "PEP 695", tags=["python"])

    tagged = alice.readlist.tag(item.id, ["typing", "python"])

    assert tagged.tags == ["python", "typing"]


def test_remove_returns_the_removed_item(alice: User) -> None:
    item = alice.readlist.add(PEP, "PEP 695")

    assert alice.readlist.remove(item.id).id == item.id
    with pytest.raises(ItemNotFoundError):
        alice.readlist.remove(item.id)


def test_counts_by_status_and_tag(alice: User) -> None:
    pep = alice.readlist.add(PEP, "PEP 695", tags=["python", "typing"])
    alice.readlist.add(RLS, "RLS", tags=["python"])
    alice.readlist.set_status(pep.id, ReadlistItemStatus.DONE)

    assert alice.readlist.status_counts() == {
        ReadlistItemStatus.UNREAD: 1,
        ReadlistItemStatus.READING: 0,
        ReadlistItemStatus.DONE: 1,
        ReadlistItemStatus.ABANDONED: 0,
    }
    assert [(t.tag, t.item_count) for t in alice.readlist.tag_counts()] == [
        ("python", 2),
        ("typing", 1),
    ]


def test_each_user_only_sees_their_own_list(alice: User, bob: User) -> None:
    item = alice.readlist.add(PEP, "PEP 695")

    assert bob.readlist.items() == []
    assert bob.readlist.status_counts()[ReadlistItemStatus.UNREAD] == 0
    with pytest.raises(ItemNotFoundError):
        bob.readlist.set_status(item.id, ReadlistItemStatus.DONE)
    with pytest.raises(ItemNotFoundError):
        bob.readlist.remove(item.id)
    bob.readlist.add(PEP, "Bob can save the same URL")

    assert alice.readlist.item(item.id).status is ReadlistItemStatus.UNREAD


def test_owner_cannot_be_changed(alice: User, bob: User) -> None:
    """`ReadlistItemsUpdate` has `owner_id`, but the column grants leave it out."""
    item = alice.readlist.add(PEP, "PEP 695")
    bob_user = bob.client.auth.get_user()
    assert bob_user is not None

    with pytest.raises(PostgrestAPIError) as raised:
        (
            alice.client.update(ReadlistItems)
            .values({"owner_id": bob_user.user.id})
            .where(ReadlistItems.id == item.id)
            .execute()
        )

    assert raised.value.code == "42501"
