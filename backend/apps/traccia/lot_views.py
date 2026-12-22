"""CookOps endpoints on one kitchen lot (in process, no proxy): where it was used, closing, date, block."""

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import access
from .haccp_views import _ensure_access, _membership_role, _organization_id_for_request, _resolve_site
from .lot_actions import LotActionError, close_lot, correct_date, reopen_lot, set_block
from .lot_usage import lot_usage
from .models import Lot, MembershipRole
from .services import log_audit_event
from .supply import lot_site_ids


def site_and_lot(request, identifier, lot_id, *, write=False):
    """The site asked for and a lot it may see (its own or one of a site supplying it); else an error response."""
    site = _resolve_site(identifier, _organization_id_for_request(request))
    if site is None:
        return None, None, _ensure_access(request) or Response({"detail": "Unknown site.", "code": "unknown_site"}, status=status.HTTP_400_BAD_REQUEST)
    error = _ensure_access(request, site, write=write)
    if error:
        return None, None, error
    lot = get_object_or_404(Lot.objects.select_related("site", "fiche_product"), id=lot_id, site_id__in=lot_site_ids(site))
    return site, lot, None


class LotUsageView(APIView):
    """GET ?site=: the points that used the lot (from the labels) and those that may have used it."""

    permission_classes = [AllowAny]

    def get(self, request, lot_id):
        _site, lot, error = site_and_lot(request, request.query_params.get("site"), lot_id)
        if error:
            return error
        return Response(lot_usage(lot), status=status.HTTP_200_OK)


MANAGER_ROLES = {MembershipRole.ADMIN, MembershipRole.MANAGER, MembershipRole.CHEF}


def _manager_error(request, site):
    if _membership_role(request.user, site) not in MANAGER_ROLES:
        return Response({"detail": "Reserved to the person in charge.", "code": "role_forbidden"}, status=status.HTTP_403_FORBIDDEN)
    return None


def _lot_body(lot: Lot) -> dict:
    payload = lot.ai_payload or {}
    return {
        "lot_id": str(lot.id),
        "internal_lot_code": lot.internal_lot_code,
        "status": lot.status,
        "dlc_date": lot.dlc_date.isoformat() if lot.dlc_date else None,
        "date_kind": payload.get("date_kind") or "DLC",
        "closure": payload.get("closure"),
        "block": payload.get("block"),
        "corrections": payload.get("corrections") or [],
    }


class _LotActionView(APIView):
    permission_classes = [AllowAny]
    manager_only = True
    audit_action = ""

    def act(self, lot, data, by):  # pragma: no cover - overridden
        raise NotImplementedError

    def post(self, request, lot_id):
        data = request.data or {}
        site, lot, error = site_and_lot(request, data.get("site"), lot_id, write=True)
        if error:
            return error
        if self.manager_only:
            error = _manager_error(request, site)
            if error:
                return error
        try:
            lot = self.act(lot, data, access.actor_label(request) or "CookOps")
        except LotActionError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=status.HTTP_400_BAD_REQUEST)
        log_audit_event(action=self.audit_action, request=request, site=site, object_type="Lot", object_id=str(lot.id),
                        payload={key: str(value) for key, value in data.items() if key != "site"})
        return Response(_lot_body(lot), status=status.HTTP_200_OK)


class LotCloseView(_LotActionView):
    """POST {site, outcome: consumed|discarded|returned, note}: the lot is finished everywhere."""

    manager_only = False
    audit_action = "LOT_CLOSED"

    def act(self, lot, data, by):
        return close_lot(lot, outcome=str(data.get("outcome") or ""), by=by, note=str(data.get("note") or ""))


class LotReopenView(_LotActionView):
    """POST {site, reason}: a lot closed by mistake."""

    audit_action = "LOT_REOPENED"

    def act(self, lot, data, by):
        return reopen_lot(lot, by=by, reason=str(data.get("reason") or ""))


class LotDateCorrectionView(_LotActionView):
    """POST {site, dlc_date (YYYY-MM-DD or null), date_kind (DLC|DDM), reason, evidence}: date read wrong."""

    audit_action = "LOT_DATE_CORRECTED"

    def act(self, lot, data, by):
        raw = data.get("dlc_date")
        dlc_date = parse_date(str(raw)) if raw else None
        if raw and dlc_date is None:
            raise LotActionError("invalid_date", "dlc_date: YYYY-MM-DD.")
        return correct_date(lot, dlc_date=dlc_date, date_kind=data.get("date_kind"), reason=str(data.get("reason") or ""),
                            by=by, evidence=str(data.get("evidence") or ""))


class LotBlockView(_LotActionView):
    """POST {site, blocked: true|false, reason}: isolate the lot or release it."""

    audit_action = "LOT_BLOCK_CHANGED"

    def act(self, lot, data, by):
        return set_block(lot, blocked=bool(data.get("blocked")), reason=str(data.get("reason") or ""), by=by)
