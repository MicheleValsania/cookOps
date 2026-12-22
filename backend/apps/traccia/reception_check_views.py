"""CookOps endpoints of the reception check (see reception_check.py)."""

from datetime import timedelta

from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import access
from .haccp_views import _ensure_access, _organization_id_for_request, _resolve_site
from .kitchen_time import kitchen_today
from .reception_check import CheckError, decide_lot, deliveries, resolve_line, sensitive_categories
from .services import log_audit_event

MAX_DAYS = 62


def _site_or_error(request, identifier, *, write=False):
    site = _resolve_site(identifier, _organization_id_for_request(request))
    if site is None:
        auth_error = _ensure_access(request)
        return None, auth_error or Response({"detail": "Unknown site.", "code": "unknown_site"}, status=status.HTTP_400_BAD_REQUEST)
    return site, _ensure_access(request, site, write=write)


class ReceptionCheckListView(APIView):
    """GET ?site=&date_from=&date_to=: the deliveries of the period (default: the last 7 days), newest first."""

    permission_classes = [AllowAny]

    def get(self, request):
        site, error = _site_or_error(request, request.query_params.get("site"))
        if error:
            return error
        date_to = parse_date(request.query_params.get("date_to") or "") or kitchen_today()
        date_from = parse_date(request.query_params.get("date_from") or "") or date_to - timedelta(days=6)
        if date_from > date_to or (date_to - date_from).days >= MAX_DAYS:
            return Response({"detail": f"Period of 1 to {MAX_DAYS} days.", "code": "invalid_period"}, status=status.HTTP_400_BAD_REQUEST)
        rows = deliveries(site, date_from, date_to)
        return Response(
            {
                "site_id": str(site.id),
                "date_from": date_from.isoformat(),
                "date_to": date_to.isoformat(),
                "sensitive_categories": sorted(sensitive_categories(site.organization)),
                "deliveries": rows,
            },
            status=status.HTTP_200_OK,
        )


class ReceptionCheckLotDecisionView(APIView):
    """POST {site, action: link|unlink|no_line|reset, line_id}: what the person in charge says about a lot."""

    permission_classes = [AllowAny]

    def post(self, request, lot_id):
        data = request.data or {}
        site, error = _site_or_error(request, data.get("site"), write=True)
        if error:
            return error
        try:
            lot = decide_lot(site=site, lot_id=lot_id, action=str(data.get("action") or ""), line_id=data.get("line_id"),
                             by=access.actor_label(request))
        except CheckError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=status.HTTP_400_BAD_REQUEST)
        log_audit_event(action="RECEPTION_CHECK_LOT_DECIDED", request=request, site=site, object_type="Lot", object_id=str(lot.id),
                        payload={"action": data.get("action"), "line_id": str(data.get("line_id") or "")})
        return Response({"lot_id": str(lot.id), "decision": (lot.ai_payload or {}).get("reception_check")}, status=status.HTTP_200_OK)


class ReceptionCheckLineResolutionView(APIView):
    """POST {site, reason: not_sensitive|non_conformity|photo_elsewhere|other|"" , note}: a missing photo explained."""

    permission_classes = [AllowAny]

    def post(self, request, line_id):
        data = request.data or {}
        site, error = _site_or_error(request, data.get("site"), write=True)
        if error:
            return error
        try:
            line = resolve_line(site=site, line_id=line_id, reason=str(data.get("reason") or ""), note=str(data.get("note") or ""),
                                by=access.actor_label(request))
        except CheckError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=status.HTTP_400_BAD_REQUEST)
        log_audit_event(action="RECEPTION_CHECK_LINE_RESOLVED", request=request, site=site, object_type="GoodsReceiptLine",
                        object_id=str(line.id), payload={"reason": data.get("reason") or "", "note": str(data.get("note") or "")[:500]})
        resolution = ((line.receipt.metadata or {}).get("reception_check") or {}).get("lines", {}).get(str(line.id))
        return Response({"line_id": str(line.id), "resolution": resolution}, status=status.HTTP_200_OK)
