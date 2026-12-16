"""A personal reading list on the command line.

Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY to the project, local or hosted.
The session is kept in a file, so `readlist login` lasts across commands.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import TYPE_CHECKING

from supabase import (
    AuthClientOptions,
    AuthError,
    Client,
    SyncSupportedStorage,
    create_client,
)

from .reading_list import DuplicateItemError, ItemNotFoundError, ReadingList
from .session_file import FileSessionStorage, default_session_path
from .supabase_schema import ReadlistItemsRow, ReadlistItemStatus

if TYPE_CHECKING:
    from collections.abc import Sequence

MARKS = {
    ReadlistItemStatus.UNREAD: " ",
    ReadlistItemStatus.READING: ">",
    ReadlistItemStatus.DONE: "x",
    ReadlistItemStatus.ABANDONED: "-",
}


def connect(storage: SyncSupportedStorage | None = None) -> Client:
    """A client for the project in the environment, with the saved session."""
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        raise SystemExit("Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY")
    if storage is None:
        storage = FileSessionStorage(default_session_path(url))
    return create_client(url, key, auth=AuthClientOptions(session_storage=storage))


def password() -> str:
    """The password from `READLIST_PASSWORD`, or a prompt."""
    return os.environ.get("READLIST_PASSWORD") or getpass.getpass("Password: ")


def format_item(item: ReadlistItemsRow) -> str:
    line = f"[{MARKS.get(item.status, '?')}] #{item.id} {item.title}"
    if item.rating is not None:
        line += f" {'*' * item.rating}"
    if item.tags:
        line += f"  ({', '.join(item.tags)})"
    return f"{line}\n      {item.url}"


def require_session(client: Client) -> None:
    if client.auth.get_session() is None:
        raise SystemExit("Not signed in. Run `readlist login EMAIL` first.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="readlist", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    for name, text in (("signup", "create an account"), ("login", "sign in")):
        command = commands.add_parser(name, help=text)
        command.add_argument("email")
    commands.add_parser("logout", help="sign out and forget the session")
    commands.add_parser("whoami", help="show who is signed in")

    add = commands.add_parser("add", help="add an item")
    add.add_argument("url")
    add.add_argument("title")
    add.add_argument("--note")
    add.add_argument("--tag", action="append", default=[], dest="tags")

    show = commands.add_parser("list", help="list items, the newest first")
    show.add_argument("--status", type=ReadlistItemStatus, choices=ReadlistItemStatus)
    show.add_argument("--tag")
    show.add_argument("--search")
    show.add_argument("--limit", type=int)

    for name, text in (
        ("start", "mark an item as being read"),
        ("drop", "abandon an item"),
        ("rm", "remove an item"),
    ):
        commands.add_parser(name, help=text).add_argument("id", type=int)
    done = commands.add_parser("done", help="mark an item as read")
    done.add_argument("id", type=int)
    done.add_argument("--rating", type=int, choices=range(1, 6))

    tag = commands.add_parser("tag", help="add tags to an item")
    tag.add_argument("id", type=int)
    tag.add_argument("tags", nargs="+")

    commands.add_parser("stats", help="count items by status and tag")
    return parser


def run(arguments: argparse.Namespace, client: Client) -> None:
    """Run the parsed command with `client`."""
    command: str = arguments.command
    match command:
        case "signup":
            response = client.auth.sign_up(email=arguments.email, password=password())
            if response.session is None:
                print("Check your email to confirm the account, then log in.")
            else:
                print(f"Signed up and signed in as {arguments.email}")
            return
        case "login":
            client.auth.sign_in_with_password(
                email=arguments.email, password=password()
            )
            print(f"Signed in as {arguments.email}")
            return
        case "logout":
            client.auth.sign_out(scope="local")
            print("Signed out")
            return
        case _:
            pass

    require_session(client)
    readlist = ReadingList(client)
    match command:
        case "whoami":
            response = client.auth.get_claims()
            if response is None:
                raise SystemExit("Not signed in")
            claims = response.claims
            print(f"{claims.model_extra.get('email') if claims.model_extra else '?'}")
            print(f"  user {claims.sub}, role {claims.role}, aal {claims.aal}")
        case "add":
            item = readlist.add(
                arguments.url, arguments.title, note=arguments.note, tags=arguments.tags
            )
            print(f"Added #{item.id} {item.title}")
        case "list":
            items = readlist.items(
                status=arguments.status,
                tag=arguments.tag,
                search=arguments.search,
                limit=arguments.limit,
            )
            for item in items:
                print(format_item(item))
            if not items:
                print("Nothing here.")
        case "start":
            item = readlist.set_status(arguments.id, ReadlistItemStatus.READING)
            print(f"Reading #{item.id} {item.title}")
        case "done":
            item = readlist.set_status(
                arguments.id, ReadlistItemStatus.DONE, rating=arguments.rating
            )
            print(
                f"Finished #{item.id} {item.title} at {item.finished_at:%Y-%m-%d %H:%M}"
            )
        case "drop":
            item = readlist.set_status(arguments.id, ReadlistItemStatus.ABANDONED)
            print(f"Dropped #{item.id} {item.title}")
        case "tag":
            item = readlist.tag(arguments.id, arguments.tags)
            print(f"#{item.id} is tagged {', '.join(item.tags)}")
        case "rm":
            item = readlist.remove(arguments.id)
            print(f"Removed #{item.id} {item.title}")
        case "stats":
            for status, count in readlist.status_counts().items():
                print(f"{status.value:>10}: {count}")
            tags = readlist.tag_counts()
            if tags:
                print("Tags: " + ", ".join(f"{t.tag} ({t.item_count})" for t in tags))
        case _:
            raise SystemExit(f"Unknown command {command}")


def main(argv: Sequence[str] | None = None) -> None:
    arguments = build_parser().parse_args(argv)
    try:
        with connect() as client:
            run(arguments, client)
    except (DuplicateItemError, ItemNotFoundError, AuthError) as error:
        print(f"readlist: {error}", file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
