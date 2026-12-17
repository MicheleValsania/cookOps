"""Shared kitchen phone: pairing (owners, admins, managers), people list and PIN identification (the phone)."""

from __future__ import annotations

import time
import uuid

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import WRITE_ROLES
from apps.core.api.tokens import issue_access_token
from apps.core.models import KitchenDevice, Site
from apps.core.services import kitchen, team


def _error(code: str, http_status: int) -> Response:
    return Response({"code": code}, status=http_status)


class IsKitchenDevice(BasePermission):
    """Only the paired phone itself (device token) lists the people and checks PINs."""

    message = "Only a paired kitchen phone can do this."

    def has_permission(self, request, view):
        return bool(request.auth) and getattr(request.user, "kind", "") == "kitchen_device"


class CanManageKitchenPhones(BasePermission):
    """A person signed in with their own account (or the shared historic access), with a working role."""

    message = "Your role does not allow this action."

    def has_permission(self, request, view):
        if not request.auth:
            return False
        principal = request.user
        return getattr(principal, "kind", "") in {"personal", "legacy"} and getattr(principal, "role", "") in WRITE_ROLES


def _serialize_device(device) -> dict:
    return {
        "id": str(device.id),
        "label": device.label,
        "site_id": str(device.site_id) if device.site_id else None,
        "site_name": device.site.name if device.site_id else None,
        "created_by": team.person_name(device.created_by) if device.created_by else None,
        "created_at": device.created_at,
        "last_used_at": device.last_used_at,
    }


class KitchenDeviceListView(APIView):
    permission_classes = [CanManageKitchenPhones]

    def get(self, request):
        devices = KitchenDevice.objects.select_related("site", "created_by").filter(
            organization=request.user.organization, revoked_at__isnull=True
        )
        return Response({"results": [_serialize_device(item) for item in devices]})

    def post(self, request):
        """Pair the phone making the request: it gets the device token and drops the personal session."""
        payload = request.data or {}
        site = None
        site_code = str(payload.get("site_code") or "").strip()
        if site_code:
            site = Site.objects.filter(organization=request.user.organization, code=site_code, is_active=True).first()
            if not site:
                return _error("unknown_site", status.HTTP_400_BAD_REQUEST)
        label = " ".join(str(payload.get("label") or "").split())[:100] or (site.name if site else "Cuisine")
        device, token = kitchen.pair_device(
            organization=request.user.organization, site=site, label=label, created_by=request.user.user
        )
        return Response({"device": _serialize_device(device), "token": token}, status=status.HTTP_201_CREATED)


class KitchenDeviceDetailView(APIView):
    permission_classes = [CanManageKitchenPhones]

    def delete(self, request, device_id):
        device = get_object_or_404(KitchenDevice, pk=device_id, organization=request.user.organization)
        if device.revoked_at is None:
            device.revoked_at = timezone.now()
            device.save(update_fields=["revoked_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)


class KitchenPeopleView(APIView):
    permission_classes = [IsKitchenDevice]

    def get(self, request):
        people = kitchen.people_with_pin(request.user.organization)
        return Response(
            {
                "device": _serialize_device(request.user.device),
                "people": [
                    {"id": str(item.id), "first_name": item.user.first_name, "last_name": item.user.last_name}
                    for item in people
                ],
            }
        )


class KitchenIdentifyView(APIView):
    permission_classes = [IsKitchenDevice]

    def post(self, request):
        payload = request.data or {}
        try:
            member_id = uuid.UUID(str(payload.get("member_id") or ""))
        except ValueError:
            return _error("pin_invalid", status.HTTP_400_BAD_REQUEST)
        device = request.user.device
        try:
            membership = kitchen.identify(device, member_id, str(payload.get("pin") or ""))
        except kitchen.PinRefused as refused:
            code = status.HTTP_429_TOO_MANY_REQUESTS if refused.code == "pin_locked" else status.HTTP_400_BAD_REQUEST
            return _error(refused.code, code)
        until = int(time.time()) + kitchen.PERSON_SESSION_SECONDS
        token = issue_access_token(
            organization_id=device.organization_id,
            user_id=membership.user_id,
            role=kitchen.kitchen_role(membership.role),
            kind="kitchen",
            extra={"until": until, "device_id": str(device.id)},
        )
        user = membership.user
        return Response(
            {
                "token": token,
                "expires_in": kitchen.PERSON_SESSION_SECONDS,
                "person": {"id": str(membership.id), "first_name": user.first_name, "last_name": user.last_name},
            }
        )
