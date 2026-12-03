"""The generated module imports from `supabase`, so a mismatched pair must fail
at install time rather than when the module is imported."""

from __future__ import annotations

from importlib.metadata import requires, version


def test_requires_the_supabase_release_of_its_own_version() -> None:
    requirement = f"supabase=={version('supabase_typegen')}"

    assert requirement in (requires("supabase_typegen") or [])
