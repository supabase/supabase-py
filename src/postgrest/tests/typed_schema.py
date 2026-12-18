"""The tables of the typed query builder tests, declared by hand the way the
generator will declare them, over the schema of
`supabase/migrations/20240102000000_postgrest_typed_api.sql`,
`20240106000000_postgrest_relations.sql`,
`20240109000000_postgrest_server_time.sql`,
`20240110000000_postgrest_numeric.sql`,
`20261218120000_postgrest_vector.sql` and
`20261218130000_postgrest_ranges.sql` at the root of the repository."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal, Never, NotRequired, TypedDict

from pydantic import AllowInfNan, BaseModel, JsonValue

from postgrest import (
    Column,
    ComputedField,
    Multirange,
    NullableColumn,
    Range,
    Table,
    ToManyRelation,
    ToOneRelation,
    Vector,
)


class BooksRow(BaseModel):
    id: int
    title: str
    isbn: str | None = None
    pages: int
    published_on: date | None = None
    tags: list[str]
    metadata: dict[str, JsonValue] | None = None


class BooksInsert(TypedDict):
    id: NotRequired[int]
    title: str
    isbn: NotRequired[str | None]
    pages: NotRequired[int]
    published_on: NotRequired[date | None]
    tags: NotRequired[list[str]]
    metadata: NotRequired[dict[str, JsonValue] | None]


class BooksUpdate(TypedDict, total=False):
    id: int
    title: str
    isbn: str | None
    pages: int
    published_on: date | None
    tags: list[str]
    metadata: dict[str, JsonValue] | None


class Books(Table[BooksRow, BooksInsert, BooksUpdate]):
    __tablename__ = "books"
    id = Column[BooksRow, int]("id")
    title = Column[BooksRow, str]("title")
    isbn = NullableColumn[BooksRow, str]("isbn")
    pages = Column[BooksRow, int]("pages")
    published_on = NullableColumn[BooksRow, date]("published_on")
    tags = Column[BooksRow, list[str]]("tags")
    metadata = NullableColumn[BooksRow, JsonValue]("metadata")
    title_upper = ComputedField[BooksRow, str]("title_upper")
    next_publication = ComputedField[BooksRow, date]("next_publication", date)
    __primary_key__ = (id,)
    __computed_fields__ = (title_upper, next_publication)
    __schema__ = "postgrest_tests"


class BookTitlesRow(BaseModel):
    id: int
    title: str


class BookTitles(Table[BookTitlesRow, Never, Never]):
    __tablename__ = "book_titles"
    id = Column[BookTitlesRow, int]("id")
    title = Column[BookTitlesRow, str]("title")


class PlacesRow(BaseModel):
    id: int
    name: str
    location: dict[str, JsonValue] | None = None


class Places(Table[PlacesRow, Never, Never]):
    __tablename__ = "places"
    id = Column[PlacesRow, int]("id")
    name = Column[PlacesRow, str]("name")
    __primary_key__ = (id,)


class AuthorsRow(BaseModel):
    id: int
    name: str
    born_on: date | None = None


class NovelsRow(BaseModel):
    id: int
    title: str
    author_id: int | None = None


class Authors(Table[AuthorsRow, Never, Never]):
    __tablename__ = "authors"
    id = Column[AuthorsRow, int]("id")
    name = Column[AuthorsRow, str]("name")
    born_on = NullableColumn[AuthorsRow, date]("born_on")
    novels = ToManyRelation[AuthorsRow, NovelsRow](
        "novels", NovelsRow, target_table=lambda: Novels
    )
    __primary_key__ = (id,)
    __relations__ = (novels,)


class Novels(Table[NovelsRow, Never, dict[str, Any]]):
    __tablename__ = "novels"
    id = Column[NovelsRow, int]("id")
    title = Column[NovelsRow, str]("title")
    author_id = NullableColumn[NovelsRow, int]("author_id")
    author = ToOneRelation[NovelsRow, AuthorsRow](
        "authors",
        AuthorsRow,
        constraint="novels_author_id_fkey",
        target_table=lambda: Authors,
    )
    __primary_key__ = (id,)
    __relations__ = (author,)


class EventsRow(BaseModel):
    id: int
    name: str
    happened_at: datetime


class EventsInsert(TypedDict):
    id: NotRequired[int]
    name: str
    happened_at: datetime | Literal["now"]


class EventsUpdate(TypedDict, total=False):
    id: int
    name: str
    happened_at: datetime | Literal["now"]


class Events(Table[EventsRow, EventsInsert, EventsUpdate]):
    __tablename__ = "events"
    id = Column[EventsRow, int]("id")
    name = Column[EventsRow, str]("name")
    happened_at = Column[EventsRow, datetime]("happened_at")
    __primary_key__ = (id,)


class PricesRow(BaseModel):
    id: int
    amount: Annotated[Decimal, AllowInfNan()]
    ratio: Annotated[Decimal, AllowInfNan()] | None = None


class PricesInsert(TypedDict):
    id: NotRequired[int]
    amount: Annotated[Decimal, AllowInfNan()]
    ratio: NotRequired[Annotated[Decimal, AllowInfNan()] | None]


class PricesUpdate(TypedDict, total=False):
    id: int
    amount: Annotated[Decimal, AllowInfNan()]
    ratio: Annotated[Decimal, AllowInfNan()] | None


class Prices(Table[PricesRow, PricesInsert, PricesUpdate]):
    __tablename__ = "prices"
    id = Column[PricesRow, int]("id")
    amount = Column[PricesRow, Decimal]("amount")
    ratio = NullableColumn[PricesRow, Decimal]("ratio")
    __primary_key__ = (id,)


class EmbeddingsRow(BaseModel):
    id: int
    embedding: Vector
    half: Vector | None = None


class EmbeddingsInsert(TypedDict):
    id: NotRequired[int]
    embedding: list[float]
    half: NotRequired[list[float] | None]


class EmbeddingsUpdate(TypedDict, total=False):
    id: int
    embedding: list[float]
    half: list[float] | None


class Embeddings(Table[EmbeddingsRow, EmbeddingsInsert, EmbeddingsUpdate]):
    __tablename__ = "embeddings"
    id = Column[EmbeddingsRow, int]("id")
    embedding = Column[EmbeddingsRow, list[float]]("embedding")
    half = NullableColumn[EmbeddingsRow, list[float]]("half")
    __primary_key__ = (id,)


class BookingsRow(BaseModel):
    id: int
    seats: Range[int]
    during: Range[datetime] | None = None
    season: Range[date] | None = None
    price_band: Range[Annotated[Decimal, AllowInfNan()]] | None = None
    free_seats: Multirange[int] | None = None
    stays: Multirange[datetime] | None = None


class BookingsInsert(TypedDict):
    id: NotRequired[int]
    seats: Range[int]
    during: NotRequired[Range[datetime] | None]
    season: NotRequired[Range[date] | None]
    price_band: NotRequired[Range[Annotated[Decimal, AllowInfNan()]] | None]
    free_seats: NotRequired[Multirange[int] | None]
    stays: NotRequired[Multirange[datetime] | None]


class BookingsUpdate(TypedDict, total=False):
    id: int
    seats: Range[int]
    during: Range[datetime] | None
    season: Range[date] | None
    price_band: Range[Annotated[Decimal, AllowInfNan()]] | None
    free_seats: Multirange[int] | None
    stays: Multirange[datetime] | None


class Bookings(Table[BookingsRow, BookingsInsert, BookingsUpdate]):
    __tablename__ = "bookings"
    id = Column[BookingsRow, int]("id")
    seats = Column[BookingsRow, Range[int]]("seats")
    during = NullableColumn[BookingsRow, Range[datetime]]("during")
    season = NullableColumn[BookingsRow, Range[date]]("season")
    price_band = NullableColumn[BookingsRow, Range[Decimal]]("price_band")
    free_seats = NullableColumn[BookingsRow, Multirange[int]]("free_seats")
    stays = NullableColumn[BookingsRow, Multirange[datetime]]("stays")
    __primary_key__ = (id,)
