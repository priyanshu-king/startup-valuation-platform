"""Work out the visitor's IP address for rate limiting.

Behind a hosting proxy the socket peer is the proxy, so every visitor would
share one rate-limit bucket. A forwarded header is trusted only when the
deployment says so (``CLIENT_IP_HEADER`` or ``TRUSTED_PROXY_COUNT``); by
default the socket peer is used and anything a client sends in
X-Forwarded-For is ignored, so the header cannot be spoofed to dodge limits.
"""

from ipaddress import ip_address

from fastapi import Request

from core.config import settings


def _valid(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    # "[2001:db8::1]:443" or "203.0.113.9:1234" → bare address
    if value.startswith("[") and "]" in value:
        value = value[1:value.index("]")]
    elif value.count(":") == 1:
        value = value.split(":", 1)[0]
    try:
        return str(ip_address(value))
    except ValueError:
        return None


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    header = settings.CLIENT_IP_HEADER.strip().lower()
    if header:
        raw = request.headers.get(header, "")
        # Right-most entry: the value added by the proxy nearest to us. Platforms
        # that overwrite the header (Vercel) send a single value.
        parts = [p for p in raw.split(",") if p.strip()]
        found = _valid(parts[-1]) if parts else None
        return found or peer
    hops = settings.TRUSTED_PROXY_COUNT
    if hops > 0:
        parts = [p for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if len(parts) >= hops:
            found = _valid(parts[-hops])
            if found:
                return found
    return _valid(peer) or peer
