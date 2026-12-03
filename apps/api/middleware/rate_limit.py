"""
IP-based rate limiting dependency for FastAPI routes.

Usage:
    @router.post("/endpoint", dependencies=[Depends(rate_limit("action", 5, 60))])
    def my_endpoint(): ...

This limits to 5 requests per 60 seconds per IP for "action".
"""

from typing import Awaitable, Callable, Optional

from fastapi import HTTPException, Request, status
from starlette.concurrency import run_in_threadpool
from ..services.redis_service import check_rate_limit


def rate_limit(
    action: str,
    max_requests: int,
    window_seconds: int,
    on_refused: Optional[Callable[[Request], Awaitable[None]]] = None,
):
    """
    Returns a FastAPI dependency that enforces IP-based rate limiting.

    Args:
        action: Unique key for this rate limit (e.g. "send_magic_code")
        max_requests: Maximum requests allowed in the window
        window_seconds: Time window in seconds
        on_refused: Awaited before the 429 is raised, with the request — the
            mail log uses it to record a refused code request (M1). Its own
            failure never changes the answer.
    """

    def _check(request: Request):
        # Use X-Real-Ip (set by trusted reverse proxy like Traefik) or fall back to ASGI client IP
        # Do NOT use X-Forwarded-For as it can be spoofed by the client
        ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "unknown")
        return check_rate_limit(ip, action, max_requests, window_seconds)

    def _refuse(retry_after):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many requests. Please try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    if on_refused is None:

        def _dependency(request: Request):
            allowed, retry_after = _check(request)
            if not allowed:
                _refuse(retry_after)

        return _dependency

    async def _noting_dependency(request: Request):
        allowed, retry_after = await run_in_threadpool(_check, request)
        if not allowed:
            try:
                await on_refused(request)
            except Exception:
                pass
            _refuse(retry_after)

    return _noting_dependency
