"""CookOps endpoints on one kitchen lot (read in process, no proxy): where it was used."""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .haccp_views import _ensure_access, _organization_id_for_request, _resolve_site
from .lot_usage import lot_usage
from .models import Lot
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
