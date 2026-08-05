"""Authentication endpoints: sign in, sign out, and who-am-I."""

from fastapi import APIRouter, Response, status

from app.api.cookies import clear_session_cookie, set_session_cookie
from app.api.deps import AuthServiceDep, CurrentUserDep, SessionCookie
from app.schemas.user import LoginRequest, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=UserResponse,
    summary="Sign in with email and password",
    description=(
        "Opens a session and returns it as an httpOnly cookie, so the token is "
        "never readable by JavaScript.\n\n"
        "A wrong password and an unknown email produce the *same* 401 "
        "`INVALID_CREDENTIALS` response, and take the same amount of time, so the "
        "endpoint cannot be used to discover which addresses are registered. "
        "After repeated failures the account is locked temporarily and returns 429."
    ),
    responses={
        401: {"description": "Incorrect email or password"},
        429: {"description": "Too many failed attempts; account temporarily locked"},
    },
)
async def login(payload: LoginRequest, response: Response, auth: AuthServiceDep) -> UserResponse:
    result = await auth.login(
        email=payload.email,
        password=payload.password.get_secret_value(),
    )
    set_session_cookie(response, token=result.token, expires_at=result.expires_at)
    return UserResponse.model_validate(result.user)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out on this device",
    description=(
        "Revokes the session server-side *and* clears the cookie. Revoking is "
        "what a stateless JWT could not do.\n\n"
        "Only this device's session ends; other devices stay signed in. "
        "Idempotent - signing out twice, or without a session, still succeeds."
    ),
)
async def logout(
    response: Response,
    auth: AuthServiceDep,
    token: SessionCookie = None,
) -> None:
    await auth.logout(token)
    clear_session_cookie(response)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="The signed-in user",
    description=(
        "Lets the frontend restore a session on page load without storing "
        "identity in localStorage, which JavaScript - and therefore any XSS - "
        "could read."
    ),
    responses={401: {"description": "Not signed in"}},
)
async def me(current_user: CurrentUserDep) -> UserResponse:
    return UserResponse.model_validate(current_user)
