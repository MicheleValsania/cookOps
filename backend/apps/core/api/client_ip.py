import hashlib

from django.conf import settings
from django.http import HttpRequest


def client_ip(request: HttpRequest) -> str:
    """Address of the caller, as reported by the hosting proxy.

    On Railway the edge proxy overwrites X-Real-IP on every request, so the client cannot choose it.
    X-Forwarded-For is never read: its first value can be sent by the client and would let anyone
    reset the login attempt counter by changing the header.
    """
    header = str(getattr(settings, "COOKOPS_CLIENT_IP_META_KEY", "") or "")
    if header:
        value = str(request.META.get(header, "") or "").strip()
        if value:
            return value
    return str(request.META.get("REMOTE_ADDR", "") or "unknown")


def attempt_cache_key(prefix: str, request: HttpRequest) -> str:
    digest = hashlib.sha256(client_ip(request).encode("utf-8")).hexdigest()
    return f"{prefix}:{digest}"
