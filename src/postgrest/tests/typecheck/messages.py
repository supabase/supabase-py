"""Common mistakes with the typed queries, and what the type checkers say.

`test_typecheck.py` runs mypy, pyright and pyrefly on this file and asserts
that each reports an error on every line marked `# error:` and on no other
line, and that its errors on a marked line are the ones the
`# <checker> says:` comments below it quote, so that a change cannot make a
message worse unnoticed. Deprecation reports are switched on, since a
`@deprecated` overload is how a message gets to the type checkers. The
pyrefly check of the package excludes this directory.
"""

# mypy: enable-error-code="deprecated"
# pyright: reportDeprecated=error

from __future__ import annotations

from datetime import date
from typing import NotRequired, TypedDict

from httpx import AsyncClient, Client
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncPostgrestClient,
    Column,
    NullableColumn,
    SyncPostgrestClient,
    Table,
)


class TasksRow:
    pass


class TasksInsert(TypedDict):
    id: NotRequired[int]
    title: str
    priority: NotRequired[int]
    due_on: NotRequired[date | None]


class TasksUpdate(TypedDict, total=False):
    title: str
    priority: int
    due_on: date | None


class Tasks(Table[TasksRow, TasksInsert, TasksUpdate]):
    __tablename__ = "tasks"
    id = Column[TasksRow, int]("id")
    title = Column[TasksRow, str]("title")
    priority = Column[TasksRow, int]("priority")
    due_on = NullableColumn[TasksRow, date]("due_on")


client = SyncPostgrestClient(
    "https://example.com", http_session=HttpxSession(client=Client())
)
async_client = AsyncPostgrestClient(
    "https://example.com", http_session=AsyncHttpxSession(client=AsyncClient())
)

client.insert(Tasks).values({"title": "Plan", "priority": 1}).execute()
client.insert(Tasks).values({"title": "Plan"}, {"title": "Ship"}).execute()
client.select(Tasks).where(Tasks.priority == 1).execute()
client.select(Tasks).where(Tasks.due_on.is_null()).execute()
client.update(Tasks).values({"priority": 1}).where(Tasks.id == 1).execute()
client.delete(Tasks).all().execute()

client.insert(Tasks).values({"title": "Plan", "priority": "high"})  # error: a value
# mypy says: Incompatible types (expression has type "str", TypedDict item "priority" has type "int")
# pyright says: "Literal['high']" is not assignable to "int"
# pyrefly says: `Literal['high']` is not assignable to TypedDict key `priority` with type `int`

client.insert(Tasks).values({"title": "A"}, {"title": "B", "priority": "2"})  # error:
# mypy says: Incompatible types (expression has type "str", TypedDict item "priority" has type "int")
# pyright says: "Literal['2']" is not assignable to "int"
# pyrefly says: `Literal['2']` is not assignable to TypedDict key `priority` with type `int`

client.insert(Tasks).values([{"title": "Plan"}, {"title": "Ship"}])  # error: a list
# mypy says: Argument 1 to "values" of "TypedInsertBuilder" has incompatible type "list[dict[str, str]]"; expected "TasksInsert"
# pyright says: "list[dict[str, str]]" is not assignable to "TasksInsert"
# pyrefly says: Argument `list[dict[str, str]]` is not assignable to parameter `row` with type `TasksInsert`

client.select(Tasks).where(Tasks.priority == "high")  # error: a str for an int
# mypy says: is deprecated: the value is not of the type of the expression, so this is no filter; compare with a value of that type, or use is_null() for NULL
# mypy says: Argument 1 to "where" of "TypedFilterBuilder" has incompatible type "bool"; expected "Filter[TasksRow]"
# pyright says: the value is not of the type of the expression, so this is no filter; compare with a value of that type, or use is_null() for NULL
# pyright says: "bool" is not assignable to "Filter[TasksRow]"
# pyrefly says: Argument `bool` is not assignable to parameter `filter` with type `Filter[TasksRow]`

client.select(Tasks).where(Tasks.due_on != None)  # error: NULL  # noqa: E711
# mypy says: is deprecated: the value is not of the type of the expression, so this is no filter; compare with a value of that type, or use is_null() for NULL
# mypy says: Argument 1 to "where" of "TypedFilterBuilder" has incompatible type "bool"; expected "Filter[TasksRow]"
# pyright says: the value is not of the type of the expression, so this is no filter; compare with a value of that type, or use is_null() for NULL
# pyright says: "bool" is not assignable to "Filter[TasksRow]"
# pyrefly says: Argument `bool` is not assignable to parameter `filter` with type `Filter[TasksRow]`

client.update(Tasks).values({"priority": 1}).execute()  # error: no where()
# mypy says: is deprecated: call where() to choose the rows to affect, or all() for every row, before execute()
# mypy says: Invalid self argument "TypedMutationBuilder[TableExecutor, TasksRow]" to attribute function "execute" with type "Callable[[_CallWhereOrAllFirst], Any]"
# pyright says: "TypedMutationBuilder[TableExecutor, TasksRow]" is not assignable to "_CallWhereOrAllFirst"
# pyrefly says: call where() to choose the rows to affect, or all() for every row, before execute()
# pyrefly says: Argument `TypedMutationBuilder[TableExecutor, TasksRow]` is not assignable to parameter `self` with type `_CallWhereOrAllFirst`

client.delete(Tasks).execute()  # error: no where()
# mypy says: is deprecated: call where() to choose the rows to affect, or all() for every row, before execute()
# mypy says: Invalid self argument "TypedMutationBuilder[TableExecutor, TasksRow]" to attribute function "execute" with type "Callable[[_CallWhereOrAllFirst], Any]"
# pyright says: "TypedMutationBuilder[TableExecutor, TasksRow]" is not assignable to "_CallWhereOrAllFirst"
# pyrefly says: call where() to choose the rows to affect, or all() for every row, before execute()
# pyrefly says: Argument `TypedMutationBuilder[TableExecutor, TasksRow]` is not assignable to parameter `self` with type `_CallWhereOrAllFirst`


async def main() -> None:
    await async_client.delete(Tasks).all().execute()
    await async_client.delete(Tasks).execute()  # error: no where()
    # mypy says: is deprecated: call where() to choose the rows to affect, or all() for every row, before execute()
    # mypy says: Invalid self argument "TypedMutationBuilder[AsyncTableExecutor, TasksRow]" to attribute function "execute" with type "Callable[[_CallWhereOrAllFirst], Any]"
    # pyright says: "TypedMutationBuilder[AsyncTableExecutor, TasksRow]" is not assignable to "_CallWhereOrAllFirst"
    # pyrefly says: call where() to choose the rows to affect, or all() for every row, before execute()
    # pyrefly says: Argument `TypedMutationBuilder[AsyncTableExecutor, TasksRow]` is not assignable to parameter `self` with type `_CallWhereOrAllFirst`
