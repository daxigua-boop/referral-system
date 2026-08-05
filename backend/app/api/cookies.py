"""Session cookie handling - the one place that knows identity travels in a cookie.

Kept out of the services so they stay free of HTTP concerns, and out of the
individual routers so the security attributes cannot drift between the two
endpoints that set a cookie.
"""

from datetime import datetime

from fastapi import Response

from app.core.config import settings


def set_session_cookie(response: Response, *, token: str, expires_at: datetime) -> None:
    """Attach the session cookie.

    ``httponly`` is the point of the exercise: JavaScript cannot read the token,
    so an XSS bug cannot exfiltrate a session the way a token in
    ``localStorage`` could. (The previous implementation kept a user id in
    ``localStorage``, which was readable by any script on the page.)

    ``samesite=lax`` blocks the cookie on cross-site *sub-resource* requests -
    the CSRF vector - while still sending it on top-level navigations, which
    matters here because following an invite link is exactly that.

    Worth noting for local development: SameSite compares scheme and registrable
    domain but *not* port, so ``localhost:5173`` calling ``localhost:8000`` is
    same-site and the cookie is sent normally.
    """
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        expires=expires_at,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    """Remove the cookie on sign-out.

    The server-side session is revoked independently; clearing the cookie is only
    the client-side half. Doing just one of the two would leave either a usable
    token in the browser or a confusing signed-in-looking UI with a dead session.
    """
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,  # type: ignore[arg-type]
        path="/",
    )
