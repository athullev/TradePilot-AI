"""
Optional API-key protection for state-changing endpoints.

Set the environment variable TRADEPILOT_API_KEY to enable it. Clients must
then send the same value in the ``X-API-Key`` header on every write
request. When the variable is unset, write endpoints stay open for local
development and a warning is logged at startup.

The key is read from the environment on each request, compared in
constant time, and never logged or returned in responses.
"""

import hmac
import logging
import os
from typing import Optional

from fastapi import Header, HTTPException


logger = logging.getLogger(__name__)

API_KEY_ENV_VAR = "TRADEPILOT_API_KEY"
API_KEY_HEADER = "X-API-Key"
MINIMUM_RECOMMENDED_KEY_LENGTH = 16


def configured_api_key() -> Optional[str]:
    value = os.environ.get(API_KEY_ENV_VAR, "").strip()
    return value or None


def write_protection_enabled() -> bool:
    return configured_api_key() is not None


def log_write_protection_status() -> None:
    """Log whether write protection is on. Never logs the key itself."""
    key = configured_api_key()

    if key is None:
        logger.warning(
            "%s is not set: write endpoints are NOT protected. "
            "Only use this for local development.",
            API_KEY_ENV_VAR,
        )
        return

    if len(key) < MINIMUM_RECOMMENDED_KEY_LENGTH:
        logger.warning(
            "%s is shorter than %d characters; use a longer random key.",
            API_KEY_ENV_VAR,
            MINIMUM_RECOMMENDED_KEY_LENGTH,
        )

    logger.info("API-key protection is enabled for write endpoints.")


def require_api_key(
    x_api_key: Optional[str] = Header(default=None, alias=API_KEY_HEADER),
) -> None:
    """FastAPI dependency for endpoints that change stored or in-memory state."""
    expected = configured_api_key()

    if expected is None:
        return

    supplied = (x_api_key or "").encode("utf-8")

    if not hmac.compare_digest(supplied, expected.encode("utf-8")):
        raise HTTPException(
            status_code=401,
            detail=f"A valid {API_KEY_HEADER} header is required.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
