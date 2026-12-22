"""Phone endpoints of the reception: delivery note pages, label photos, and what was read of a delivery."""

import uuid

from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import Site

from . import access
from .reception import ReceptionError, delivery_summary, record_delivery_note, record_label_photo
from .services import log_audit_event
from .views import SITE_READ_ROLES, SITE_WRITE_ROLES, _ensure_site_role


def _site(request, site_code: str) -> Site | None:
    """The site of the signed-in organization with this code (a code is unique per organization only)."""
    organization = getattr(request.user, "organization", None)
    if organization is None or not site_code:
        return None
    return Site.objects.filter(organization=organization, code=site_code).first()


def _delivery_id(value) -> str | None:
    try:
        return str(uuid.UUID(str(value or "").strip()))
    except ValueError:
        return None


def _reception_request(request, roles):
    """(site, delivery_id, error response)."""
    data = request.data if request.method == "POST" else request.query_params
    site = _site(request, str(data.get("site_code") or "").strip())
    if site is None:
        return None, None, Response({"detail": "Unknown site_code.", "code": "unknown_site"}, status=status.HTTP_400_BAD_REQUEST)
    auth_error = _ensure_site_role(request, site, roles)
    if auth_error:
        return None, None, auth_error
    delivery_id = _delivery_id(data.get("delivery_id"))
    if delivery_id is None:
        return None, None, Response({"detail": "delivery_id must be a UUID.", "code": "invalid_delivery_id"}, status=status.HTTP_400_BAD_REQUEST)
    return site, delivery_id, None


def _captured_at(request):
    """When the phone took the photo (ISO date-time), so a photo sent late from its queue keeps its time."""
    raw = str(request.data.get("captured_at") or "").strip()
    return parse_datetime(raw) if raw else None


def _refused(error: ReceptionError) -> Response:
    return Response({"detail": str(error), "code": error.code}, status=status.HTTP_400_BAD_REQUEST)


class ReceptionDeliveryNoteView(APIView):
    """POST multipart: site_code, delivery_id, client_ref, captured_at, pages (one file per page, in order)."""

    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        site, delivery_id, error = _reception_request(request, SITE_WRITE_ROLES)
        if error:
            return error
        pages = [upload.read() for upload in request.FILES.getlist("pages")]
        try:
            document, created = record_delivery_note(
                site=site,
                pages=pages,
                delivery_id=delivery_id,
                client_ref=str(request.data.get("client_ref") or ""),
                captured_by=access.actor_label(request),
                captured_at=_captured_at(request),
            )
        except ReceptionError as exc:
            return _refused(exc)
        if created:
            log_audit_event(
                action="RECEPTION_DELIVERY_NOTE_CAPTURED",
                request=request,
                site=site,
                object_type="IntegrationDocument",
                object_id=str(document.id),
                payload={"delivery_id": delivery_id, "page_count": len(pages)},
            )
        return Response(
            {"document_id": str(document.id), "delivery_id": delivery_id, "status": document.status},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ReceptionLabelPhotoView(APIView):
    """POST multipart: site_code, delivery_id, client_ref, captured_at, photo. The lot exists at once; reading fills it."""

    permission_classes = [IsAuthenticated]
    parser_classes = (MultiPartParser, FormParser)

    def post(self, request):
        site, delivery_id, error = _reception_request(request, SITE_WRITE_ROLES)
        if error:
            return error
        upload = request.FILES.get("photo")
        try:
            document, lot, created = record_label_photo(
                site=site,
                photo=upload.read() if upload else b"",
                delivery_id=delivery_id,
                client_ref=str(request.data.get("client_ref") or ""),
                captured_by=access.actor_label(request),
                captured_at=_captured_at(request),
            )
        except ReceptionError as exc:
            return _refused(exc)
        if created:
            log_audit_event(
                action="RECEPTION_LABEL_CAPTURED",
                request=request,
                site=site,
                object_type="Lot",
                object_id=str(lot.id),
                payload={"delivery_id": delivery_id, "document_id": str(document.id), "internal_lot_code": lot.internal_lot_code},
            )
        return Response(
            {
                "document_id": str(document.id),
                "delivery_id": delivery_id,
                "lot_id": str(lot.id),
                "internal_lot_code": lot.internal_lot_code,
                "status": document.status,
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ReceptionDeliveryView(APIView):
    """GET ?site_code=&delivery_id=: the delivery note(s) and the lots of a delivery, as read so far."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        site, delivery_id, error = _reception_request(request, SITE_READ_ROLES)
        if error:
            return error
        return Response(delivery_summary(site, delivery_id), status=status.HTTP_200_OK)
