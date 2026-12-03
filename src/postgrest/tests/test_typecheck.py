"""Run mypy, pyright and pyrefly on the fixtures in `typecheck/`.

A fixture marks every line the type checkers must reject with `# error:`.
Each checker must report an error on exactly those lines, which shows both
that the typed API rejects what it should and that correct use type-checks
without plugins or ignores.

A marked line can be followed by comments that quote what a checker says
about it, as `# mypy says: <text>`. The checker must then report as many
errors on the line as there are quotes, each containing the text of one.
"""

import json
import os
import re
import subprocess
import sys
import tokenize
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TypedDict

import pytest

PACKAGE_DIR = Path(__file__).parent.parent
FIXTURES = sorted((Path(__file__).parent / "typecheck").glob("*.py"))
MARKER = "# error:"
QUOTE = re.compile(r"# (?P<checker>mypy|pyright|pyrefly) says: (?P<text>.+)")

type Errors = dict[int, list[str]]
"""The messages of the errors a checker reports, by line."""


def expected_lines(fixture: Path) -> set[int]:
    with fixture.open() as source:
        return {
            token.start[0]
            for token in tokenize.generate_tokens(source.readline)
            if token.type == tokenize.COMMENT and token.string.startswith(MARKER)
        }


def quoted_errors(fixture: Path, checker: str) -> Errors:
    """The texts the `# <checker> says:` comments of `fixture` quote, by the
    marked line they follow."""
    marked = expected_lines(fixture)
    quotes: Errors = defaultdict(list)
    quoted_line = 0
    for number, text in enumerate(fixture.read_text().splitlines(), start=1):
        quote = QUOTE.fullmatch(text.strip())
        if quote is None:
            quoted_line = number
            continue
        assert quoted_line in marked, (
            f"{fixture.name}:{number} quotes an error of a line not marked {MARKER!r}"
        )
        if quote["checker"] == checker:
            quotes[quoted_line].append(quote["text"])
    return quotes


def unmatched(messages: list[str], texts: list[str]) -> tuple[list[str], list[str]]:
    """The texts that no message contains and the messages left over, after
    pairing each text with the first message left that contains it."""
    left = list(messages)
    missing: list[str] = []
    for text in texts:
        found = next((message for message in left if text in message), None)
        if found is None:
            missing.append(text)
        else:
            left.remove(found)
    return missing, left


def by_line(errors: Iterable[tuple[int, str]]) -> Errors:
    grouped: Errors = defaultdict(list)
    for line, message in errors:
        grouped[line].append(message)
    return grouped


def run(*command: str) -> str:
    completed = subprocess.run(
        command, cwd=PACKAGE_DIR, capture_output=True, text=True, check=False
    )
    assert completed.stdout, f"{command[2]} wrote no report:\n{completed.stderr}"
    return completed.stdout


class MypyError(TypedDict):
    file: str
    line: int
    message: str
    severity: str


def mypy_errors(fixture: Path) -> Errors:
    output = run(
        sys.executable,
        "-m",
        "mypy",
        "--strict",
        "--no-error-summary",
        "--output",
        "json",
        "--cache-dir",
        os.devnull,
        str(fixture),
    )
    reports: list[MypyError] = [json.loads(line) for line in output.splitlines()]
    return by_line(
        (report["line"], report["message"])
        for report in reports
        if report["severity"] == "error" and Path(report["file"]).name == fixture.name
    )


class PyrightPosition(TypedDict):
    line: int


class PyrightRange(TypedDict):
    start: PyrightPosition


class PyrightDiagnostic(TypedDict):
    severity: str
    message: str
    range: PyrightRange


class PyrightReport(TypedDict):
    generalDiagnostics: list[PyrightDiagnostic]


def pyright_errors(fixture: Path) -> Errors:
    output = run(
        sys.executable,
        "-m",
        "pyright",
        "--outputjson",
        "--pythonpath",
        sys.executable,
        str(fixture),
    )
    report: PyrightReport = json.loads(output)
    return by_line(
        (diagnostic["range"]["start"]["line"] + 1, diagnostic["message"])
        for diagnostic in report["generalDiagnostics"]
        if diagnostic["severity"] == "error"
    )


class PyreflyError(TypedDict):
    severity: str
    line: int
    description: str


class PyreflyReport(TypedDict):
    errors: list[PyreflyError]


def pyrefly_errors(fixture: Path) -> Errors:
    output = run(
        sys.executable,
        "-m",
        "pyrefly",
        "check",
        str(fixture),
        "--output-format",
        "json",
        "-o",
        "-",
    )
    report: PyreflyReport = json.loads(output)
    return by_line(
        (error["line"], error["description"])
        for error in report["errors"]
        if error["severity"] == "error"
    )


CHECKERS: dict[str, Callable[[Path], Errors]] = {
    "mypy": mypy_errors,
    "pyright": pyright_errors,
    "pyrefly": pyrefly_errors,
}


@pytest.mark.parametrize(
    "fixture", FIXTURES, ids=[fixture.stem for fixture in FIXTURES]
)
@pytest.mark.parametrize("checker", CHECKERS)
def test_checker_reports_exactly_the_marked_errors(fixture: Path, checker: str) -> None:
    assert expected_lines(fixture), f"{fixture.name} marks no line with {MARKER!r}"

    errors = CHECKERS[checker](fixture)

    assert set(errors) == expected_lines(fixture)
    for line, texts in quoted_errors(fixture, checker).items():
        assert unmatched(errors[line], texts) == ([], []), (
            f"{fixture.name}:{line}: {errors[line]}"
        )
