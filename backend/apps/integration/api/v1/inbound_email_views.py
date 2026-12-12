"""Webhook of the dedicated invoice addresses (…@facture.chefside.fr).

Called only by the Cloudflare Email Worker (infra/cloudflare-email-worker). There is no user session:
the request is accepted only with a valid HMAC signature over timestamp, recipient and the whole raw
message (see connectors/inbound_email.py). Answers are short and never echo the message.
"""

from __future__ import annotations

import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.integration.connectors.inbound_email import inbound_secrets, verify_signature
from apps.integration.services.invoice_connectors import find_inbound_connector, receive_inbound_message

logger = logging.getLogger(__name__)

# Cloudflare Email Routing accepts messages up to 25 MiB; a little margin for headers.
MAX_INBOUND_BYTES = 26 * 1024 * 1024


@csrf_exempt
@require_POST
def inbound_email_webhook(request):
    if not inbound_secrets():
        return JsonResponse({"detail": "Inbound e-mail is not configured."}, status=503)

    try:
        declared = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_INBOUND_BYTES:
        return JsonResponse({"detail": "Message too large."}, status=413)
    body = request.read(MAX_INBOUND_BYTES + 1)
    if len(body) > MAX_INBOUND_BYTES:
        return JsonResponse({"detail": "Message too large."}, status=413)

    timestamp = str(request.headers.get("X-CookOps-Timestamp") or "")
    recipient = str(request.headers.get("X-CookOps-Recipient") or "").strip().lower()
    signature = str(request.headers.get("X-CookOps-Signature") or "")
    if not recipient or not verify_signature(timestamp=timestamp, recipient=recipient, body=body, signature=signature):
        return JsonResponse({"detail": "Invalid signature."}, status=401)

    connector = find_inbound_connector(recipient)
    if connector is None:
        # The Worker rejects the e-mail: the sender learns the address does not exist.
        return JsonResponse({"detail": "Unknown address."}, status=404)

    try:
        result = receive_inbound_message(connector, body)
    except Exception:
        logger.exception("Inbound e-mail for connector %s could not be stored", connector.id)
        # Error status: the Worker sends the message to the fallback mailbox, nothing is lost.
        return JsonResponse({"detail": "Message could not be stored."}, status=500)
    return JsonResponse(
        {
            "created": result["created"],
            "duplicates": result["duplicates"],
            "skipped": bool(result["skipped_messages"]),
        }
    )
