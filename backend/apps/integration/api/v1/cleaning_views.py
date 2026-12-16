from __future__ import annotations

from datetime import timedelta
from urllib.parse import urlsplit

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.tenancy import get_tenant_site, organization_id_for
from apps.integration.api.v1.serializers import (
    CleaningBatchCompleteSerializer,
    CleaningCategorySerializer,
    CleaningElementSerializer,
    CleaningPlanGenerateSerializer,
    CleaningPlanSerializer,
    CleaningProcedureSerializer,
    CleaningRoutineSerializer,
)
from apps.integration.models import (
    CleaningCadence,
    CleaningCategory,
    CleaningElement,
    CleaningPlan,
    CleaningProcedure,
    CleaningProductHabit,
    CleaningRoutine,
)
from apps.integration.services.cleaning_protocol import (
    ProtocolChanges,
    apply_protocol,
    element_with_relations,
    elements_of_category,
)
from apps.integration.services.cleaning_schedules import sync_plan_schedules
from apps.integration.services.traccia_client import TracciaClient, TracciaClientError


def _sync_after_change(plan: CleaningPlan) -> dict:
    """Keep Traccia in step with a saved plan; a Traccia outage must not block saving the plan."""
    try:
        return sync_plan_schedules(plan).as_dict()
    except TracciaClientError as exc:
        return {"created": 0, "cancelled": 0, "errors": [{"detail": exc.payload}]}


def _wants_preview(request) -> bool:
    return str(request.query_params.get("dry_run", "")).lower() in {"1", "true", "yes"}


def _sync_protocol_changes(changes: ProtocolChanges) -> dict:
    """After the transaction: bring Traccia in step with every plan the protocol touched."""
    summary = changes.as_dict()
    errors = 0
    for plan in changes.plans:
        fresh = CleaningPlan.objects.select_related(
            "element", "element__category", "element__procedure", "procedure", "site"
        ).filter(pk=plan.pk).first()
        if fresh:
            errors += len(_sync_after_change(fresh).get("errors") or [])
    summary["schedule_errors"] = errors
    return summary


def _retire_plans(plans) -> None:
    """Switch plans off, cancel their future tasks in Traccia, then delete them."""
    for plan in plans:
        plan.is_active = False
        _sync_after_change(plan)
        plan.delete()


PRODUCT_DETAIL_FIELDS = ("dilution", "contact_time", "technical_sheet_url", "safety_sheet_url")


class CleaningProductHabitSerializer(serializers.Serializer):
    usage = serializers.CharField(max_length=160)
    # An empty product removes the site's product for that usage.
    product = serializers.CharField(max_length=200, allow_blank=True)
    dilution = serializers.CharField(max_length=120, allow_blank=True, required=False)
    contact_time = serializers.CharField(max_length=80, allow_blank=True, required=False)
    technical_sheet_url = serializers.URLField(max_length=500, allow_blank=True, required=False)
    safety_sheet_url = serializers.URLField(max_length=500, allow_blank=True, required=False)

    def validate_usage(self, value):
        return value.lower()

    def _web_link(self, value):
        # Only web links: they are shown as links in the page and in the printed plan.
        if value and urlsplit(value).scheme not in ("http", "https"):
            raise serializers.ValidationError("Only http(s) links are accepted.")
        return value

    def validate_technical_sheet_url(self, value):
        return self._web_link(value)

    def validate_safety_sheet_url(self, value):
        return self._web_link(value)


class CleaningProductHabitView(APIView):
    """The site's cleaning products, by usage. GET answers {usage: product}; ?detail=1 the full rows."""

    def get(self, request, site_id):
        site = get_tenant_site(request, pk=site_id)
        rows = CleaningProductHabit.objects.filter(site=site).order_by("usage")
        if request.query_params.get("detail") in ("1", "true"):
            return Response(list(rows.values("usage", "product", *PRODUCT_DETAIL_FIELDS)))
        return Response(dict(rows.values_list("usage", "product")))

    def patch(self, request, site_id):
        site = get_tenant_site(request, pk=site_id)
        serializer = CleaningProductHabitSerializer(data=request.data, many=True, max_length=100)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            for entry in sorted(serializer.validated_data, key=lambda row: row["usage"]):
                product = entry["product"].strip()
                if not product:
                    CleaningProductHabit.objects.filter(site=site, usage=entry["usage"]).delete()
                    continue
                defaults = {"product": product}
                defaults.update({field: entry[field].strip() for field in PRODUCT_DETAIL_FIELDS if field in entry})
                CleaningProductHabit.objects.update_or_create(site=site, usage=entry["usage"], defaults=defaults)
        return self.get(request, site_id)


class CleaningCategoryListCreateView(APIView):
    def get(self, request):
        categories = CleaningCategory.objects.prefetch_related("routines").filter(
            organization_id=organization_id_for(request)
        ).order_by("name")
        serializer = CleaningCategorySerializer(categories, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CleaningCategorySerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        category = serializer.save(organization_id=organization_id_for(request))
        return Response(CleaningCategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CleaningCategoryDetailView(APIView):
    def patch(self, request, category_id):
        category = get_object_or_404(
            CleaningCategory,
            pk=category_id,
            organization_id=organization_id_for(request),
        )
        serializer = CleaningCategorySerializer(category, data=request.data or {}, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            category = serializer.save()
            changes = apply_protocol(elements_of_category(category))
        return Response(
            {**CleaningCategorySerializer(category).data, "protocol": _sync_protocol_changes(changes)},
            status=status.HTTP_200_OK,
        )

    def delete(self, request, category_id):
        category = get_object_or_404(
            CleaningCategory,
            pk=category_id,
            organization_id=organization_id_for(request),
        )
        plans = list(
            CleaningPlan.objects.select_related("element", "site").filter(routine__category=category)
        )
        if _wants_preview(request):
            return Response(
                {"preview": {"disabled": len(plans), "elements": len({plan.element_id for plan in plans})}},
                status=status.HTTP_200_OK,
            )
        _retire_plans(plans)
        category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CleaningProcedureListCreateView(APIView):
    def get(self, request):
        qs = CleaningProcedure.objects.filter(
            organization_id=organization_id_for(request)
        ).order_by("name")
        category = (request.query_params.get("category") or "").strip()
        if category:
            qs = qs.filter(category_id=category)
        serializer = CleaningProcedureSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CleaningProcedureSerializer(data=request.data or {}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data.get("category")
        if category and category.organization_id != organization_id_for(request):
            return Response({"detail": "category not found."}, status=status.HTTP_404_NOT_FOUND)
        procedure = serializer.save(organization_id=organization_id_for(request))
        return Response(CleaningProcedureSerializer(procedure).data, status=status.HTTP_201_CREATED)


class CleaningProcedureDetailView(APIView):
    def patch(self, request, procedure_id):
        procedure = get_object_or_404(
            CleaningProcedure,
            pk=procedure_id,
            organization_id=organization_id_for(request),
        )
        serializer = CleaningProcedureSerializer(
            procedure, data=request.data or {}, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        procedure = serializer.save()
        return Response(CleaningProcedureSerializer(procedure).data, status=status.HTTP_200_OK)

    def delete(self, request, procedure_id):
        procedure = get_object_or_404(
            CleaningProcedure,
            pk=procedure_id,
            organization_id=organization_id_for(request),
        )
        procedure.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CleaningRoutineListCreateView(APIView):
    """Lines of a category's protocol. ?dry_run=1 answers what would change, without saving."""

    def get(self, request):
        qs = CleaningRoutine.objects.filter(category__organization_id=organization_id_for(request))
        category_id = (request.query_params.get("category") or "").strip()
        if category_id:
            qs = qs.filter(category_id=category_id)
        return Response(CleaningRoutineSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CleaningRoutineSerializer(data=request.data or {}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return _save_routine(request, serializer, status.HTTP_201_CREATED)


class CleaningRoutineDetailView(APIView):
    def _get(self, request, routine_id):
        return get_object_or_404(
            CleaningRoutine.objects.select_related("category"),
            pk=routine_id,
            category__organization_id=organization_id_for(request),
        )

    def patch(self, request, routine_id):
        routine = self._get(request, routine_id)
        serializer = CleaningRoutineSerializer(routine, data=request.data or {}, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        return _save_routine(request, serializer, status.HTTP_200_OK)

    def delete(self, request, routine_id):
        routine = self._get(request, routine_id)
        plans = list(routine.plans.select_related("element", "site"))
        if _wants_preview(request):
            return Response(
                {"preview": {"disabled": len(plans), "elements": len({plan.element_id for plan in plans})}},
                status=status.HTTP_200_OK,
            )
        _retire_plans(plans)
        routine.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _save_routine(request, serializer, success_status):
    preview = _wants_preview(request)
    with transaction.atomic():
        routine = serializer.save()
        changes = apply_protocol(elements_of_category(routine.category))
        if preview:
            summary = changes.as_dict()
            transaction.set_rollback(True)
            return Response({"preview": summary}, status=status.HTTP_200_OK)
        data = CleaningRoutineSerializer(routine).data
    return Response({**data, "protocol": _sync_protocol_changes(changes)}, status=success_status)


class CleaningElementListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        qs = CleaningElement.objects.select_related("category", "procedure").prefetch_related("areas").filter(
            site__organization_id=organization_id_for(request)
        ).order_by("name")
        if site_id:
            qs = qs.filter(site_id=site_id)
        serializer = CleaningElementSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CleaningElementSerializer(data=request.data or {}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            element = serializer.save()
            changes = apply_protocol([element_with_relations(element)])
        return Response(
            {**CleaningElementSerializer(element).data, "protocol": _sync_protocol_changes(changes)},
            status=status.HTTP_201_CREATED,
        )


class CleaningElementDetailView(APIView):
    def patch(self, request, element_id):
        element = get_object_or_404(
            CleaningElement,
            pk=element_id,
            site__organization_id=organization_id_for(request),
        )
        serializer = CleaningElementSerializer(
            element, data=request.data or {}, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            element = serializer.save()
            changes = apply_protocol([element_with_relations(element)])
        return Response(
            {**CleaningElementSerializer(element).data, "protocol": _sync_protocol_changes(changes)},
            status=status.HTTP_200_OK,
        )

    def delete(self, request, element_id):
        element = get_object_or_404(
            CleaningElement,
            pk=element_id,
            site__organization_id=organization_id_for(request),
        )
        # Its plans go with it: cancel their future tasks in Traccia first, as a plan delete does.
        for plan in element.plans.select_related("element", "site").filter(is_active=True):
            plan.is_active = False
            _sync_after_change(plan)
        element.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CleaningPlanListCreateView(APIView):
    def get(self, request):
        site_id = (request.query_params.get("site") or "").strip()
        qs = CleaningPlan.objects.select_related("element").filter(
            site__organization_id=organization_id_for(request)
        ).order_by("-created_at")
        if site_id:
            qs = qs.filter(site_id=site_id)
        serializer = CleaningPlanSerializer(qs, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = CleaningPlanSerializer(data=request.data or {}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        plan = serializer.save()
        return Response(
            {**CleaningPlanSerializer(plan).data, "schedules": _sync_after_change(plan)},
            status=status.HTTP_201_CREATED,
        )


class CleaningPlanDetailView(APIView):
    def patch(self, request, plan_id):
        plan = get_object_or_404(
            CleaningPlan,
            pk=plan_id,
            site__organization_id=organization_id_for(request),
        )
        serializer = CleaningPlanSerializer(
            plan, data=request.data or {}, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        extra = {}
        if plan.routine_id:
            data = serializer.validated_data
            metadata = dict(plan.metadata or {})
            if "is_active" in data:
                # Switched off by the person: an exception the protocol keeps; switched on: back to the protocol.
                if data["is_active"]:
                    metadata.pop("inactive_reason", None)
                else:
                    metadata["inactive_reason"] = "exception"
            extra["metadata"] = metadata
            if "due_time" in data:
                extra["time_overridden"] = data["due_time"] != plan.routine.due_time
        plan = serializer.save(**extra)
        return Response({**CleaningPlanSerializer(plan).data, "schedules": _sync_after_change(plan)}, status=status.HTTP_200_OK)

    def delete(self, request, plan_id):
        plan = get_object_or_404(
            CleaningPlan.objects.select_related("element", "site"),
            pk=plan_id,
            site__organization_id=organization_id_for(request),
        )
        if plan.routine_id:
            return Response(
                {"detail": "This plan comes from its category protocol: switch it off instead of deleting it."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        plan.is_active = False  # cancel its future tasks in Traccia before it disappears
        _sync_after_change(plan)
        plan.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CleaningPlanGenerateView(APIView):
    def post(self, request):
        serializer = CleaningPlanGenerateSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        plan = get_object_or_404(
            CleaningPlan.objects.select_related("element", "element__category", "element__procedure", "site"),
            pk=serializer.validated_data["plan_id"],
            site__organization_id=organization_id_for(request),
        )
        if plan.cadence == CleaningCadence.AFTER_USE:
            return Response({"created": 0, "detail": "after_use cadence does not generate schedules."}, status=status.HTTP_200_OK)
        try:
            result = sync_plan_schedules(plan, horizon_days=serializer.validated_data["horizon_days"])
        except TracciaClientError as exc:
            return Response({"created": 0, "errors": [{"detail": exc.payload}]}, status=exc.status_code)
        return Response(result.as_dict(), status=status.HTTP_201_CREATED if result.created else status.HTTP_200_OK)


OFFICE_VALIDATION_LOOKBACK_DAYS = 90


class CleaningBatchCompleteView(APIView):
    """Mark planned cleaning tasks of one zone as done from the office.

    The register must show this was not confirmed on site: every task keeps, in its Traccia
    metadata, who validated it from CookOps, when, and why. Only planned cleaning tasks of the
    given site are accepted, and all of them must belong to the same zone.
    """

    def post(self, request):
        serializer = CleaningBatchCompleteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        site = get_tenant_site(request, pk=data["site"])
        client = TracciaClient(organization_id_for(request))
        since = (timezone.localdate() - timedelta(days=OFFICE_VALIDATION_LOOKBACK_DAYS)).isoformat()
        try:
            _, payload = client.request_json(
                "GET",
                "/api/v1/haccp/schedules/",
                params={"site": str(site.id), "task_type": "cleaning", "from": since},
            )
        except TracciaClientError as exc:
            return Response({"completed": 0, "errors": [{"detail": exc.payload}]}, status=exc.status_code)
        rows = payload if isinstance(payload, list) else (payload or {}).get("results", [])
        by_id = {str(row.get("id")): row for row in rows or [] if isinstance(row, dict)}

        requested = list(dict.fromkeys(str(item) for item in data["schedule_ids"]))
        unknown = [schedule_id for schedule_id in requested if schedule_id not in by_id]
        if unknown:
            return Response(
                {"detail": "Some tasks are not cleaning tasks of this site.", "schedule_ids": unknown},
                status=status.HTTP_400_BAD_REQUEST,
            )
        not_planned = [schedule_id for schedule_id in requested if by_id[schedule_id].get("status") != "planned"]
        if not_planned:
            return Response(
                {"detail": "Only planned tasks can be validated.", "schedule_ids": not_planned},
                status=status.HTTP_400_BAD_REQUEST,
            )
        zones = {str(by_id[schedule_id].get("sector") or by_id[schedule_id].get("area") or "") for schedule_id in requested}
        if len(zones) > 1:
            return Response({"detail": "Validate one zone at a time."}, status=status.HTTP_400_BAD_REQUEST)

        principal = request.user
        stamp = {
            "source": "cookops_office",
            "validated_by": data["validated_by"],
            "note": data["note"],
            "validated_at": timezone.now().isoformat(),
            "cookops_user_id": str(principal.id) if getattr(principal, "id", None) else None,
            "cookops_session": getattr(principal, "kind", ""),
        }
        completed = 0
        errors = []
        for schedule_id in requested:
            metadata = {**(by_id[schedule_id].get("metadata") or {}), "office_validation": stamp}
            try:
                code, body = client.request_json(
                    "PATCH",
                    f"/api/v1/haccp/schedules/{schedule_id}/",
                    data={"status": "done", "metadata": metadata},
                )
                if code >= 400:
                    errors.append({"schedule_id": schedule_id, "detail": body})
                else:
                    completed += 1
            except TracciaClientError as exc:
                errors.append({"schedule_id": schedule_id, "detail": exc.payload})
        return Response({"completed": completed, "errors": errors}, status=status.HTTP_200_OK)
