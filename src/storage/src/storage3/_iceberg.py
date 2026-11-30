from typing import override

from pyiceberg.catalog import PropertiesUpdateSummary
from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.table import Table
from pyiceberg.typedef import EMPTY_DICT, Identifier, Properties


class SupabaseRestCatalog(RestCatalog):
    """pyiceberg's REST catalog without the calls Supabase Storage has no route for.

    Storage's `/v1/config` advertises no `endpoints`, so pyiceberg assumes its
    default set, sends these requests anyway and turns Storage's 404 into a
    misleading error, such as a missing namespace.
    """

    @override
    def update_namespace_properties(  # pyrefly: ignore[bad-override]
        self,
        namespace: str | Identifier,
        removals: set[str] | None = None,
        updates: Properties = EMPTY_DICT,
    ) -> PropertiesUpdateSummary:
        """Raise NotImplementedError, since Supabase Storage has no route for it."""
        raise NotImplementedError(
            "Supabase Storage does not support updating namespace properties"
        )

    @override
    def rename_table(  # pyrefly: ignore[bad-override]
        self, from_identifier: str | Identifier, to_identifier: str | Identifier
    ) -> Table:
        """Raise NotImplementedError, since Supabase Storage has no route for it."""
        raise NotImplementedError("Supabase Storage does not support renaming tables")

    @override
    def register_table(  # pyrefly: ignore[bad-override]
        self,
        identifier: str | Identifier,
        metadata_location: str,
        overwrite: bool = False,
    ) -> Table:
        """Raise NotImplementedError, since Supabase Storage has no route for it."""
        raise NotImplementedError(
            "Supabase Storage does not support registering tables"
        )
