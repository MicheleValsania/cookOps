"""Webhooks of the dedicated invoice addresses (…@facture.chefside.fr).

Two ways in, same processing: the Cloudflare Email Worker (infra/cloudflare-email-worker, signed raw
message) or Resend inbound (signed event, message downloaded from Resend, see connectors/resend_inbound.py).
Worker path: There is no user session:
the request is accepted only with a valid HMAC signature over timestamp, recipient and the whole raw
message (see connectors/inbound_email.py). Answers are short and never echo the message.
"""

from __future__ import annotations

import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

import json

from apps.integration.connectors import resend_inbound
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


MAX_EVENT_BYTES = 256 * 1024  # a Resend event holds metadata only


@csrf_exempt
@require_POST
def resend_inbound_webhook(request):
    """`email.received` events from Resend (signed with Svix). The message is then downloaded from Resend.

    Answers: 2xx when done or deliberately ignored (Resend must not retry), 401 on a bad signature,
    5xx when the message could not be fetched or stored (Resend retries; it keeps the e-mail meanwhile).
    """
    if not resend_inbound.is_configured():
        return JsonResponse({"detail": "Resend inbound is not configured."}, status=503)

    body = request.read(MAX_EVENT_BYTES + 1)
    if len(body) > MAX_EVENT_BYTES:
        return JsonResponse({"detail": "Event too large."}, status=413)
    if not resend_inbound.verify_signature(
        msg_id=str(request.headers.get("svix-id") or ""),
        timestamp=str(request.headers.get("svix-timestamp") or ""),
        signature_header=str(request.headers.get("svix-signature") or ""),
        body=body,
    ):
        return JsonResponse({"detail": "Invalid signature."}, status=401)

    try:
        event = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"detail": "Invalid event."}, status=400)
    if not isinstance(event, dict) or event.get("type") != "email.received":
        return JsonResponse({"ignored": "event type"})
    data = event.get("data") if isinstance(event.get("data"), dict) else {}

    connector = None
    for recipient in resend_inbound.event_recipients(data):
        connector = find_inbound_connector(recipient)
        if connector is not None:
            break
    if connector is None:
        # Not one of our addresses (or a regenerated one): nothing to do, Resend must not retry.
        logger.info("Resend inbound e-mail %s: no matching address", str(data.get("email_id") or "")[:64])
        return JsonResponse({"ignored": "unknown address"})

    try:
        raw = resend_inbound.fetch_raw_message(str(data.get("email_id") or ""))
    except resend_inbound.ResendError as exc:
        logger.warning("Resend inbound e-mail for connector %s not fetched: %s", connector.id, exc)
        return JsonResponse({"detail": "Message could not be fetched."}, status=502)

    try:
        result = receive_inbound_message(connector, raw)
    except Exception:
        logger.exception("Resend inbound e-mail for connector %s could not be stored", connector.id)
        return JsonResponse({"detail": "Message could not be stored."}, status=500)
    return JsonResponse(
        {
            "created": result["created"],
            "duplicates": result["duplicates"],
            "skipped": bool(result["skipped_messages"]),
        }
    )
