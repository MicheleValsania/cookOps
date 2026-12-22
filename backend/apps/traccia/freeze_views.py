"""CookOps endpoints of the freezing / thawing register (in process, no proxy), see freeze.py."""

from datetime import timedelta

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import freeze
from .kitchen_time import kitchen_today
from .models import LabelPrintJob
from .reception_check_views import _site_or_error
from .views import freeze_end_response

MAX_DAYS = 93


class FreezeRegisterView(APIView):
    """GET ?site=&date_from=&date_to=: freezing and thawing labels of the period (default: the last 30 days)."""

    permission_classes = [AllowAny]

    def get(self, request):
        site, error = _site_or_error(request, request.query_params.get("site"))
        if error:
            return error
        date_to = parse_date(request.query_params.get("date_to") or "") or kitchen_today()
        date_from = parse_date(request.query_params.get("date_from") or "") or date_to - timedelta(days=29)
        if date_from > date_to or (date_to - date_from).days >= MAX_DAYS:
            return Response({"detail": f"Period of 1 to {MAX_DAYS} days.", "code": "invalid_period"}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "limits": freeze.limits(site.organization),
             "results": freeze.register(site, date_from, date_to)},
            status=status.HTTP_200_OK,
        )


class FreezeCycleEndView(APIView):
    """POST {site, cycle_end, core_temp_c, immediate_action}: end of a cycle typed in the office."""

    permission_classes = [AllowAny]

    def post(self, request, job_id):
        site, error = _site_or_error(request, (request.data or {}).get("site"), write=True)
        if error:
            return error
        job = get_object_or_404(LabelPrintJob, id=job_id, site=site)
        return freeze_end_response(request, site, job)
