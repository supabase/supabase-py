from __future__ import annotations

import json
from pathlib import Path

import pytest

from supabase_typegen import generate, parse_generator_metadata

METADATA = json.loads(
    (Path(__file__).parent / "fixtures" / "generator_metadata.json").read_text()
)


@pytest.mark.parametrize(
    ("schemas", "summary"),
    [
        ([], "Typed tables and functions of the schemas `inventory` and `public`."),
        (["public"], "Typed tables and functions of the schema `public`."),
        (
            ["readlist", "auth", "public"],
            "Typed tables and functions of the schemas `auth`, `public` and "
            "`readlist`.",
        ),
    ],
)
def test_the_docstring_lists_the_schemas(schemas: list[str], summary: str) -> None:
    metadata = {
        **METADATA,
        "schemas": [
            {"id": index, "name": name, "owner": "postgres"}
            for index, name in enumerate(schemas)
        ],
    }

    module = generate(parse_generator_metadata(json.dumps(metadata)))

    assert module.startswith(f'"""{summary}\n')
