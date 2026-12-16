from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import ADMIN_ROLES
from apps.core.api.tenancy import organization_id_for
from apps.integration.api.v1.serializers import InvoiceConnectorSerializer
from apps.integration.models import ConnectorKind, InvoiceConnector
from apps.integration.services.invoice_connectors import ConnectorBusy, assign_new_inbound_address, run_connector

# A button press must answer within the web server timeout: few messages, and no AI reading
# (plain PDFs are read by the automatic run or with "Estrai" in Acquisti).
MANUAL_RUN_LIMIT = 15


def _tenant_connectors(request):
    return InvoiceConnector.objects.select_related("site").filter(site__organization_id=organization_id_for(request))


class InvoiceConnectorListCreateView(APIView):
    # Mailbox settings and dedicated addresses: owners and admins. Managers may run a connector.
    write_roles = ADMIN_ROLES

    def get(self, request):
        return Response(InvoiceConnectorSerializer(_tenant_connectors(request), many=True).data)

    def post(self, request):
        serializer = InvoiceConnectorSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        connector = serializer.save()
        return Response(InvoiceConnectorSerializer(connector).data, status=status.HTTP_201_CREATED)


class InvoiceConnectorDetailView(APIView):
    write_roles = ADMIN_ROLES

    def get(self, request, connector_id):
        connector = get_object_or_404(_tenant_connectors(request), id=connector_id)
        return Response(InvoiceConnectorSerializer(connector).data)

    def patch(self, request, connector_id):
        connector = get_object_or_404(_tenant_connectors(request), id=connector_id)
        serializer = InvoiceConnectorSerializer(connector, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        connector = serializer.save()
        return Response(InvoiceConnectorSerializer(connector).data)

    def delete(self, request, connector_id):
        # Documents already brought in stay in Acquisti.
        connector = get_object_or_404(_tenant_connectors(request), id=connector_id)
        connector.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class InvoiceConnectorRunView(APIView):
    def post(self, request, connector_id):
        connector = get_object_or_404(_tenant_connectors(request), id=connector_id)
        if not connector.enabled:
            return Response({"detail": "Connettore disattivato."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            run_connector(connector, limit=MANUAL_RUN_LIMIT, allow_ai=False)
        except ConnectorBusy as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        connector.refresh_from_db()
        return Response(InvoiceConnectorSerializer(connector).data)


class InvoiceConnectorRegenerateAddressView(APIView):
    write_roles = ADMIN_ROLES

    """New random address for a dedicated-address source: whoever knows the old one is cut off."""

    def post(self, request, connector_id):
        connector = get_object_or_404(_tenant_connectors(request), id=connector_id)
        if connector.kind != ConnectorKind.INBOUND_EMAIL:
            return Response({"detail": "Solo le fonti con indirizzo dedicato hanno un indirizzo."}, status=status.HTTP_400_BAD_REQUEST)
        assign_new_inbound_address(connector)
        connector.refresh_from_db()
        return Response(InvoiceConnectorSerializer(connector).data)

