import json
import socket
from urllib import error, parse, request

from django.conf import settings


class TracciaClientError(Exception):
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self.payload = payload
        super().__init__(str(payload))


def _json_loads(raw: bytes):
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"detail": raw.decode("utf-8", errors="replace")}


def _headers(extra_headers: dict | None = None):
    headers = {"Accept": "application/json"}
    if settings.TRACCIA_API_KEY:
        headers["X-API-Key"] = settings.TRACCIA_API_KEY
    if extra_headers:
        headers.update({k: v for k, v in extra_headers.items() if v is not None})
    return headers


def _in_process() -> bool:
    """Kitchen app merged into CookOps (apps.traccia): calls stay inside this process."""
    return bool(getattr(settings, "TRACCIA_IN_PROCESS", False))


class TracciaClient:
    def __init__(self, organization_id=None):
        self.in_process = _in_process()
        self.organization_id = str(organization_id or "").strip()
        if self.in_process:
            return
        if not settings.TRACCIA_API_BASE_URL:
            raise TracciaClientError(503, {"detail": "TRACCIA_API_BASE_URL is not configured."})
        self.base_url = settings.TRACCIA_API_BASE_URL
        self.timeout = float(settings.TRACCIA_TIMEOUT_SECONDS)

    def _headers(self, headers: dict | None = None):
        scoped_headers = dict(headers or {})
        if self.organization_id:
            scoped_headers["X-Organization-ID"] = self.organization_id
        return scoped_headers

    def _build_url(self, path: str, params: dict | None = None):
        clean_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.base_url}{clean_path}"
        if params:
            encoded = parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
            if encoded:
                url = f"{url}?{encoded}"
        return url

    def _local(self, method: str, path: str, params: dict | None, data, headers: dict | None):
        """Call the kitchen view directly, as CookOps itself (the caller has already checked the person's role).

        Same contract as the HTTP call: (status, body) for 2xx/3xx, TracciaClientError for 4xx/5xx.
        """
        from django.test.client import RequestFactory
        from django.urls import Resolver404, resolve

        from apps.core.api.tokens import issue_access_token

        scoped = self._headers(headers)
        organization_id = scoped.get("X-Organization-ID") or self.organization_id
        if not organization_id:
            raise TracciaClientError(400, {"detail": "Organization is required."})
        token = issue_access_token(organization_id=organization_id, role="owner", kind="internal")
        # Traccia paths start with /api/…; in CookOps the kitchen app lives under /api/traccia/….
        relative = path if path.startswith("/") else f"/{path}"
        relative = relative[len("/api"):] if relative.startswith("/api/") else relative
        clean_path = "/api/traccia" + relative
        query = parse.urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
        extra = {"HTTP_AUTHORIZATION": f"Bearer {token}", "HTTP_ACCEPT": "application/json"}
        if scoped.get("Idempotency-Key"):
            extra["HTTP_IDEMPOTENCY_KEY"] = scoped["Idempotency-Key"]
        body = json.dumps(data) if data is not None else ""
        req = RequestFactory().generic(
            method.upper(), f"{clean_path}?{query}" if query else clean_path, data=body, content_type="application/json", **extra
        )
        try:
            match = resolve(clean_path)
        except Resolver404 as exc:
            raise TracciaClientError(404, {"detail": "Not found."}) from exc
        response = match.func(req, *match.args, **match.kwargs)
        if hasattr(response, "render"):
            response.render()
        return response

    def request_json(self, method: str, path: str, params: dict | None = None, data=None, headers: dict | None = None):
        if self.in_process:
            response = self._local(method, path, params, data, headers)
            payload = getattr(response, "data", None)
            if payload is None:
                payload = _json_loads(getattr(response, "content", b""))
            if response.status_code >= 400:
                raise TracciaClientError(response.status_code, payload)
            return response.status_code, payload
        payload = None
        req_headers = _headers(self._headers(headers))
        if data is not None:
            payload = json.dumps(data).encode("utf-8")
            req_headers["Content-Type"] = "application/json"

        req = request.Request(
            url=self._build_url(path, params),
            method=method.upper(),
            data=payload,
            headers=req_headers,
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as resp:
                status_code = getattr(resp, "status", 200)
                body = _json_loads(resp.read())
                return status_code, body
        except error.HTTPError as exc:
            body = _json_loads(exc.read())
            raise TracciaClientError(exc.code, body) from exc
        except (error.URLError, TimeoutError, socket.timeout) as exc:
            raise TracciaClientError(502, {"detail": f"Cannot reach Traccia backend: {exc}"}) from exc

    def request_bytes(self, method: str, path: str, params: dict | None = None, headers: dict | None = None):
        if self.in_process:
            response = self._local(method, path, params, None, headers)
            if response.status_code >= 400:
                raise TracciaClientError(response.status_code, _json_loads(response.content))
            return response.status_code, dict(response.items()), response.content
        req = request.Request(
            url=self._build_url(path, params),
            method=method.upper(),
            headers=_headers(self._headers(headers)),
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as resp:
                status_code = getattr(resp, "status", 200)
                body = resp.read()
                return status_code, dict(resp.headers.items()), body
        except error.HTTPError as exc:
            body = _json_loads(exc.read())
            raise TracciaClientError(exc.code, body) from exc
        except (error.URLError, TimeoutError, socket.timeout) as exc:
            raise TracciaClientError(502, {"detail": f"Cannot reach Traccia backend: {exc}"}) from exc
