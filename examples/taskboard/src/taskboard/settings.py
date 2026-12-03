from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    """Where the Supabase project is and the keys to reach it with."""

    supabase_url: str
    publishable_key: str
    secret_key: str | None = None

    @classmethod
    def from_env(cls) -> Settings:
        """Read `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` and, for the admin
        commands, `SUPABASE_SECRET_KEY`.

        `make env` in `examples/` writes them for the local stack to
        `examples/taskboard/.env`.

        Raises:
            RuntimeError: When a required variable is missing.
        """
        missing = [
            name
            for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")
            if not os.environ.get(name)
        ]
        if missing:
            raise RuntimeError(
                f"Set {' and '.join(missing)}, for example with "
                "`set -a; source .env; set +a` after `make env` in examples/"
            )
        return cls(
            supabase_url=os.environ["SUPABASE_URL"],
            publishable_key=os.environ["SUPABASE_PUBLISHABLE_KEY"],
            secret_key=os.environ.get("SUPABASE_SECRET_KEY") or None,
        )
