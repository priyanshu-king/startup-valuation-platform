"""Logging with request IDs, and optional Sentry error reporting (Phase 4B).

* Every log line written while a request is handled carries that request's ID
  (``[req=…]``), the same ID returned to the browser in ``X-Request-ID``, so a
  user-reported error can be matched to the server log.
* Sentry starts only when ``SENTRY_DSN`` is set. Events are scrubbed before
  they leave the server: no cookies, no Authorization/CSRF headers, no request
  bodies (they hold financial inputs and passwords), no query strings, no
  user IP or email. ``send_default_pii`` stays off.
"""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar

from core.config import settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{6,64}$")
_sentry_enabled = False

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] [req=%(request_id)s] %(message)s"
SENSITIVE_HEADERS = {"cookie", "set-cookie", "authorization", "x-csrf-token", "proxy-authorization"}


def safe_request_id(incoming: str | None, fallback: str) -> str:
    """Accept a caller's X-Request-ID only if it is short and plain (no log injection)."""
    return incoming if incoming and _REQUEST_ID.match(incoming) else fallback


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


def setup_logging() -> None:
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
    for handler in root.handlers:
        if not any(isinstance(f, RequestIdFilter) for f in handler.filters):
            handler.addFilter(RequestIdFilter())
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root.setLevel(settings.LOG_LEVEL.upper())


# ─── Sentry ────────────────────────────────────────────────────────────────

def scrub_event(event: dict, _hint: dict | None = None) -> dict | None:
    # The unhandled-error log line duplicates the exception reported by report_exception().
    message = ((event.get("logentry") or {}).get("message") or "")
    if event.get("logger") == "startup_valuation" and message.startswith("Unhandled error on"):
        return None
    request = event.get("request") or {}
    headers = request.get("headers")
    if isinstance(headers, dict):
        request["headers"] = {k: ("[removed]" if k.lower() in SENSITIVE_HEADERS else v) for k, v in headers.items()}
    for key in ("data", "cookies", "query_string", "env"):
        if key in request:
            request[key] = "[removed]"
    if isinstance(request.get("url"), str):
        request["url"] = request["url"].split("?", 1)[0].split("#", 1)[0]
    user = event.get("user")
    if isinstance(user, dict):   # keep only the numeric account id, never email or IP
        event["user"] = {"id": user["id"]} if "id" in user else {}
    return event


def init_sentry() -> bool:
    global _sentry_enabled
    dsn = settings.SENTRY_DSN.get_secret_value()
    if not dsn:
        return False
    import sentry_sdk  # noqa: PLC0415

    sentry_sdk.init(
        dsn=dsn,
        environment=settings.SENTRY_ENVIRONMENT or settings.ENVIRONMENT,
        release=settings.SENTRY_RELEASE or None,
        send_default_pii=False,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        before_send=scrub_event,
        max_request_body_size="never",
        include_local_variables=False,   # stack frames could hold passwords or financial inputs
    )
    _sentry_enabled = True
    logging.getLogger("startup_valuation").info("Sentry error reporting enabled (%s).",
                                                settings.SENTRY_ENVIRONMENT or settings.ENVIRONMENT)
    return True


def report_exception(exc: BaseException, request_id: str, path: str, method: str) -> None:
    if not _sentry_enabled:
        return
    import sentry_sdk  # noqa: PLC0415

    with sentry_sdk.new_scope() as scope:
        scope.set_tag("request_id", request_id)
        scope.set_tag("route", f"{method} {path}")
        sentry_sdk.capture_exception(exc)
