from __future__ import annotations

from typing import Iterable

from django.shortcuts import get_object_or_404
from rest_framework import status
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
)
from apps.integration.models import (
    CleaningCadence,
    CleaningCategory,
    CleaningElement,
    CleaningPlan,
    CleaningProcedure,
)
from apps.integration.services.cleaning_schedules import sync_plan_schedules
from apps.integration.services.traccia_client import TracciaClient, TracciaClientError


def _sync_after_change(plan: CleaningPlan) -> dict:
    """Keep Traccia in step with a saved plan; a Traccia outage must not block saving the plan."""
    try:
        return sync_plan_schedules(plan).as_dict()
    except TracciaClientError as exc:
        return {"created": 0, "cancelled": 0, "errors": [{"detail": exc.payload}]}


class CleaningCategoryListCreateView(APIView):
    def get(self, request):
        categories = CleaningCategory.objects.filter(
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
        category = serializer.save()
        return Response(CleaningCategorySerializer(category).data, status=status.HTTP_200_OK)

    def delete(self, request, category_id):
        category = get_object_or_404(
            CleaningCategory,
            pk=category_id,
            organization_id=organization_id_for(request),
        )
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
        element = serializer.save()
        return Response(CleaningElementSerializer(element).data, status=status.HTTP_201_CREATED)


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
        element = serializer.save()
        return Response(CleaningElementSerializer(element).data, status=status.HTTP_200_OK)

    def delete(self, request, element_id):
        element = get_object_or_404(
            CleaningElement,
            pk=element_id,
            site__organization_id=organization_id_for(request),
        )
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
        plan = serializer.save()
        return Response({**CleaningPlanSerializer(plan).data, "schedules": _sync_after_change(plan)}, status=status.HTTP_200_OK)

    def delete(self, request, plan_id):
        plan = get_object_or_404(
            CleaningPlan.objects.select_related("element", "site"),
            pk=plan_id,
            site__organization_id=organization_id_for(request),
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


class CleaningBatchCompleteView(APIView):
    def post(self, request):
        serializer = CleaningBatchCompleteSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        get_tenant_site(request, pk=serializer.validated_data["site"])
        schedule_ids: Iterable[str] = serializer.validated_data["schedule_ids"]
        client = TracciaClient(organization_id_for(request))
        completed = 0
        errors = []
        for schedule_id in schedule_ids:
            try:
                code, payload = client.request_json(
                    "PATCH",
                    f"/api/v1/haccp/schedules/{schedule_id}/",
                    data={"status": "done"},
                )
                if code >= 400:
                    errors.append({"schedule_id": schedule_id, "detail": payload})
                else:
                    completed += 1
            except TracciaClientError as exc:
                errors.append({"schedule_id": schedule_id, "detail": exc.payload})
        return Response({"completed": completed, "errors": errors}, status=status.HTTP_200_OK)
