from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core.config import settings
from app.models.user import User
from app.schemas.auth import TokenResponse, UserLogin, UserRegister, UserResponse
from app.services.auth_service import (
    authenticate_user,
    create_user_session,
    register_user,
    revoke_refresh_token_session,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user (customer or owner)",
)
async def register(
    user_in: UserRegister,
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    user = await register_user(user_in, db)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT + HttpOnly refresh token",
)
async def login(
    login_in: UserLogin,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    user = await authenticate_user(login_in, db)
    access_token, refresh_plain, csrf_plain = await create_user_session(user, db)

    is_production = settings.ENVIRONMENT.lower() == "production"
    cookie_max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400

    # 1. HttpOnly secure refresh token cookie (scoped to /api/v1/auth)
    response.set_cookie(
        key="refresh_token",
        value=refresh_plain,
        max_age=cookie_max_age,
        httponly=True,
        secure=is_production,
        samesite="lax",
        path="/api/v1/auth",
    )

    # 2. Readable CSRF token cookie for JavaScript double-submit header
    response.set_cookie(
        key="csrf_token",
        value=csrf_plain,
        max_age=cookie_max_age,
        httponly=False,
        secure=is_production,
        samesite="lax",
        path="/",
    )

    return TokenResponse(access_token=access_token)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token with 30s grace window and CSRF validation",
)
async def refresh(
    response: Response,
    refresh_token: Optional[str] = Cookie(None),
    x_csrf_token: Optional[str] = Header(None, alias="X-CSRF-Token"),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token cookie.",
        )
    if not x_csrf_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing X-CSRF-Token header.",
        )

    new_access_token, new_refresh_plain, new_csrf_plain = await rotate_refresh_token(
        refresh_plain=refresh_token,
        csrf_plain=x_csrf_token,
        db=db,
    )

    # If new tokens are issued (normal rotation), set new cookies
    if new_refresh_plain and new_csrf_plain:
        is_production = settings.ENVIRONMENT.lower() == "production"
        cookie_max_age = settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400

        response.set_cookie(
            key="refresh_token",
            value=new_refresh_plain,
            max_age=cookie_max_age,
            httponly=True,
            secure=is_production,
            samesite="lax",
            path="/api/v1/auth",
        )
        response.set_cookie(
            key="csrf_token",
            value=new_csrf_plain,
            max_age=cookie_max_age,
            httponly=False,
            secure=is_production,
            samesite="lax",
            path="/",
        )
    # If in grace period, Set-Cookie is deliberately omitted per v2.11 line 1416

    return TokenResponse(access_token=new_access_token)


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Revoke active refresh token family and clear client cookies",
)
async def logout(
    response: Response,
    refresh_token: Optional[str] = Cookie(None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await revoke_refresh_token_session(
        refresh_plain=refresh_token,
        user_id=None,
        db=db,
    )

    # Clear authentication cookies
    response.delete_cookie(key="refresh_token", path="/api/v1/auth")
    response.delete_cookie(key="csrf_token", path="/")

    return {"message": "Successfully logged out."}


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current authenticated user profile",
)
async def get_me(
    current_user: User = Depends(get_current_user),
) -> UserResponse:
    return UserResponse.model_validate(current_user)

