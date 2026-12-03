"""The modules generated from the shared `GeneratorMetadata` fixture and the
hostile fixture match the committed goldens, are formatted and lint clean,
and import. Imports that only annotations use go under `TYPE_CHECKING`.

Run with `UPDATE_GOLDENS=1` to rewrite the goldens after an intended change
of the output, then review their diff.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel

from supabase_typegen import __version__, generate, parse_generator_metadata
from supabase_typegen._generator import _BASE_MODEL_ATTRIBUTES

from .hostile_fixture import (
    argument,
    builtin_reference,
    column,
    hostile_metadata,
    overload,
    table,
    user_type,
)

TESTS = Path(__file__).parent
GOLDENS = TESTS / "goldens"
FIXTURES = {
    "supabase_schema": (TESTS / "fixtures" / "generator_metadata.json").read_text(),
    "hostile_schema": json.dumps(hostile_metadata()),
}
VERSION_HEADER = f"supabase_typegen {__version__} from"


def without_version(module: str) -> str:
    """`module` with the version of the generator in its header blanked, so a
    release does not change the goldens."""
    return re.sub(
        r"supabase_typegen \S+ from", "supabase_typegen <version> from", module
    )


@pytest.mark.parametrize("name", FIXTURES)
def test_generated_module_matches_the_golden(name: str) -> None:
    generated = generate(parse_generator_metadata(FIXTURES[name]))
    golden = GOLDENS / f"{name}.py"
    if os.environ.get("UPDATE_GOLDENS"):
        golden.write_text(generated)

    assert VERSION_HEADER in generated
    assert without_version(generated) == without_version(golden.read_text())


LINT = (
    "check",
    "--target-version",
    "py312",
    "--select",
    "E4,E7,E9,F,I,UP,B,TC",
    "--config",
    "lint.flake8-type-checking.strict = true",
    "--config",
    "lint.flake8-type-checking.runtime-evaluated-base-classes = "
    '["pydantic.BaseModel", "typing.TypedDict"]',
    "--config",
    'lint.isort.known-first-party = ["supabase"]',
)
"""Ruff's default rules, isort, pyupgrade, bugbear and the type checking
rules in strict mode, set up for a Supabase project that uses pydantic, which
evaluates the annotations of models and of the `TypedDict`s it validates."""


def ruff(*arguments: str, path: Path = GOLDENS) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ruff", *arguments, "--isolated", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_goldens_are_formatted() -> None:
    result = ruff("format", "--check", "--diff")

    assert result.returncode == 0, result.stdout + result.stderr


def test_goldens_are_lint_clean() -> None:
    result = ruff(*LINT)

    assert result.returncode == 0, result.stdout + result.stderr


def test_modules_only_annotations_use_are_imported_for_type_checking(
    tmp_path: Path,
) -> None:
    document: dict[str, object] = {
        **hostile_metadata(),
        "columns": [],
        "types": [],
        "rpcFunctions": [
            {
                "schema": "public",
                "name": "touch",
                "overloads": [
                    overload(
                        304,
                        [
                            argument("id", builtin_reference("uuid")),
                            argument(
                                "at", builtin_reference("timestamptz"), default=True
                            ),
                        ],
                        builtin_reference("void"),
                    )
                ],
            }
        ],
    }
    module = generate(parse_generator_metadata(json.dumps(document)))
    path = tmp_path / "supabase_schema.py"
    path.write_text(module)

    assert "\nif TYPE_CHECKING:\n    import datetime\n    import uuid\n" in module
    result = ruff(*LINT, path=path)
    assert result.returncode == 0, result.stdout + result.stderr
    runpy.run_path(str(path))


def test_enum_value_aliases_are_formatted_and_leave_class_names_as_they_are(
    tmp_path: Path,
) -> None:
    document: dict[str, object] = {
        **hostile_metadata(),
        "tables": [table(1, "public", "status_value")],
        "columns": [
            column(
                1, "public", "status_value", "status", "status", type_schema="public"
            )
        ],
        "types": [
            user_type(2, "public", "status", enums=[f"label {n}" for n in range(12)])
        ],
        "rpcFunctions": [],
    }
    module = generate(parse_generator_metadata(json.dumps(document)))
    path = tmp_path / "supabase_schema.py"
    path.write_text(module)

    assert "\nclass StatusValue(Table[StatusValueRow, " in module
    assert (
        '\ntype StatusValue_ = (\n    Status\n    | Literal[\n        "label 0",\n'
        in module
    )
    assert '    status = Column[StatusValueRow, StatusValue_]("status")\n' in module
    formatted = ruff("format", "--check", "--diff", path=path)
    assert formatted.returncode == 0, formatted.stdout + formatted.stderr
    result = ruff(*LINT, path=path)
    assert result.returncode == 0, result.stdout + result.stderr
    runpy.run_path(str(path))


@pytest.mark.parametrize("name", FIXTURES)
def test_golden_imports(name: str) -> None:
    importlib.import_module(f"tests.goldens.{name}")


def test_no_field_shadows_an_attribute_of_base_model() -> None:
    public = {name for name in dir(BaseModel) if not name.startswith("_")}

    assert public <= _BASE_MODEL_ATTRIBUTES
