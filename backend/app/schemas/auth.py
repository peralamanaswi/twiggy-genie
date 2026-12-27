"""Pydantic schemas for authentication, user profiles, and evaluation tokens."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.guardrails import normalize_allergens, normalize_diet

DietLiteral = Literal["veg", "nonveg", "jain", "eggetarian"]


def _validate_email_simple(value: str) -> str:
    cleaned = value.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1] or len(cleaned) > 255:
        raise ValueError("Please provide a valid email address.")
    local, domain = cleaned.split("@", 1)
    if not local or not domain:
        raise ValueError("Please provide a valid email address.")
    return cleaned


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=150)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    city: str = Field(default="Bengaluru", min_length=2, max_length=80)
    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list, max_length=20)
    delivery_address: str | None = Field(default=None, max_length=500)
    address_lat: float | None = Field(default=None, ge=-90, le=90)
    address_lng: float | None = Field(default=None, ge=-180, le=180)
    default_budget: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_simple(v)

    @field_validator("diet")
    @classmethod
    def check_diet(cls, v: str) -> str:
        return normalize_diet(v)

    @field_validator("allergens")
    @classmethod
    def check_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        return _validate_email_simple(v)


class ProfileRead(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str | None = None
    delivery_address: str | None = None
    city: str
    address_lat: float | None = None
    address_lng: float | None = None
    diet: DietLiteral
    allergens: list[str]
    default_budget: int | None = None


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=150)
    delivery_address: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, min_length=2, max_length=80)
    address_lat: float | None = Field(default=None, ge=-90, le=90)
    address_lng: float | None = Field(default=None, ge=-180, le=180)
    diet: str | None = None
    allergens: list[str] | None = Field(default=None, max_length=20)
    default_budget: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("diet")
    @classmethod
    def check_diet(cls, v: str | None) -> str | None:
        return normalize_diet(v) if v is not None else None

    @field_validator("allergens")
    @classmethod
    def check_allergens(cls, v: list[str] | None) -> list[str] | None:
        return normalize_allergens(v) if v is not None else None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    profile: ProfileRead


class EvalTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diet: str = Field(default="veg")
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(..., min_length=2, max_length=80)
    budget: int | None = Field(default=None, gt=0, le=100000)

    @field_validator("diet")
    @classmethod
    def check_diet(cls, v: str) -> str:
        return normalize_diet(v)

    @field_validator("allergens")
    @classmethod
    def check_allergens(cls, v: list[str]) -> list[str]:
        return normalize_allergens(v)


class EvalTokenResponse(BaseModel):
    """Exact required shape for POST /api/eval/token."""

    token: str
