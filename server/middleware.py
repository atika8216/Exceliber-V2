"""
Production middleware: request logging, error handling, rate limit headers,
and on-behalf-of user token extraction for Databricks Apps.
"""

import logging
import time
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse

from server.config import user_access_token

logger = logging.getLogger(__name__)

RATE_LIMIT_LIMIT = "100"
RATE_LIMIT_REMAINING = "100"
RATE_LIMIT_RESET = "60"


class UserTokenMiddleware(BaseHTTPMiddleware):
    """Extract the on-behalf-of user token from Databricks Apps proxy headers.

    The Databricks Apps reverse proxy sets X-Forwarded-Access-Token when the
    caller is an authenticated workspace user.  We store the value in a
    ContextVar so that any downstream code (LLM client, SDK calls) can use it
    without needing the Request object.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        token = request.headers.get("X-Forwarded-Access-Token")
        reset_token = user_access_token.set(token)
        try:
            return await call_next(request)
        finally:
            user_access_token.reset(reset_token)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Log method, path, status, and duration for every request."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000
        logger.info(
            "%s %s %d %.2fms",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response


class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    """Catch unhandled exceptions and return structured JSON error responses."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        try:
            return await call_next(request)
        except Exception as e:
            logger.exception("Unhandled exception: %s", e)
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "detail": str(e),
                    "type": type(e).__name__,
                },
            )


class RateLimitHeadersMiddleware(BaseHTTPMiddleware):
    """Add rate limiting headers to responses (informational; actual limiting in production)."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = RATE_LIMIT_LIMIT
        response.headers["X-RateLimit-Remaining"] = RATE_LIMIT_REMAINING
        response.headers["X-RateLimit-Reset"] = RATE_LIMIT_RESET
        return response
