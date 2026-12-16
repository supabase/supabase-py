import pytest
from supabase_utils.http.redirects import same_origin
from yarl import URL


@pytest.mark.parametrize(
    "target",
    [
        "https://project.supabase.co/other",
        "https://project.supabase.co:443/other",
        "https://PROJECT.supabase.co/other",
        "HTTPS://project.supabase.co/other",
    ],
)
def test_same_origin(target: str) -> None:
    assert same_origin(URL("https://project.supabase.co/x"), URL(target))


@pytest.mark.parametrize(
    ("source", "target"),
    [
        ("https://project.supabase.co/x", "https://attacker.example/x"),
        ("https://project.supabase.co/x", "https://sub.project.supabase.co/x"),
        ("https://project.supabase.co/x", "http://project.supabase.co/x"),
        ("http://project.supabase.co/x", "https://project.supabase.co/x"),
        ("https://project.supabase.co/x", "https://project.supabase.co:8443/x"),
        ("https://project.supabase.co/x", "ftp://project.supabase.co/x"),
    ],
)
def test_other_origin(source: str, target: str) -> None:
    assert not same_origin(URL(source), URL(target))
