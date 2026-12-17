import json
from urllib import parse as urllib_parse

from rest_framework.exceptions import APIException
from rest_framework import status
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from .models import Site
from .views import SITE_READ_ROLES, SITE_WRITE_ROLES, _ensure_site_role


class CookOpsProxyError(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "CookOps inventory service is unavailable."
    default_code = "cookops_proxy_error"

    def __init__(self, detail: str, *, status_code: int | None = None):
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail)


def _cookops_request_json(method: str, path: str, *, query: dict[str, str] | None = None, payload: dict | None = None, authorization: str = ""):
    """Call the CookOps inventory API inside this process (the kitchen app is part of CookOps).

    `authorization` is the internal CookOps session of the organization (see _request_authorization): the
    kitchen view has already checked the person's site role (operators count stock on the phone, which the
    CookOps web roles alone would refuse).
    """
    from django.test.client import RequestFactory
    from django.urls import Resolver404, resolve

    clean_path = path if path.startswith("/") else f"/{path}"
    filtered = {key: value for key, value in (query or {}).items() if str(value or "").strip() != ""}
    url = f"{clean_path}?{urllib_parse.urlencode(filtered)}" if filtered else clean_path
    body = json.dumps(payload) if payload is not None else ""
    req = RequestFactory().generic(
        method.upper(), url, data=body, content_type="application/json",
        HTTP_AUTHORIZATION=authorization, HTTP_ACCEPT="application/json",
    )
    try:
        match = resolve(clean_path)
    except Resolver404:
        return status.HTTP_404_NOT_FOUND, {"detail": "Not found."}
    response = match.func(req, *match.args, **match.kwargs)
    if hasattr(response, "render"):
        response.render()
    data = getattr(response, "data", None)
    if data is None:
        raw = (getattr(response, "content", b"") or b"").decode("utf-8")
        try:
            data = json.loads(raw) if raw else {}
        except json.JSONDecodeError as exc:
            raise CookOpsProxyError("CookOps returned invalid JSON.", status_code=status.HTTP_502_BAD_GATEWAY) from exc
    return response.status_code, data


def _resolve_site_for_request(request, site_code: str, *, write: bool) -> tuple[Site | None, Response | None]:
    if not site_code:
        return None, Response({"detail": "site_code is required."}, status=status.HTTP_400_BAD_REQUEST)
    from . import access

    site = Site.objects.filter(organization_id=access.organization_id(request), code=site_code, is_active=True).first()
    if not site:
        return None, Response({"detail": "Unknown site_code."}, status=status.HTTP_400_BAD_REQUEST)
    auth_error = _ensure_site_role(request, site, SITE_WRITE_ROLES if write else SITE_READ_ROLES)
    if auth_error:
        return None, auth_error
    return site, None


def _request_authorization(request) -> str:
    """Internal CookOps session of the request's organization (owner rights, checked here by site role)."""
    from apps.core.api.tokens import issue_access_token

    from . import access

    organization_id = access.organization_id(request)
    if not organization_id:
        return ""
    return f"Bearer {issue_access_token(organization_id=organization_id, role='owner', kind='internal')}"


def _resolve_cookops_site_id(site_code: str, authorization: str = "") -> tuple[str | None, Response | None]:
    code, payload = _cookops_request_json("GET", "/api/v1/sites/", authorization=authorization)
    if code >= 400:
        return None, Response(payload, status=code)
    if not isinstance(payload, list):
        return None, Response({"detail": "Invalid CookOps sites payload."}, status=status.HTTP_502_BAD_GATEWAY)
    for row in payload:
        if not isinstance(row, dict):
            return None, Response({"detail": "Invalid CookOps sites payload."}, status=status.HTTP_502_BAD_GATEWAY)
        if str(row.get("code") or "").strip().upper() == site_code.strip().upper():
            return str(row.get("id") or ""), None
    return None, Response({"detail": f"CookOps site not found for site_code {site_code}."}, status=status.HTTP_404_NOT_FOUND)


class InventorySupplierListView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        code, payload = _cookops_request_json("GET", "/api/v1/suppliers/", authorization=_request_authorization(request))
        return Response(payload, status=code)


class InventorySectorListView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        authorization = _request_authorization(request)
        cookops_site_id, site_error = _resolve_cookops_site_id(site_code, authorization)
        if site_error:
            return site_error
        code, payload = _cookops_request_json("GET", "/api/v1/inventory/sectors/", query={"site": cookops_site_id}, authorization=authorization)
        return Response(payload, status=code)


class InventoryStockPointListView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        authorization = _request_authorization(request)
        cookops_site_id, site_error = _resolve_cookops_site_id(site_code, authorization)
        if site_error:
            return site_error
        code, payload = _cookops_request_json(
            "GET",
            "/api/v1/inventory/stock-points/",
            query={
                "site": cookops_site_id,
                "sector": request.query_params.get("sector_id", "").strip(),
            },
            authorization=authorization,
        )
        return Response(payload, status=code)


class InventoryProductListView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        authorization = _request_authorization(request)
        cookops_site_id, site_error = _resolve_cookops_site_id(site_code, authorization)
        if site_error:
            return site_error
        code, payload = _cookops_request_json(
            "GET",
            "/api/v1/inventory/products/",
            query={
                "site": cookops_site_id,
                "q": request.query_params.get("q", "").strip(),
                "category": request.query_params.get("category", "").strip(),
                "supplier": request.query_params.get("supplier_id", "").strip(),
            },
            authorization=authorization,
        )
        return Response(payload, status=code)


class InventorySessionListCreateView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        authorization = _request_authorization(request)
        cookops_site_id, site_error = _resolve_cookops_site_id(site_code, authorization)
        if site_error:
            return site_error
        code, payload = _cookops_request_json("GET", "/api/v1/inventory/sessions/", query={"site": cookops_site_id}, authorization=authorization)
        return Response(payload, status=code)

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        site_code = str(payload.get("site_code") or "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=True)
        if error:
            return error
        authorization = _request_authorization(request)
        cookops_site_id, site_error = _resolve_cookops_site_id(site_code, authorization)
        if site_error:
            return site_error
        code, body = _cookops_request_json(
            "POST",
            "/api/v1/inventory/sessions/",
            payload={
                "site": cookops_site_id,
                "sector": payload.get("sector_id") or None,
                "label": payload.get("label") or None,
                "count_scope": payload.get("count_scope") or "sector",
                "source_app": "traccia_mobile",
            },
            authorization=authorization,
        )
        return Response(body, status=code)


class InventorySessionDetailView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request, session_id):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        code, payload = _cookops_request_json("GET", f"/api/v1/inventory/sessions/{session_id}/", authorization=_request_authorization(request))
        return Response(payload, status=code)


class InventorySessionLinesBulkUpsertView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):
        payload = request.data if isinstance(request.data, dict) else {}
        site_code = str(payload.get("site_code") or "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=True)
        if error:
            return error
        lines = payload.get("lines") if isinstance(payload.get("lines"), list) else []
        code, body = _cookops_request_json(
            "POST",
            f"/api/v1/inventory/sessions/{session_id}/lines/bulk-upsert/",
            payload={"lines": lines},
            authorization=_request_authorization(request),
        )
        return Response(body, status=code)


class InventorySessionCloseView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def post(self, request, session_id):
        payload = request.data if isinstance(request.data, dict) else {}
        site_code = str(payload.get("site_code") or "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=True)
        if error:
            return error
        code, body = _cookops_request_json("POST", f"/api/v1/inventory/sessions/{session_id}/close/", payload={}, authorization=_request_authorization(request))
        return Response(body, status=code)


class InventorySessionSuggestionsView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def get(self, request, session_id):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=False)
        if error:
            return error
        code, payload = _cookops_request_json(
            "GET", f"/api/v1/inventory/sessions/{session_id}/suggestions/", authorization=_request_authorization(request)
        )
        return Response(payload, status=code)


class InventorySessionLineDetailView(APIView):
    # Kitchen app: site roles are checked in the view (operators count on the phone).
    permission_classes = [IsAuthenticated]

    def delete(self, request, session_id, line_id):
        site_code = request.query_params.get("site_code", "").strip()
        _, error = _resolve_site_for_request(request, site_code, write=True)
        if error:
            return error
        code, payload = _cookops_request_json(
            "DELETE", f"/api/v1/inventory/sessions/{session_id}/lines/{line_id}/", authorization=_request_authorization(request)
        )
        if code == status.HTTP_204_NO_CONTENT:
            return Response(status=code)
        return Response(payload, status=code)
