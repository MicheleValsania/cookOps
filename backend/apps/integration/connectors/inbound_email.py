"""Dedicated address connector: suppliers or the customer's own mailbox send or forward invoices to
<random>@facture.chefside.fr. A Cloudflare Email Worker signs each message and posts it to CookOps
(api/v1/integration/inbound-email/). CookOps never holds a password of the customer.

Security model:
- the address is random (not guessable) and can be regenerated at any time;
- every request carries an HMAC-SHA256 over timestamp, recipient and the whole message, with a secret
  shared only by the Worker and CookOps (COOKOPS_INBOUND_EMAIL_SECRETS, two values during a rotation);
- requests older than a few minutes are refused (replay);
- optional list of allowed senders; nothing is recorded without human review.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from django.conf import settings

from apps.integration.connectors.base import BaseConnector, ConnectorError, FetchBatch
from apps.integration.connectors.mime import clean_sender_rules

SIGNATURE_TOLERANCE_SECONDS = 300
LOCAL_PART_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"  # no 0/o/1/l: easy to copy by hand


def inbound_domain() -> str:
    return str(getattr(settings, "COOKOPS_INBOUND_EMAIL_DOMAIN", "") or "").strip().lower()


def inbound_secrets() -> list[str]:
    raw = str(getattr(settings, "COOKOPS_INBOUND_EMAIL_SECRETS", "") or "")
    return [value.strip() for value in raw.split(",") if len(value.strip()) >= 32]


def new_local_part(prefix: str) -> str:
    clean = "".join(ch for ch in str(prefix or "").lower() if ch.isalnum())[:20] or "fatture"
    token = "".join(secrets.choice(LOCAL_PART_ALPHABET) for _ in range(10))
    return f"{clean}-{token}"


def signed_payload(timestamp: str, recipient: str, body: bytes) -> bytes:
    return f"{timestamp}.{recipient.strip().lower()}.".encode("utf-8") + body


def sign(secret: str, timestamp: str, recipient: str, body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), signed_payload(timestamp, recipient, body), hashlib.sha256).hexdigest()


def verify_signature(*, timestamp: str, recipient: str, body: bytes, signature: str, now: float | None = None) -> bool:
    keys = inbound_secrets()
    if not keys or not timestamp.isdigit() or not signature:
        return False
    current = time.time() if now is None else now
    if abs(current - int(timestamp)) > SIGNATURE_TOLERANCE_SECONDS:
        return False
    return any(hmac.compare_digest(sign(key, timestamp, recipient, body), signature.strip().lower()) for key in keys)


class InboundEmailConnector(BaseConnector):
    kind = "inbound_email"
    needs_secret = False
    can_fetch = False

    @classmethod
    def clean_config(cls, config: dict) -> dict:
        config = dict(config or {})
        try:
            max_file_mb = int(config.get("max_file_mb") or 20)
        except (TypeError, ValueError):
            raise ValueError("max_file_mb: numero non valido.") from None
        if not 1 <= max_file_mb <= 25:  # Cloudflare Email Routing accepts messages up to 25 MiB.
            raise ValueError("max_file_mb: tra 1 e 25.")
        return {
            "allowed_senders": clean_sender_rules(config.get("allowed_senders")),
            "max_file_mb": max_file_mb,
            "ai_for_pdf": bool(config.get("ai_for_pdf", True)),
        }

    def fetch(self, cursor: dict, limit: int) -> FetchBatch:
        raise ConnectorError("Questa fonte riceve i messaggi da sola: non c'è nulla da scaricare.")
