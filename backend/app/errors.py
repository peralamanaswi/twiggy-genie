"""Shared domain error types for Twiggy Genie services and REST API.

Using typed domain exceptions lets both FastAPI routes and future MCP tools
share identical business rules and error codes.
"""

from __future__ import annotations

from typing import Any


class CommerceError(Exception):
    """Base exception for deterministic backend business/guardrail failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "commerce_error",
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details or {}


class AuthenticationError(CommerceError):
    def __init__(self, message: str = "Invalid or missing authentication credentials.") -> None:
        super().__init__(message, code="authentication_error", status_code=401)


class AuthorizationError(CommerceError):
    def __init__(self, message: str = "You do not have permission to access this resource.") -> None:
        super().__init__(message, code="authorization_error", status_code=403)


class NotFoundError(CommerceError):
    def __init__(self, message: str = "Requested resource was not found.") -> None:
        super().__init__(message, code="not_found", status_code=404)


class ConflictError(CommerceError):
    def __init__(self, message: str, *, code: str = "conflict", details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code=code, status_code=409, details=details)


class GuardrailError(CommerceError):
    """Raised whenever diet, allergen, budget, closed-restaurant, or confirmation checks fail."""

    def __init__(
        self,
        rule: str,
        message: str,
        *,
        status_code: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=f"guardrail_{rule}", status_code=status_code, details=details)
        self.rule = rule


class RateLimitExceededError(CommerceError):
    def __init__(self, message: str = "Too many requests. Please try again later.") -> None:
        super().__init__(message, code="rate_limit_exceeded", status_code=429)
