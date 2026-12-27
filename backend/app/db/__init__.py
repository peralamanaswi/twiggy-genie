"""Database layer for Twiggy Genie (Supabase PostgreSQL via SQLAlchemy + asyncpg)."""

from .catalog_safety import as_untrusted_data_block, sanitize_restaurant_payload
from .confirmations import (
    ConfirmationError,
    HIGH_VALUE_THRESHOLD_INR,
    IssuedConfirmation,
    consume_order_confirmation,
    create_order_confirmation,
)
from .idempotency import (
    IdempotencyConflictError,
    IdempotentResult,
    execute_idempotent,
    hash_request_payload,
)
from .session import (
    Base,
    check_database_health,
    dispose_engine,
    get_db_session,
    get_engine,
    get_session_factory,
    normalize_async_database_url,
)

__all__ = [
    "Base",
    "ConfirmationError",
    "HIGH_VALUE_THRESHOLD_INR",
    "IdempotencyConflictError",
    "IdempotentResult",
    "IssuedConfirmation",
    "as_untrusted_data_block",
    "check_database_health",
    "consume_order_confirmation",
    "create_order_confirmation",
    "dispose_engine",
    "execute_idempotent",
    "get_db_session",
    "get_engine",
    "get_session_factory",
    "hash_request_payload",
    "normalize_async_database_url",
    "sanitize_restaurant_payload",
]
