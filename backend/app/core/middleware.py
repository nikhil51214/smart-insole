"""ASGI middleware: request body size limits and security response headers."""
from __future__ import annotations

import json


class BodySizeLimitMiddleware:
    """Reject request bodies above a limit before they reach the multipart parser.

    Starlette spools a whole multipart upload to a temporary file before the endpoint runs, so a limit enforced only in
    the endpoint still lets a client fill the disk. This middleware checks Content-Length up front and also counts bytes
    for chunked requests that do not declare a length.
    """

    def __init__(self, app, upload_limit_bytes: int, json_limit_bytes: int = 5 * 1024 * 1024):
        self.app = app
        self.upload_limit = upload_limit_bytes + 1024 * 1024  # allowance for multipart boundaries and form fields
        self.json_limit = json_limit_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        is_multipart = headers.get("content-type", "").startswith("multipart/form-data")
        limit = self.upload_limit if is_multipart else self.json_limit
        declared = headers.get("content-length")
        if declared is not None:
            try:
                if int(declared) > limit:
                    return await self._reject(send, limit, is_multipart)
            except ValueError:
                return await self._reject(send, limit, is_multipart, status=400, message="Invalid Content-Length header.")

        received = 0
        exceeded = False
        replaced = False

        async def counting_receive():
            # Once the limit is passed, report a disconnect so the parser stops reading. The framework then answers
            # with its own error, which tracking_send replaces with a 413.
            nonlocal received, exceeded
            if exceeded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    return {"type": "http.disconnect"}
            return message

        async def tracking_send(message):
            nonlocal replaced
            if exceeded:
                if not replaced and message["type"] == "http.response.start":
                    replaced = True
                    await self._reject(send, limit, is_multipart)
                return
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except Exception:
            # The app may raise (for example ClientDisconnect) instead of answering once the body is cut off.
            if not exceeded:
                raise
        if exceeded and not replaced:
            await self._reject(send, limit, is_multipart)

    @staticmethod
    async def _reject(send, limit, is_multipart, status=413, message=None):
        if message is None:
            mb = limit / (1024 * 1024)
            message = (f"Upload exceeds the {mb - 1:.0f} MB limit." if is_multipart
                       else f"Request body exceeds the {mb:.0f} MB limit.")
        body = json.dumps({"detail": message}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})


SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]


class SecurityHeadersMiddleware:
    """Add conservative security headers to every HTTP response."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                existing = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [h for h in SECURITY_HEADERS if h[0] not in existing]
            await send(message)

        await self.app(scope, receive, send_with_headers)
