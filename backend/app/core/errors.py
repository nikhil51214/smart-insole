"""How errors are described to API clients.

ValueError and its subclasses (including FilterError and ParseError) are raised deliberately with messages written for
the user, so they are shown as they are. Any other exception is a bug: it is logged in full under a short reference and
the client sees only the reference, plus the exception text outside production to help local debugging.
"""
from __future__ import annotations

import logging
import uuid

from app.core.config import get_settings

log = logging.getLogger("app")


def public_error(exc: BaseException, context: str = "") -> str:
    if isinstance(exc, ValueError):
        return str(exc)
    ref = uuid.uuid4().hex[:8]
    log.error("Internal error %s%s", ref, f" in {context}" if context else "", exc_info=exc)
    msg = f"Internal error (reference {ref})."
    if get_settings().environment != "production":
        msg += f" {type(exc).__name__}: {exc}"
    return msg
