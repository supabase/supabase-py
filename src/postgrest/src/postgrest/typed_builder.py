from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal, Never, Protocol, Self, overload

from pydantic import BaseModel, TypeAdapter
from supabase_utils.http.retry import validate_retry_switch
from supabase_utils.types import JSON
from typing_extensions import deprecated

from ._projection import _Projection, _projection
from .filter import Selectable
from .partial_row import _ROWS, PartialRow
from .relation import EmbeddedScope, _requiring
from .relation import _selected as _distinct_embeds
from .table import (
    Projection,
    Table,
    TableDefinition,
    _insert_payload,
    _projection_table,
    _row_adapter,
    _rows_adapter,
    _update_payload,
)
from .table_executor import _WRITES, AsyncTableExecutor, TableExecutor
from .table_request import (
    ExplainOptions,
    ResultShape,
    TableOperation,
    TableRequest,
    TableResult,
)
from .types import CountMethod

if TYPE_CHECKING:
    from .column_expression import Column, NullableColumn
    from .filter import Filter, Ordering
    from .function_call import FunctionCall
    from .relation import Relation


class _Reads[Row, T](Protocol):
    """An entry of a `select()` list of the table whose rows are `Row`,
    read as `T`."""

    def _read(self, row: PartialRow[Row]) -> T: ...


class _ProjectionOf[Row, Model](Protocol):
    """A `Projection` subclass `Model` of the table whose rows are `Row`."""

    def _projected_table(self) -> type[Table[Row, Any, Any]]: ...

    def _projected_model(self) -> type[Model]: ...


@dataclass(frozen=True)
class CountedResponse[T]:
    """The result of a query that asked for the row count next to its data,
    see `TypedTransformBuilder.count`."""

    data: T
    """What the query resolves to without the count."""

    count: int
    """The number of rows the query matches, which `limit()` and `range()`
    do not reduce."""


@dataclass(frozen=True)
class TypedBuilder[Executor: (TableExecutor, AsyncTableExecutor), T]:
    """A typed request that is ready to run, resolving to `T`.

    The methods of the typed query builders collect a `TableRequest` without
    rendering it; `execute()` hands it to the `TableExecutor` of the client,
    waits for the `TableResult` and converts it into `T`. Every method returns
    a copy, so a builder can be kept and branched from.

    `Executor` is the executor protocol of the client: `execute()` returns
    `T` on a `SyncPostgrestClient` and an awaitable of `T` on an
    `AsyncPostgrestClient`.
    """

    request: TableRequest
    """The request `execute()` runs, as collected so far."""

    executor: Executor
    """The executor that runs it, normally the HTTP executor of the client."""

    _convert: Callable[[TableResult], T] = field(repr=False, compare=False)

    def _with(self, **changes: Any) -> Self:
        return replace(self, request=replace(self.request, **changes))

    def _with_options(self, **changes: Any) -> Self:
        return self._with(options=replace(self.request.options, **changes))

    def retry(self, enabled: bool) -> Self:
        """Switch retries on or off for this query, overriding the `retry` of
        the client. Only a GET or HEAD request is ever retried, since a write
        could take effect twice."""
        validate_retry_switch(enabled)
        return self._with_options(retry=enabled)

    def request_timeout(self, seconds: float) -> Self:
        """Fail with `SupabaseRequestTimeoutError` once a request of this query goes
        `seconds` without progress, overriding the timeout of the client."""
        return self._with_options(timeout=seconds)

    @overload
    def execute(self: TypedBuilder[TableExecutor, T]) -> T: ...
    @overload
    def execute(self: TypedBuilder[AsyncTableExecutor, T]) -> Awaitable[T]: ...
    def execute(self: TypedBuilder[Any, T]) -> T | Awaitable[T]:
        """Run the request and convert its result.

        Raises `ValueError` for a request the executor cannot send as it is,
        `PostgrestAPIError` for an answer that is not a success, and
        `pydantic.ValidationError` for rows that do not decode into the row
        type of the table.
        """
        result = self.executor.execute(self.request)
        if isinstance(result, TableResult):
            return self._convert(result)
        return _converted(result, self._convert)


async def _converted[T](
    result: Awaitable[TableResult], convert: Callable[[TableResult], T]
) -> T:
    return convert(await result)


@dataclass(frozen=True)
class TypedTransformBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row, T](
    TypedBuilder[Executor, T]
):
    """The typed counterpart of the select, mutation and shape methods of the
    string builders.

    `Row` is the row type of the table and `T` what the request resolves to.
    The sort keys, the row window and the shape of the result are set here;
    `where()` lives on the `TypedFilterBuilder` the query starts as, so a
    filter comes before a shape such as `csv()`.
    """

    # region generated by .github/scripts/generate_select_overloads.py
    @overload
    def returning(self) -> TypedTransformBuilder[Executor, Row, list[Row]]: ...
    @overload
    def returning[Model](
        self, model: _ProjectionOf[Row, Model], /
    ) -> TypedTransformBuilder[Executor, Row, list[Model]]: ...
    @overload
    def returning[T1](
        self,
        entry1: _Reads[Row, T1],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1]]]: ...
    @overload
    def returning[T1, T2](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1, T2]]]: ...
    @overload
    def returning[T1, T2, T3](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1, T2, T3]]]: ...
    @overload
    def returning[T1, T2, T3, T4](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1, T2, T3, T4]]]: ...
    @overload
    def returning[T1, T2, T3, T4, T5](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1, T2, T3, T4, T5]]]: ...
    @overload
    def returning[T1, T2, T3, T4, T5, T6](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        /,
    ) -> TypedTransformBuilder[Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6]]]: ...
    @overload
    def returning[T1, T2, T3, T4, T5, T6, T7](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        /,
    ) -> TypedTransformBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7]]
    ]: ...
    @overload
    def returning[T1, T2, T3, T4, T5, T6, T7, T8](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        /,
    ) -> TypedTransformBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8]]
    ]: ...
    @overload
    def returning[T1, T2, T3, T4, T5, T6, T7, T8, T9](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        entry9: _Reads[Row, T9],
        /,
    ) -> TypedTransformBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8, T9]]
    ]: ...
    @overload
    def returning[T1, T2, T3, T4, T5, T6, T7, T8, T9, T10](
        self,
        entry1: _Reads[Row, T1],
        entry2: _Reads[Row, T2],
        entry3: _Reads[Row, T3],
        entry4: _Reads[Row, T4],
        entry5: _Reads[Row, T5],
        entry6: _Reads[Row, T6],
        entry7: _Reads[Row, T7],
        entry8: _Reads[Row, T8],
        entry9: _Reads[Row, T9],
        entry10: _Reads[Row, T10],
        /,
    ) -> TypedTransformBuilder[
        Executor, Row, list[tuple[T1, T2, T3, T4, T5, T6, T7, T8, T9, T10]]
    ]: ...
    # endregion
    def returning(
        self, *entries: object
    ) -> TypedTransformBuilder[Executor, Row, list[Any]]:
        """Return the rows a write affected, read as `select()` reads rows:

            book = (
                client.insert(Books)
                .values({"title": "Dune"})
                .returning()
                .single()
                .execute()
            )
            ids = client.delete(Books).where(Books.id < 10).returning(Books.id).execute()

        Without entries it returns every column, decoded into `Row`. With a
        `Projection` it returns the columns of the model, decoded into it,
        and with columns it returns a tuple of their values per row. Without
        it a write resolves to `None`.

        Args:
            *entries: Nothing, a `Projection` subclass, or the entries of the
                table to return.

        Returns:
            This request, resolving to the returned rows.

        Raises:
            ValueError: For two embeds of the same relation.
            TypeError: For an entry that is neither a `Projection` nor an
                entry of a `select()` list, for a `Projection` or an entry
                of another table, and for a model that does not match the
                table, see `Projection`.
        """
        table = self.request.table
        if self.request.operation is not TableOperation.RPC:
            _check_returned_table(table, entries)
        columns, convert = _returned(table, entries)
        request = replace(
            self.request, columns=columns, shape=ResultShape.ROWS, returning=True
        )
        return TypedTransformBuilder(request, self.executor, convert)

    def order(self, ordering: Ordering[Row]) -> Self:
        """Sort the rows by `ordering`, a column with a direction and a null
        placement when they matter:

            .order(Books.title)                        # order=title
            .order(Books.priority.desc())              # order=priority.desc
            .order(Books.due_date.asc().nulls_first())  # order=due_date.asc.nullsfirst

        Repeated calls append, so the second key breaks ties in the first.
        """
        return self._with(orderings=(*self.request.orderings, ordering))

    def limit(self, count: int) -> Self:
        """Return at most `count` rows."""
        return self._with(limit=count)

    def range(self, start: int, end: int) -> Self:
        """Return the rows from index `start` to index `end`, both included,
        as the string builder's `range()` does.

        Raises `ValueError` when `end` is less than `start`.
        """
        if end < start:
            raise ValueError(
                f"range() needs end ({end}) to be at least start ({start})"
            )
        return self._with(offset=start, limit=end - start + 1)

    def embedded[Target](
        self,
        relation: Relation[Row, Target],
        scope: Callable[[EmbeddedScope[Target]], EmbeddedScope[Target]],
    ) -> Self:
        """Filter, sort and limit the rows embedded through `relation`, per
        parent row, with the methods of the `EmbeddedScope` that `scope`
        gets:

            authors = (
                client.select(Authors.name, Authors.books.select([Books.title]))
                .embedded(
                    Authors.books,
                    lambda books: books.order(Books.published_on.desc()).limit(1),
                )
                .execute()
            )

        A filter in `scope` narrows the embedded rows only, so an author
        with no matching book still comes back, with an empty list; see
        `requiring()` to drop such rows instead.

        `relation` has to be embedded in the `select()` list, so a write
        needs a trailing `returning()` that embeds it; `execute()` raises
        `ValueError` otherwise.
        """
        return self._with(
            embedded_scopes=(
                *self.request.embedded_scopes,
                scope(EmbeddedScope(relation)),
            )
        )

    def requiring[Target](
        self,
        relation: Relation[Row, Target],
        scope: Callable[[EmbeddedScope[Target]], EmbeddedScope[Target]] | None = None,
    ) -> Self:
        """Drop the rows that have no row embedded through `relation`, an
        inner join, with `scope` applied to the embedded rows as in
        `embedded()`:

            authors = (
                client.select(Authors.name, Authors.books.select([Books.title]))
                .requiring(
                    Authors.books,
                    lambda books: books.where(Books.title.ilike("%dune%")),
                )
                .execute()
            )
            # select=name,books!inner(title)&books.title=ilike.%dune%

        See `Relation.is_null()` for a test that composes with `|`. A write
        would still affect the rows without a match and only leave them out
        of its response, so `execute()` raises `ValueError` for `requiring()`
        after one; nested in the scope of `embedded()` it is accepted, since
        it narrows embedded rows only.
        """
        return self._with(
            embedded_scopes=(
                *self.request.embedded_scopes,
                _requiring(relation, scope),
            )
        )

    def strip_nulls(self) -> Self:
        """Leave the `NULL` values out of the returned rows, with the
        `nulls=stripped` variant of the `Accept` header.

        Only available in PostgREST v11.2+. A row of every column is then
        decoded with keys missing, so `Row` needs a default for every field
        that can be `NULL`, and a selected column reads as `None`. It
        cannot be combined with `csv()`, `geojson()` or `explain()`.
        """
        return self._with(strip_nulls=True)

    def dry_run(self) -> Self:
        """Run the request and roll the transaction back, so that nothing is
        persisted while the result is what it would have been:

            book = (
                client.insert(Books)
                .values(row)
                .returning()
                .single()
                .dry_run()
                .execute()
            )

        PostgREST rolls back only when its `db-tx-end` setting allows the
        override; `execute()` raises `PostgrestAPIError` when the response shows that
        it committed instead.
        """
        return self._with(dry_run=True)

    def max_affected(self, value: int) -> Self:
        """Fail the request when it would affect more than `value` rows.

        Only available in PostgREST v13+ and only for an update or a delete.
        """
        return self._with(max_affected=value)

    def csv[Element](
        self: TypedTransformBuilder[Executor, Row, list[Element]],
    ) -> TypedTransformBuilder[Executor, Row, str]:
        """Resolve to the rows rendered as csv text.

        It applies to a query that resolves to a list, so a write needs
        `returning()` first.
        """
        request = replace(self.request, shape=ResultShape.CSV)
        return TypedTransformBuilder(request, self.executor, _text)

    def head(self) -> TypedBuilder[Executor, None]:
        """Send a `HEAD` request, which carries no rows back, and resolve to
        `None`. See `count()` to count rows without reading them.

        Raises `ValueError` after an insert, upsert, update or delete, which
        a `HEAD` request cannot perform.
        """
        if self.request.operation in _WRITES:
            raise ValueError(
                f"head() applies to a select, not to the {self.request.operation}"
            )
        request = replace(self.request, shape=ResultShape.HEAD)
        return TypedBuilder(request, self.executor, _none)

    def geojson[Element](
        self: TypedTransformBuilder[Executor, Row, list[Element]],
    ) -> TypedBuilder[Executor, dict[str, JSON]]:
        """Resolve to the rows as one GeoJSON `FeatureCollection`, which
        needs the PostGIS extension.

        It applies to a query that resolves to a list, so a write needs
        `returning()` first.
        """
        request = replace(self.request, shape=ResultShape.GEOJSON)
        return TypedBuilder(request, self.executor, _object)

    @overload
    def explain(
        self,
        *,
        analyze: bool = ...,
        verbose: bool = ...,
        settings: bool = ...,
        buffers: bool = ...,
        wal: bool = ...,
        format: Literal["text"] = ...,
    ) -> TypedBuilder[Executor, str]: ...
    @overload
    def explain(
        self,
        *,
        analyze: bool = ...,
        verbose: bool = ...,
        settings: bool = ...,
        buffers: bool = ...,
        wal: bool = ...,
        format: Literal["json"],
    ) -> TypedBuilder[Executor, JSON]: ...
    def explain(
        self,
        *,
        analyze: bool = False,
        verbose: bool = False,
        settings: bool = False,
        buffers: bool = False,
        wal: bool = False,
        format: Literal["text", "json"] = "text",
    ) -> TypedBuilder[Executor, str] | TypedBuilder[Executor, JSON]:
        """Resolve to the query plan of the request instead of its rows, as
        text or, with `format="json"`, as decoded JSON.

        The options are the ones of PostgreSQL's `EXPLAIN`. PostgREST only
        answers when its `db-plan-enabled` setting is on.
        """
        options = ExplainOptions(
            analyze=analyze,
            verbose=verbose,
            settings=settings,
            buffers=buffers,
            wal=wal,
            format=format,
        )
        request = replace(self.request, shape=ResultShape.EXPLAIN, explain=options)
        if format == "text":
            return TypedBuilder(request, self.executor, _text)
        return TypedBuilder(request, self.executor, _value)

    def count(
        self, method: CountMethod = CountMethod.EXACT
    ) -> TypedCountedBuilder[Executor, T]:
        """Ask for the number of rows the request matches next to its data:

            response = client.select(Books).count().execute()
            books: list[BooksRow] = response.data
            total: int = response.count

        `method` is how PostgREST counts; `limit()` and `range()` do not
        reduce the count. Follow it with `head()` to count without reading
        rows.
        """
        convert = self._convert

        def counted(result: TableResult) -> CountedResponse[T]:
            return CountedResponse(convert(result), _count(result))

        request = replace(self.request, count=method)
        return TypedCountedBuilder(request, self.executor, counted)

    def single[Element](
        self: TypedTransformBuilder[Executor, Row, list[Element]],
    ) -> TypedTransformBuilder[Executor, Row, Element]:
        """Resolve to the one row of the result instead of a list of rows.

        PostgREST answers with an error when the result holds any other
        number of rows. It applies to a query that resolves to a list, so a
        write needs `returning()` first.
        """
        request = replace(self.request, shape=ResultShape.SINGLE)
        return TypedTransformBuilder(request, self.executor, _one(self._convert))

    def maybe_single[Element](
        self: TypedTransformBuilder[Executor, Row, list[Element]],
    ) -> TypedTransformBuilder[Executor, Row, Element | None]:
        """Resolve to the one row of the result, or `None` when it is empty.

        `execute()` raises `PostgrestAPIError` when the result holds more than one
        row. It applies to a query that resolves to a list, so a write needs
        `returning()` first.
        """
        request = replace(self.request, shape=ResultShape.MAYBE_SINGLE)
        return TypedTransformBuilder(request, self.executor, _maybe_one(self._convert))

    @overload
    def scalars[Scalar](
        self: TypedFilterBuilder[Executor, Row, list[tuple[Scalar]]],
    ) -> TypedFilterBuilder[Executor, Row, list[Scalar]]: ...
    @overload
    def scalars[Scalar](
        self: TypedTransformBuilder[Executor, Row, list[tuple[Scalar]]],
    ) -> TypedTransformBuilder[Executor, Row, list[Scalar]]: ...
    def scalars(
        self: TypedTransformBuilder[Executor, Row, list[tuple[Any]]],
    ) -> TypedTransformBuilder[Executor, Row, list[Any]]:
        """Resolve to the values of the one selected entry instead of a
        1-tuple per row, as `Session.scalars()` does in SQLAlchemy.

        Only the decoding changes, the request stays the same. It applies to
        a `select()` or a `returning()` of one column, expression or embed,
        before `single()` or `maybe_single()`.

        Returns:
            This request, resolving to a list of the values.

        Raises:
            TypeError: For a request that does not read one entry as a
                1-tuple per row, such as a `select()` of a `Table`, a
                `Projection` or several columns.

        Examples:
            Read the ids of the books:

            ```python
            ids = client.select(Books.id).scalars().execute()
            ```

            Read one aggregate:

            ```python
            total = client.select(Books.pages.sum()).scalars().single().execute()
            ```

            Read the ids of inserted rows:

            ```python
            new_ids = (
                client.insert(Books).values(*rows).returning(Books.id).scalars().execute()
            )
            ```
        """
        if not (isinstance(self._convert, _Tuples) and len(self._convert.columns) == 1):
            raise TypeError(
                "scalars() applies to a select() or returning() of one entry, "
                "before single() or maybe_single()"
            )
        return replace(self, _convert=_scalars(self._convert))


@dataclass(frozen=True)
class TypedFilterBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row, T](
    TypedTransformBuilder[Executor, Row, T]
):
    """A typed query that still takes filters, see `where()`."""

    def where(self, filter: Filter[Row]) -> Self:
        """Only the rows satisfying `filter`, built from the operator methods
        of the columns and composed with `&`, `|` and `~`:

            books = (
                client.select(Books)
                .where(((Books.is_done == False) & (Books.priority > 3)) | (Books.id == 7))
                .execute()
            )

        A filter is a value, so it can be assembled before the query:

            filter = Books.is_done.eq(False)
            if priority is not None:
                filter = filter & (Books.priority >= priority)

        Repeated calls combine with `&`. A filter on another table is a type
        error.
        """
        return self._with(filter=_and_filter(self.request.filter, filter))


@dataclass(frozen=True)
class TypedCountedBuilder[Executor: (TableExecutor, AsyncTableExecutor), T](
    TypedBuilder[Executor, CountedResponse[T]]
):
    """A query that resolves to its result and the number of rows it
    matches, see `TypedTransformBuilder.count`."""

    def head(self) -> TypedBuilder[Executor, int]:
        """Send a `HEAD` request, which carries no rows back, and resolve to
        the count alone:

            unread = (
                client.select(Books).where(Books.is_read == False).count().head().execute()
            )

        Returns:
            This request as a `HEAD` request, resolving to the count.

        Raises:
            ValueError: After an insert, upsert, update or delete, which a
                `HEAD` request cannot perform.
        """
        if self.request.operation in _WRITES:
            raise ValueError(
                f"head() applies to a select, not to the {self.request.operation}"
            )
        request = replace(self.request, shape=ResultShape.HEAD)
        return TypedBuilder(request, self.executor, _count)


class _CallWhereOrAllFirst:
    """The `self` type of `TypedMutationBuilder.execute`, which no builder
    is, so a type checker names it in the error for an update or a delete
    run without `where()` or `all()`."""


@dataclass(frozen=True)
class TypedMutationBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row]:
    """An update or a delete that does not say yet which rows it affects.

    It cannot run yet: a filter has to be added with `where()`, or every row
    chosen on purpose with `all()`, before there is a request to run, so a
    forgotten filter cannot write the whole table.
    """

    request: TableRequest
    """The request so far, without a filter."""

    executor: Executor
    """The executor that will run it."""

    @deprecated(
        "call where() to choose the rows to affect, or all() for every row, "
        "before execute()",
        category=None,
    )
    # pyrefly: ignore[invalid-annotation]
    def execute(self: _CallWhereOrAllFirst) -> Any:
        """A type error that says to call `where()` or `all()` first, which
        return the request that can run.

        Returns:
            Nothing, since it always raises. The return type is `Any` so that
            awaiting it on an async client adds no second error.

        Raises:
            TypeError: Always, since the rows to affect are not chosen yet.
        """
        raise TypeError("an update or a delete needs where() or all() before execute()")

    def where(self, filter: Filter[Row]) -> TypedFilterBuilder[Executor, Row, None]:
        """Only the rows satisfying `filter`, see `TypedFilterBuilder.where`:

        client.delete(Books).where(Books.id == 1).execute()
        """
        return self.all().where(filter)

    def all(self) -> TypedFilterBuilder[Executor, Row, None]:
        """Every row of the table, on purpose:

            client.delete(Books).all().execute()

        A filter can still be added afterwards, and `max_affected()` bounds
        how many rows the request may touch.
        """
        return TypedFilterBuilder(self.request, self.executor, _none)


@dataclass(frozen=True)
class TypedInsertBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row, Insert]:
    """An insert into a table that does not have its rows yet, returned by
    `PostgrestClient.insert`; see `values()`."""

    table: TableDefinition[Row, Insert, Any]
    """The table the rows are inserted into."""

    executor: Executor
    """The executor that will run the insert."""

    def values(
        self, row: Insert, /, *rows: Insert
    ) -> TypedInsertValuesBuilder[Executor, Row]:
        """Insert `row` and `rows`, one request for all of them:

            client.insert(Books).values({"title": "Dune"}).execute()
            client.insert(Books).values({"title": "Dune"}, {"title": "Emma"}).execute()
            client.insert(Books).values(*new_books).execute()

        A row is a mapping of column names to values, the `Insert` type of
        the table. A column left out of a row gets its database default, even
        when another row of the same request sets it; `None` writes `NULL`.
        Values are serialized the way pydantic serializes them, so a `date`
        or a `UUID` can be given as it is, and `bytes` is sent as the `\\x`
        hex text PostgreSQL reads for `bytea`. On a table with an
        `insert_type`, every row is validated against it and sent by alias.

        The request resolves to `None`; a trailing `returning()` returns the
        inserted rows instead.

        Args:
            row: The first row, of the `Insert` type.
            *rows: The other rows.

        Returns:
            The insert, which can still decide what happens on a conflict.

        Raises:
            pydantic.ValidationError: For a row that does not validate
                against the `insert_type`, including one that is not a
                mapping at all. Each error is located by the index of the
                row, `(1, "title")` for the title of the second row.
            TypeError: On a table without an `insert_type`, for a row that
                is not a mapping.
        """
        request = TableRequest(
            table=self.table,
            operation=TableOperation.INSERT,
            payload=_insert_payload(self.table, (row, *rows), "insert"),
            shape=ResultShape.NONE,
        )
        return TypedInsertValuesBuilder(request, self.executor, _none)


@dataclass(frozen=True)
class TypedInsertValuesBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row](
    TypedTransformBuilder[Executor, Row, None]
):
    """An insert with its rows, which can still decide what happens to a row
    that conflicts with an existing one."""

    def on_conflict_do_update(
        self, *columns: Column[Row, Any] | NullableColumn[Row, Any]
    ) -> TypedTransformBuilder[Executor, Row, None]:
        """Merge each row into the existing row it conflicts with, an
        upsert:

            client.insert(Users).values(
                {"email": "a@example.com", "name": "Ada"}
            ).on_conflict_do_update(Users.email).execute()

        `columns` are the columns of the unique constraint to merge on;
        without them the primary key is the target.
        """
        return self._upsert(columns, ignore_duplicates=False)

    def on_conflict_do_nothing(
        self, *columns: Column[Row, Any] | NullableColumn[Row, Any]
    ) -> TypedTransformBuilder[Executor, Row, None]:
        """Skip each row that conflicts with an existing one:

            client.insert(Users).values(
                {"email": "a@example.com", "name": "Ada"}
            ).on_conflict_do_nothing(Users.email).execute()

        `columns` are the columns of the unique constraint to test; without
        them the primary key is the target.
        """
        return self._upsert(columns, ignore_duplicates=True)

    def _upsert(
        self,
        columns: tuple[Column[Row, Any] | NullableColumn[Row, Any], ...],
        *,
        ignore_duplicates: bool,
    ) -> TypedTransformBuilder[Executor, Row, None]:
        request = replace(
            self.request,
            operation=TableOperation.UPSERT,
            on_conflict=columns or None,
            ignore_duplicates=ignore_duplicates,
        )
        return TypedTransformBuilder(request, self.executor, self._convert)


@dataclass(frozen=True)
class TypedUpdateBuilder[Executor: (TableExecutor, AsyncTableExecutor), Row, Update]:
    """An update of a table that does not have its values yet, returned by
    `PostgrestClient.update`; see `values()`."""

    table: TableDefinition[Row, Any, Update]
    """The table whose rows are updated."""

    executor: Executor
    """The executor that will run the update."""

    def values(self, values: Update) -> TypedMutationBuilder[Executor, Row]:
        """Set the columns of `values`, the `Update` type of the table, on
        the rows chosen with `where()`, or on every row with `all()`:

            client.update(Books).values({"title": "x"}).where(Books.id == 1).execute()

        Nothing is sent before one of them is called. The request resolves to
        `None`; a trailing `returning()` returns the updated rows instead. On
        a table with an `update_type`, `values` is validated against it and
        sent by alias.

        Args:
            values: The columns to set, of the `Update` type.

        Returns:
            The update, which needs `where()` or `all()` before it can run.

        Raises:
            pydantic.ValidationError: For `values` that does not validate
                against the `update_type`, including `values` that is not a
                mapping.
            TypeError: On a table without an `update_type`, for `values`
                that is not a mapping.
        """
        request = TableRequest(
            table=self.table,
            operation=TableOperation.UPDATE,
            payload=_update_payload(self.table, values),
            shape=ResultShape.NONE,
        )
        return TypedMutationBuilder(request, self.executor)


def _select_builder[Executor: (TableExecutor, AsyncTableExecutor)](
    executor: Executor, entries: tuple[object, ...]
) -> TypedFilterBuilder[Executor, Any, list[Any]]:
    """The query `PostgrestClient.select` builds for `entries`: every column
    of a `Table` subclass, the columns of a `Projection` or a tuple of
    columns of one table."""
    match entries:
        case (type() as table,) if issubclass(table, Table):
            definition: TableDefinition[Any, Any, Any] = table.__table__
            columns: tuple[Selectable[Any], ...] = ()
            convert = _rows(definition.row_type)
        case (type() as model,) if issubclass(model, Projection):
            definition = _projection_table(model).__table__
            columns, convert = _returned(definition, entries)
        case _:
            selected = _selectables(entries)
            definition = _table_of(selected)
            columns, convert = _returned(definition, selected)
    request = TableRequest(
        table=definition, operation=TableOperation.SELECT, columns=columns
    )
    return TypedFilterBuilder(request, executor, convert)


def _delete_builder[Executor: (TableExecutor, AsyncTableExecutor)](
    executor: Executor, table: type[Table[Any, Any, Any]]
) -> TypedMutationBuilder[Executor, Any]:
    request = TableRequest(
        table=table.__table__, operation=TableOperation.DELETE, shape=ResultShape.NONE
    )
    return TypedMutationBuilder(request, executor)


def _returned(
    table: TableDefinition[Any, Any, Any], entries: tuple[object, ...]
) -> tuple[tuple[Selectable[Any], ...], Callable[[TableResult], list[Any]]]:
    """The `select` list of `entries` read from `table` and the conversion
    of the response rows: every column decoded into the row type without
    entries, the columns of a `Projection` decoded into it, or a tuple of
    the values of the entries."""
    match entries:
        case ():
            return (), _rows(table.row_type)
        case (type() as model,) if issubclass(model, Projection):
            projection = _projection(table, model)
            return projection.columns, _projected_rows(projection, model)
        case _:
            selected = _distinct_embeds(_selectables(entries))
            return selected, _Tuples(table, selected)


def _check_returned_table(
    table: TableDefinition[Any, Any, Any], entries: tuple[object, ...]
) -> None:
    """Raises `TypeError` for a `Projection` of another table than `table`,
    or an entry declared on another one, which a write cannot return."""
    for entry in entries:
        match entry:
            case type() if issubclass(entry, Projection):
                owner: type | None = _projection_table(entry)
            case Selectable():
                owner = entry._table
            case _:
                continue
        if (
            owner is not None
            and issubclass(owner, Table)
            and "__table__" in owner.__dict__
            and owner.__table__ != table
        ):
            raise TypeError(
                f"returning() returns entries of {table.name}, not of {owner.__name__}"
            )


def _selectables(entries: tuple[object, ...]) -> tuple[Selectable[Any], ...]:
    """`entries` as entries of a `select` list.

    Raises `TypeError` for an entry that is not one, such as a model that is
    no `Projection`, or a `Projection` next to other entries.
    """
    selected: list[Selectable[Any]] = []
    for entry in entries:
        if not isinstance(entry, Selectable):
            raise TypeError(
                "select() takes a Table subclass, a Projection subclass or "
                f"columns of one table, not {entry!r}"
            )
        selected.append(entry)
    return tuple(selected)


def _table_of(entries: tuple[Selectable[Any], ...]) -> TableDefinition[Any, Any, Any]:
    """The table the entries of a `select` list are declared on.

    Raises `TypeError` when no entry is declared on a `Table` subclass, or
    when entries are declared on different ones: PostgREST reads one table
    and embeds the rows of related ones through relations.
    """
    owners = {entry._table for entry in entries if entry._table is not None}
    if not owners:
        raise TypeError(
            "select() needs a column declared on a Table subclass to know the "
            "table to read"
        )
    if len(owners) > 1:
        names = ", ".join(sorted(owner.__name__ for owner in owners))
        raise TypeError(
            f"select() reads one table, not {names}; embed the rows of a "
            "related table through a relation of the table instead"
        )
    (owner,) = owners
    if not issubclass(owner, Table):
        raise TypeError(f"select() needs columns of a Table subclass, not {owner!r}")
    definition: TableDefinition[Any, Any, Any] = owner.__table__
    return definition


def _function_call_builder[Executor: (TableExecutor, AsyncTableExecutor)](
    call: FunctionCall[Any, Any], executor: Executor
) -> TypedFilterBuilder[Executor, Any, Any] | TypedBuilder[Executor, Any]:
    """The typed builder that runs `call` through `executor`: one that takes
    filters for a call that returns rows, and one that only runs for a call
    that returns a value."""
    table = TableDefinition[Any, Never, Never](
        call.name, call.return_type, schema=call.schema
    )
    request = TableRequest(
        table=table,
        operation=TableOperation.RPC,
        payload=dict(call.arguments),
        read_only=call.read_only,
        shape=call.shape,
    )
    if call.shape is ResultShape.ROWS:
        return TypedFilterBuilder(request, executor, _rows(table.row_type))
    return TypedBuilder(request, executor, _decoded_value(call.return_type))


def _decoded_value(result_type: type[Any]) -> Callable[[TableResult], Any]:
    adapter = _row_adapter(result_type)
    return lambda result: (
        None if result.data is None else adapter.validate_python(result.data)
    )


_TEXT = TypeAdapter(str)
_OBJECT = TypeAdapter(dict[str, JSON])


def _rows[Row](row_type: type[Row]) -> Callable[[TableResult], list[Row]]:
    adapter = _rows_adapter(row_type)
    return lambda result: adapter.validate_python(result.data)


@dataclass(frozen=True)
class _Tuples[Row]:
    """Converts the response rows into a tuple of the values of `columns`
    per row."""

    table: TableDefinition[Row, Any, Any]
    columns: tuple[Selectable[Row], ...]

    def __call__(self, result: TableResult) -> list[tuple[Any, ...]]:
        rows = (
            PartialRow(self.table, self.columns, row)
            for row in _ROWS.validate_python(result.data)
        )
        return [tuple(column._read(row) for column in self.columns) for row in rows]


def _projected_rows[Model: BaseModel](
    projection: _Projection, model: type[Model]
) -> Callable[[TableResult], list[Model]]:
    adapter = _rows_adapter(model)
    return lambda result: adapter.validate_python(
        [projection.keyed(row) for row in _ROWS.validate_python(result.data)]
    )


def _one[Element](
    convert: Callable[[TableResult], list[Element]],
) -> Callable[[TableResult], Element]:
    """Converts the one row of a result the way `convert` converts a list of
    rows, so the same element type comes out of both."""

    def one(result: TableResult) -> Element:
        (row,) = convert(replace(result, data=[result.data]))
        return row

    return one


def _scalars[Scalar](
    convert: Callable[[TableResult], list[tuple[Scalar]]],
) -> Callable[[TableResult], list[Scalar]]:
    return lambda result: [value for (value,) in convert(result)]


def _maybe_one[Element](
    convert: Callable[[TableResult], list[Element]],
) -> Callable[[TableResult], Element | None]:
    one = _one(convert)
    return lambda result: None if result.data is None else one(result)


def _none(result: TableResult) -> None:
    return None


def _text(result: TableResult) -> str:
    return _TEXT.validate_python(result.data)


def _object(result: TableResult) -> dict[str, JSON]:
    return _OBJECT.validate_python(result.data)


def _value(result: TableResult) -> JSON:
    return result.data


def _count(result: TableResult) -> int:
    if result.count is None:
        raise ValueError(
            "The executor returned no count for a request that asked for one"
        )
    return result.count


def _and_filter(current: Filter[Any] | None, filter: Filter[Any]) -> Filter[Any]:
    """`filter` combined with the filter `current` a request carries, when
    it carries one."""
    return filter if current is None else current & filter
