from datetime import date

import pytest
from pydantic import BaseModel

from postgrest import AsyncPostgrestClient, Projection
from tests.typed_schema import Authors, AuthorsRow, Novels


async def test_a_to_one_embed_reads_as_a_nested_row(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.select(
            Novels.title, Novels.author.select([Authors.name, Authors.born_on])
        )
        .order(Novels.id)
        .execute()
    )

    authors = [author for _, author in rows]
    assert [None if author is None else author[Authors.name] for author in authors] == [
        "Frank Herbert",
        "Frank Herbert",
        "William Gibson",
        None,
    ]
    first = authors[0]
    assert first is not None
    assert first[Authors.born_on] == date(1920, 10, 8)


async def test_a_to_many_embed_reads_as_a_list(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.select(
            Authors.id, Authors.novels.select([Novels.title]), Authors.novels.count()
        )
        .order(Authors.id)
        .embedded(Authors.novels, lambda novels: novels.order(Novels.title.desc()))
        .execute()
    )

    assert [[novel[Novels.title] for novel in novels] for _, novels, _ in rows] == [
        ["Dune Messiah", "Dune"],
        ["Neuromancer"],
        [],
    ]
    assert [count for _, _, count in rows] == [2, 1, 0]


async def test_an_embed_of_every_column_converts_into_the_row(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    _, author = (
        await postgrest_client.select(Novels.title, Novels.author.select())
        .where(Novels.id == 3)
        .single()
        .execute()
    )

    assert author is not None
    assert author.to_row() == AuthorsRow(
        id=2, name="William Gibson", born_on=date(1948, 3, 17)
    )


async def test_a_scope_filters_and_windows_the_embedded_rows(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.select(Authors.id, Authors.novels.select([Novels.title]))
        .order(Authors.id)
        .embedded(
            Authors.novels,
            lambda novels: novels.where(Novels.title.like("Dune%"))
            .order(Novels.id)
            .range(1, 1),
        )
        .execute()
    )

    assert [[novel[Novels.title] for novel in novels] for _, novels in rows] == [
        ["Dune Messiah"],
        [],
        [],
    ]


async def test_requiring_drops_the_rows_without_a_match(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.select(
            Authors.name, Authors.novels.select([Novels.title])
        )
        .requiring(
            Authors.novels, lambda novels: novels.where(Novels.title.eq("Neuromancer"))
        )
        .execute()
    )

    assert [name for name, _ in rows] == ["William Gibson"]


async def test_nested_embeds_and_scopes(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.select(
            Authors.id,
            Authors.novels.select([Novels.title, Novels.author.select([Authors.name])]),
        )
        .where(Authors.id.eq(1))
        .embedded(
            Authors.novels,
            lambda novels: novels.where(Novels.id.eq(2)).requiring(
                Novels.author, lambda author: author.where(Authors.id.eq(1))
            ),
        )
        .execute()
    )

    ((novel,),) = [novels for _, novels in rows]
    assert novel[Novels.title] == "Dune Messiah"
    author = novel[Novels.author]
    assert author is not None
    assert author[Authors.name] == "Frank Herbert"


async def test_is_null_filters_on_the_absence_of_an_embedded_row(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    without = (
        await postgrest_client.select(Novels.title, Novels.author.select([Authors.id]))
        .where(Novels.author.is_null() | Novels.id.eq(3))
        .order(Novels.id)
        .execute()
    )
    authors = (
        await postgrest_client.select(Authors.name, Authors.novels.select([Novels.id]))
        .where(Authors.novels.is_null())
        .execute()
    )

    assert [title for title, _ in without] == ["Neuromancer", "Anonymous"]
    assert [name for name, _ in authors] == ["Nobody"]


async def test_a_returning_write_embeds(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    rows = (
        await postgrest_client.delete(Novels)
        .where(Novels.id == 1)
        .returning(Novels.title, Novels.author.select([Authors.name]))
        .dry_run()
        .execute()
    )

    ((_, author),) = rows
    assert author is not None
    assert author[Authors.name] == "Frank Herbert"


async def test_a_relation_filter_on_a_delete_is_rejected(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    delete = postgrest_client.delete(Novels).where(
        Novels.id.eq(1) & Novels.author.is_null()
    )

    with pytest.raises(ValueError, match="applies to a read only"):
        await delete.execute()


class AuthorCard(BaseModel):
    name: str
    born_on: date | None


class NovelCard(Projection[Novels]):
    id: int
    title: str
    author: AuthorCard | None


class AuthorWithNovels(Projection[Authors]):
    name: str
    novels: list[NovelCard]


async def test_a_projection_decodes_into_a_nested_model(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    card = (
        await postgrest_client.select(NovelCard)
        .where(Novels.id.eq(1))
        .single()
        .execute()
    )

    assert card == NovelCard(
        id=1,
        title="Dune",
        author=AuthorCard(name="Frank Herbert", born_on=date(1920, 10, 8)),
    )
    assert card.model_dump_json() == (
        '{"id":1,"title":"Dune","author":'
        '{"name":"Frank Herbert","born_on":"1920-10-08"}}'
    )


async def test_a_projection_embeds_through_a_to_many_relation(
    postgrest_client: AsyncPostgrestClient,
) -> None:
    authors = (
        await postgrest_client.select(AuthorWithNovels)
        .order(Authors.id)
        .embedded(Authors.novels, lambda novels: novels.order(Novels.id))
        .execute()
    )

    assert [
        (author.name, [novel.title for novel in author.novels]) for author in authors
    ] == [
        ("Frank Herbert", ["Dune", "Dune Messiah"]),
        ("William Gibson", ["Neuromancer"]),
        ("Nobody", []),
    ]
    assert authors[0].novels[0].author == AuthorCard(
        name="Frank Herbert", born_on=date(1920, 10, 8)
    )
