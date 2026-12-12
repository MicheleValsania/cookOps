"""Dedicated invoice addresses received by Resend (alternative to the Cloudflare Email Worker).

Resend receives every address of the receiving subdomain (e.g. <random>@facture.chefside.fr) and posts an
`email.received` event to CookOps. The event holds only metadata: CookOps then asks the Resend API for the
original message (`raw.download_url`, a signed short-lived link) and processes it exactly like a message
from the Worker (same MIME parsing, duplicates, tenant found from the address).

Security:
- webhook signed by Resend with Svix: base64 HMAC-SHA256 over "<svix-id>.<svix-timestamp>.<body>", key =
  base64 part of the `whsec_…` secret (COOKOPS_RESEND_WEBHOOK_SECRETS, two values during a rotation);
  events older or newer than 5 minutes are refused;
- Resend has no read-only key: reading received e-mails needs a "Full access" key, which can also send and
  manage domains. It lives only in Railway (never in code), with a recognisable name, and is replaced at
  the first doubt. When possible, isolate it in an account used only for receiving;
- the message itself is downloaded from Resend by CookOps, never taken from the request.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from urllib.error import HTTPError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from django.conf import settings

SIGNATURE_TOLERANCE_SECONDS = 300
API_BASE = "https://api.resend.com"
TIMEOUT_SECONDS = 30
# Resend rejects requests without a User-Agent, and the edge in front of it blocks urllib's default one
# ("Python-urllib/3.x") with 403 / error 1010: always send our own.
USER_AGENT = "CookOps/1.0 (+https://chefside.fr)"
MAX_RAW_BYTES = 30 * 1024 * 1024  # CookOps limit (invoices are small); larger messages are refused.


class ResendError(Exception):
    """The message could not be fetched from Resend (Resend retries the webhook later)."""


def webhook_secrets() -> list[bytes]:
    """Decoded signing keys; values that are not a valid `whsec_` secret are ignored."""
    keys = []
    for value in str(getattr(settings, "COOKOPS_RESEND_WEBHOOK_SECRETS", "") or "").split(","):
        value = value.strip()
        if not value.startswith("whsec_"):
            continue
        try:
            key = base64.b64decode(value[len("whsec_"):], validate=True)
        except (binascii.Error, ValueError):
            continue
        if len(key) >= 16:
            keys.append(key)
    return keys


def api_key() -> str:
    return str(getattr(settings, "COOKOPS_RESEND_API_KEY", "") or "").strip()


def is_configured() -> bool:
    return bool(webhook_secrets() and api_key())


def sign(key: bytes, msg_id: str, timestamp: str, body: bytes) -> str:
    content = f"{msg_id}.{timestamp}.".encode("utf-8") + body
    return base64.b64encode(hmac.new(key, content, hashlib.sha256).digest()).decode("ascii")


def verify_signature(*, msg_id: str, timestamp: str, signature_header: str, body: bytes, now: float | None = None) -> bool:
    keys = webhook_secrets()
    if not keys or not msg_id or not timestamp.isdigit() or not signature_header:
        return False
    current = time.time() if now is None else now
    if abs(current - int(timestamp)) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    # The header may carry several "v1,<base64>" values (secret rotation on Resend's side).
    received = [part.split(",", 1)[1] for part in signature_header.split() if part.startswith("v1,")]
    expected = [sign(key, msg_id, timestamp, body) for key in keys]
    return any(hmac.compare_digest(a, b) for a in received for b in expected)


def event_recipients(data: dict) -> list[str]:
    """Addresses the message was delivered to: envelope recipients first (forwarding rules keep the
    original To), then To / Cc / Bcc."""
    found = []
    for field in ("received_for", "to", "cc", "bcc"):
        values = data.get(field) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            address = str(value or "").strip().lower()
            if "<" in address and ">" in address:
                address = address[address.index("<") + 1 : address.index(">")]
            if address and address not in found:
                found.append(address)
    return found


def _describe(exc: Exception) -> str:
    """Short reason for the logs, never the response body (it could hold message content)."""
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    return exc.__class__.__name__


def _get(url: str, headers: dict, limit: int) -> bytes:
    headers = {"User-Agent": USER_AGENT, **headers}
    with urlopen(Request(url, headers=headers), timeout=TIMEOUT_SECONDS) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ResendError("Messaggio troppo grande.")
    return data


def fetch_raw_message(email_id: str) -> bytes:
    """Original e-mail (MIME, attachments included) of a received message."""
    if not email_id or len(email_id) > 128:
        raise ResendError("email_id non valido.")
    try:
        meta = json.loads(
            _get(
                f"{API_BASE}/emails/receiving/{quote(email_id, safe='')}",
                {"Authorization": f"Bearer {api_key()}", "Accept": "application/json"},
                1024 * 1024,
            ).decode("utf-8")
        )
    except ResendError:
        raise
    except Exception as exc:
        raise ResendError(f"Lettura del messaggio da Resend non riuscita: {_describe(exc)}.") from None
    download_url = str(((meta or {}).get("raw") or {}).get("download_url") or "")
    if urlparse(download_url).scheme != "https":
        raise ResendError("Resend non ha fornito il messaggio originale.")
    try:
        return _get(download_url, {}, MAX_RAW_BYTES)
    except ResendError:
        raise
    except Exception as exc:
        raise ResendError(f"Download del messaggio non riuscito: {_describe(exc)}.") from None
