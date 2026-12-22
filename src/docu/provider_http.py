"""Bounded, credential-safe HTTP boundary for runtime API providers."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Iterator
from typing import Any, NoReturn
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_RESPONSE_BYTES = 8 * 1024 * 1024
# ``timeout`` bounds each socket operation; a server that drips one byte just under it
# could hold a request forever, so the whole exchange also gets a deadline.
TOTAL_DEADLINE_FACTOR = 4
CHUNK_BYTES = 64 * 1024


class ProviderHTTPError(ValueError):
    """Provider transport or payload failure without upstream details."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(  # type: ignore[no-untyped-def]
        self, req, fp, code, msg, headers, newurl
    ):
        return None


def provider_endpoint(host: str, endpoint: str) -> str:
    result = None
    try:
        parsed = urlsplit(host)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or "?" in host
            or "#" in host
            or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in host)
            or (parsed.port is not None and not 0 < parsed.port <= 65535)
            or endpoint not in {"chat/completions", "embeddings", "rerank"}
        ):
            raise ValueError
        path = parsed.path.rstrip("/")
        for suffix in ("/chat/completions", "/embeddings", "/rerank"):
            if path.endswith(suffix):
                path = path[: -len(suffix)]
                break
        path = (path or "/v1") + "/" + endpoint
        result = urlunsplit((parsed.scheme, parsed.netloc.lower(), path, "", ""))
    except (ValueError, TypeError):
        pass
    if result is None:
        raise ProviderHTTPError("invalid provider endpoint")
    return result


def open_provider_request(request: Request, timeout: float) -> Any:
    return build_opener(NoRedirect()).open(request, timeout=timeout)


def _reject_constant(value: str) -> NoReturn:
    raise ValueError("nonfinite JSON")


def _prepared_request(
    url: str, token: str, payload: dict[str, Any], timeout: float, *, stream: bool
) -> Request:
    # Validate even direct transport callers, before constructing headers or opening a socket.
    provider_endpoint(url, "embeddings")
    if (
        not token
        or token != token.strip()
        or any(ord(c) < 32 or ord(c) == 127 for c in token)
    ):
        raise ValueError
    if not math.isfinite(timeout) or not 0 < timeout <= 120:
        raise ValueError
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
        # ADR-004: the gateway's L1/L2 caches are not permission-keyed,
        # so every call opts out of them.
        "Cache-Control": "no-store",
    }
    if stream:
        headers["Accept"] = "text/event-stream"
    return Request(
        url,
        data=json.dumps(payload, allow_nan=False).encode(),
        headers=headers,
        method="POST",
    )


def post_json(
    url: str, token: str, payload: dict[str, Any], timeout: float
) -> dict[str, Any]:
    result = None
    try:
        request = _prepared_request(url, token, payload, timeout, stream=False)
        with open_provider_request(request, timeout) as response:
            if not 200 <= response.getcode() < 300:
                raise ValueError
            deadline = time.monotonic() + timeout * TOTAL_DEADLINE_FACTOR
            raw = b""
            while len(raw) <= MAX_RESPONSE_BYTES:
                piece = response.read(
                    min(CHUNK_BYTES, MAX_RESPONSE_BYTES + 1 - len(raw))
                )
                if not piece:
                    break
                raw += piece
                if time.monotonic() > deadline:
                    raise ValueError
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError
        body = json.loads(raw, parse_constant=_reject_constant)
        if not isinstance(body, dict):
            raise TypeError
        result = body
    except Exception:  # noqa: BLE001, S110 — upstream errors may contain secrets
        # Raise outside the handler: even hidden exception context can retain secrets.
        pass
    if result is None:
        raise ProviderHTTPError("provider request failed")
    return result


def post_json_stream(
    url: str, token: str, payload: dict[str, Any], timeout: float
) -> Iterator[dict[str, Any]]:
    """POST and yield the JSON object of each ``data:`` line of an SSE reply.

    Stops at ``data: [DONE]``. Total bytes are capped like :func:`post_json`, and
    any failure becomes a bare :class:`ProviderHTTPError` (no upstream detail).
    """
    failed = False
    try:
        request = _prepared_request(url, token, payload, timeout, stream=True)
        with open_provider_request(request, timeout) as response:
            if not 200 <= response.getcode() < 300:
                raise ValueError
            received = 0
            deadline = time.monotonic() + timeout * TOTAL_DEADLINE_FACTOR
            while True:
                line = response.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    break
                if time.monotonic() > deadline:
                    raise ValueError
                received += len(line)
                if received > MAX_RESPONSE_BYTES:
                    raise ValueError
                text = line.decode("utf-8").strip()
                if not text.startswith("data:"):
                    continue
                data = text[5:].strip()
                if data == "[DONE]":
                    return
                body = json.loads(data, parse_constant=_reject_constant)
                if not isinstance(body, dict):
                    raise TypeError
                yield body
    except Exception:  # noqa: BLE001 — upstream errors may contain secrets
        failed = True
    if failed:
        raise ProviderHTTPError("provider request failed")
