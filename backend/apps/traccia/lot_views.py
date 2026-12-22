"""CookOps endpoints on one kitchen lot (in process, no proxy): where it was used, closing, date, block."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import access, lot_register, lot_rules
from .haccp_views import _ensure_access, _membership_role, _organization_id_for_request, _resolve_site
from .lot_actions import LotActionError, close_lot, correct_date, reopen_lot, set_block, set_live_shellfish
from .lot_usage import lot_usage
from .models import Lot, MembershipRole
from .services import log_audit_event


def site_and_lot(request, identifier, lot_id, *, write=False):
    """The site asked for and a lot of its network (its own, of a site supplying it or supplied by it); else an error."""
    site = _resolve_site(identifier, _organization_id_for_request(request))
    if site is None:
        return None, None, _ensure_access(request) or Response({"detail": "Unknown site.", "code": "unknown_site"}, status=status.HTTP_400_BAD_REQUEST)
    error = _ensure_access(request, site, write=write)
    if error:
        return None, None, error
    lot = get_object_or_404(Lot.objects.select_related("site", "fiche_product"), id=lot_id, site_id__in=lot_register.network_site_ids(site))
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
        "date_kind": lot_rules.date_kind(lot),
        "closure": lot_rules.closure(lot),
        "block": lot_rules.block(lot),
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


class LotShellfishView(_LotActionView):
    """POST {site, live: true|false}: live bivalve molluscs (label kept 60 days)."""

    audit_action = "LOT_SHELLFISH_MARKED"

    def act(self, lot, data, by):
        return set_live_shellfish(lot, live=bool(data.get("live")), by=by)


def _site(request, identifier, *, write=False):
    site = _resolve_site(identifier, _organization_id_for_request(request))
    if site is None:
        return None, _ensure_access(request) or Response({"detail": "Unknown site.", "code": "unknown_site"}, status=status.HTTP_400_BAD_REQUEST)
    return site, _ensure_access(request, site, write=write)


class LotRegisterView(APIView):
    """GET ?site=&q=&date_from=&date_to=&point=&state=open|closed|blocked|to_check|keep_label&export=csv."""

    permission_classes = [AllowAny]

    def get(self, request):
        params = request.query_params
        site, error = _site(request, params.get("site"))
        if error:
            return error
        point = _resolve_site(params.get("point"), site.organization_id) if params.get("point") else None
        rows = lot_register.register(
            site, q=params.get("q", ""), date_from=parse_date(params.get("date_from") or ""), date_to=parse_date(params.get("date_to") or ""),
            point_id=point.id if point else None, state=params.get("state", ""),
            limit=5000 if params.get("export") == "csv" else 300,
        )
        if params.get("export") == "csv":
            response = HttpResponse("\ufeff" + lot_register.register_csv(rows), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="registre-lots-{site.code}.csv"'
            return response
        return Response({"results": rows}, status=status.HTTP_200_OK)


class LotRecallView(APIView):
    """GET ?site=: what a recall of the lot covers. POST {site, reason, severity}: block it all, open a non-conformity."""

    permission_classes = [AllowAny]

    def get(self, request, lot_id):
        _site_row, lot, error = site_and_lot(request, request.query_params.get("site"), lot_id)
        if error:
            return error
        return Response(lot_register.recall(lot), status=status.HTTP_200_OK)

    def post(self, request, lot_id):
        data = request.data or {}
        site, lot, error = site_and_lot(request, data.get("site"), lot_id, write=True)
        if error:
            return error
        error = _manager_error(request, site)
        if error:
            return error
        by = access.actor_label(request) or "CookOps"
        try:
            nc = lot_register.start_recall(lot, reason=str(data.get("reason") or ""), severity=str(data.get("severity") or "major"),
                                           by=by, user=access.actor(request), site=site)
        except ValueError as exc:
            return Response({"detail": str(exc), "code": "invalid_recall"}, status=status.HTTP_400_BAD_REQUEST)
        log_audit_event(action="LOT_RECALL_STARTED", request=request, site=site, object_type="Lot", object_id=str(lot.id),
                        payload={"non_conformity_id": str(nc.id), "lot_ids": nc.metadata["lot_ids"]})
        return Response({"non_conformity_id": str(nc.id), "blocked_lot_ids": nc.metadata["lot_ids"]}, status=status.HTTP_201_CREATED)


class LotsInUseView(APIView):
    """GET ?site=&day=YYYY-MM-DD: lots that may have been used that day (labelled = observed, open = deduced)."""

    permission_classes = [AllowAny]

    def get(self, request):
        site, error = _site(request, request.query_params.get("site"))
        if error:
            return error
        day = parse_date(request.query_params.get("day") or "")
        if day is None:
            return Response({"detail": "day: YYYY-MM-DD.", "code": "invalid_day"}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"day": day.isoformat(), "results": lot_register.lots_in_use(site, day)}, status=status.HTTP_200_OK)
