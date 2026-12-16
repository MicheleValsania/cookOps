"""Plain-text e-mails sent by CookOps (invitations, password reset) through the Resend API.

Off unless both COOKOPS_EMAIL_FROM and COOKOPS_RESEND_API_KEY are set: callers then show the link
to the person who asked, who passes it on.
"""

from __future__ import annotations

import json
import logging
from urllib.request import Request, urlopen

from django.conf import settings

from apps.integration.connectors import resend_inbound

logger = logging.getLogger(__name__)

SEND_URL = f"{resend_inbound.API_BASE}/emails"


def is_enabled() -> bool:
    return bool(settings.COOKOPS_EMAIL_FROM) and bool(resend_inbound.api_key())


def send_text_email(*, to: str, subject: str, text: str) -> bool:
    """Send one e-mail. Returns False (and logs why, never the content) when it could not be sent."""
    if not is_enabled():
        return False
    body = json.dumps({"from": settings.COOKOPS_EMAIL_FROM, "to": [to], "subject": subject, "text": text})
    request = Request(
        SEND_URL,
        data=body.encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {resend_inbound.api_key()}",
            "Content-Type": "application/json",
            "User-Agent": resend_inbound.USER_AGENT,
        },
    )
    try:
        with urlopen(request, timeout=resend_inbound.TIMEOUT_SECONDS) as response:
            return 200 <= response.status < 300
    except Exception as exc:  # noqa: BLE001 - any failure means "not sent": the caller shows the link
        logger.warning("Outbound e-mail not sent: %s", resend_inbound._describe(exc))
        return False
