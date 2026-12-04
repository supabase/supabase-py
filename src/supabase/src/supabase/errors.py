from supabase_utils.errors import SupabaseError

__all__ = ["SupabaseException"]


class SupabaseException(SupabaseError):
    """Raised when `auth` is used on a client returned by `with_token()`."""
