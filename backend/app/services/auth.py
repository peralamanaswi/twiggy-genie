"""Authentication, profile management, and competition eval-token services."""

from __future__ import annotations

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Cart, Profile, User
from app.errors import AuthenticationError, ConflictError, NotFoundError
from app.schemas.auth import (
    AuthTokenResponse,
    EvalTokenRequest,
    LoginRequest,
    ProfileRead,
    ProfileUpdateRequest,
    SignupRequest,
)
from app.security import create_access_token, hash_password, verify_password
from app.services.guardrails import CITY_DEFAULT_COORDS, normalize_allergens, normalize_diet


def _profile_to_read(user: User, profile: Profile) -> ProfileRead:
    return ProfileRead(
        user_id=user.id,
        email=user.email,
        name=profile.full_name,
        delivery_address=profile.delivery_address,
        city=profile.city,
        address_lat=profile.address_lat,
        address_lng=profile.address_lng,
        diet=profile.diet,  # type: ignore[arg-type]
        allergens=list(profile.allergens or []),
        default_budget=profile.default_budget,
    )


async def signup_user(session: AsyncSession, data: SignupRequest) -> AuthTokenResponse:
    """Create a user, profile, and initial empty cart atomically."""
    existing = (
        await session.execute(select(User.id).where(User.email == data.email))
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError("An account with this email already exists.", code="email_exists")

    user = User(
        id=uuid.uuid4(),
        email=data.email,
        password_hash=hash_password(data.password),
        is_active=True,
        is_eval_user=False,
    )
    lat, lng = data.address_lat, data.address_lng
    if lat is None or lng is None:
        default_coords = CITY_DEFAULT_COORDS.get(data.city.strip().lower())
        if default_coords:
            lat, lng = default_coords

    profile = Profile(
        user_id=user.id,
        full_name=data.name,
        city=data.city.strip(),
        diet=normalize_diet(data.diet),
        allergens=normalize_allergens(data.allergens),
        default_budget=data.default_budget,
        delivery_address=data.delivery_address,
        address_lat=lat,
        address_lng=lng,
    )
    cart = Cart(id=uuid.uuid4(), user_id=user.id, version=1)

    session.add_all([user, profile, cart])
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("An account with this email already exists.", code="email_exists") from exc

    token = create_access_token(user_id=user.id, email=user.email, is_eval=False)
    return AuthTokenResponse(access_token=token, profile=_profile_to_read(user, profile))


async def login_user(session: AsyncSession, data: LoginRequest) -> AuthTokenResponse:
    """Authenticate an existing user with constant-time password verification."""
    user = (
        await session.execute(select(User).where(User.email == data.email))
    ).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(data.password, user.password_hash):
        raise AuthenticationError("Invalid email or password.")

    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user.id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")

    token = create_access_token(user_id=user.id, email=user.email, is_eval=user.is_eval_user)
    return AuthTokenResponse(access_token=token, profile=_profile_to_read(user, profile))


async def create_eval_user_and_token(session: AsyncSession, data: EvalTokenRequest) -> str:
    """Create a fresh isolated evaluation user for POST /api/eval/token and return its JWT."""
    user_id = uuid.uuid4()
    email = f"eval-{user_id.hex}@eval.twiggygenie.local"
    random_secret = secrets.token_urlsafe(24)

    coords = CITY_DEFAULT_COORDS.get(data.city.strip().lower())
    lat, lng = coords if coords else (None, None)

    user = User(
        id=user_id,
        email=email,
        password_hash=hash_password(random_secret),
        is_active=True,
        is_eval_user=True,
    )
    profile = Profile(
        user_id=user_id,
        full_name="Evaluation User",
        city=data.city.strip(),
        diet=normalize_diet(data.diet),
        allergens=normalize_allergens(data.allergens),
        default_budget=data.budget,
        delivery_address=f"{data.city.strip()} (Evaluation Address)",
        address_lat=lat,
        address_lng=lng,
    )
    cart = Cart(id=uuid.uuid4(), user_id=user_id, version=1)

    session.add_all([user, profile, cart])
    await session.commit()
    return create_access_token(user_id=user_id, email=email, is_eval=True)


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> ProfileRead:
    row = (
        await session.execute(
            select(User, Profile).join(Profile, Profile.user_id == User.id).where(User.id == user_id)
        )
    ).first()
    if row is None:
        raise NotFoundError("Profile not found.")
    user, profile = row
    return _profile_to_read(user, profile)


async def update_profile(
    session: AsyncSession,
    user_id: uuid.UUID,
    updates: ProfileUpdateRequest,
) -> ProfileRead:
    row = (
        await session.execute(
            select(User, Profile).join(Profile, Profile.user_id == User.id).where(User.id == user_id)
        )
    ).first()
    if row is None:
        raise NotFoundError("Profile not found.")
    user, profile = row

    fields_set = updates.model_fields_set
    if "name" in fields_set:
        profile.full_name = updates.name
    if "delivery_address" in fields_set:
        profile.delivery_address = updates.delivery_address
    if "city" in fields_set and updates.city is not None:
        profile.city = updates.city.strip()
        if "address_lat" not in fields_set and "address_lng" not in fields_set:
            coords = CITY_DEFAULT_COORDS.get(profile.city.lower())
            if coords:
                profile.address_lat, profile.address_lng = coords
    if "address_lat" in fields_set:
        profile.address_lat = updates.address_lat
    if "address_lng" in fields_set:
        profile.address_lng = updates.address_lng
    if "diet" in fields_set and updates.diet is not None:
        profile.diet = normalize_diet(updates.diet)
    if "allergens" in fields_set and updates.allergens is not None:
        profile.allergens = normalize_allergens(updates.allergens)
    if "default_budget" in fields_set:
        profile.default_budget = updates.default_budget

    await session.commit()
    await session.refresh(profile)
    return _profile_to_read(user, profile)
