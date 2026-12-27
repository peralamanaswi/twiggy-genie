"""Authentication, profile, and competition eval-token REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.schemas.auth import (
    AuthTokenResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileRead,
    ProfileUpdateRequest,
    SignupRequest,
)
from app.llm import user_ai_store
from app.security import AuthenticatedUser, get_current_user, rate_limit_auth, rate_limit_eval
from app.services.auth import (
    create_eval_user_and_token,
    get_profile,
    login_user,
    signup_user,
    update_profile,
)

router = APIRouter(tags=["auth"])


@router.post(
    "/api/auth/signup",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit_auth)],
)
async def signup(
    payload: SignupRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    return await signup_user(session, payload)


@router.post(
    "/api/auth/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(rate_limit_auth)],
)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
) -> AuthTokenResponse:
    return await login_user(session, payload)


@router.post("/api/auth/logout")
async def logout(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict:
    """Clear any ephemeral BYOK credentials bound to the logged-out user."""
    user_ai_store.clear_all(current_user.id)
    return {"logged_out": True}


@router.get("/api/profile", response_model=ProfileRead)
async def read_profile(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProfileRead:
    return await get_profile(session, current_user.id)


@router.patch("/api/profile", response_model=ProfileRead)
async def patch_profile(
    payload: ProfileUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ProfileRead:
    return await update_profile(session, current_user.id, payload)


@router.post(
    "/api/eval/token",
    response_model=EvalTokenResponse,
    dependencies=[Depends(rate_limit_eval)],
)
async def issue_eval_token(
    payload: EvalTokenRequest,
    session: AsyncSession = Depends(get_db_session),
) -> EvalTokenResponse:
    """Create a fresh evaluation user and return exactly `{"token": "..."}`."""
    token = await create_eval_user_and_token(session, payload)
    return EvalTokenResponse(token=token)
