"""HTTP client for the Fiches service API (``X-Service-Token``).

The Fiches service token is bound to the ChefSide tenant, so calls that write
into Fiches are allowed only for ``DEFAULT_ORGANIZATION_ID``.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.request import Request, urlopen

from django.conf import settings

DEFAULT_TIMEOUT_SECONDS = 30


def fiches_api_base_url() -> str:
    return getattr(settings, "FICHES_API_BASE_URL", "").strip().rstrip("/")


def fiches_api_url(path: str) -> str:
    return f"{fiches_api_base_url()}{path if path.startswith('/') else '/' + path}"


def fiches_service_enabled(organization_id) -> tuple[bool, str]:
    if not fiches_api_base_url():
        return False, "FICHES_API_BASE_URL non configurato."
    if not getattr(settings, "FICHES_API_SERVICE_TOKEN", "").strip():
        return False, "FICHES_API_SERVICE_TOKEN non configurato."
    if str(organization_id) != str(settings.DEFAULT_ORGANIZATION_ID):
        return False, "Integrazione Fiches disponibile solo per l'organizzazione ChefSide."
    return True, ""


def _headers(has_body: bool) -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if has_body:
        headers["Content-Type"] = "application/json"
    service_token = getattr(settings, "FICHES_API_SERVICE_TOKEN", "").strip()
    if service_token:
        headers["X-Service-Token"] = service_token
    return headers


def get_json(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Any:
    request = Request(url, headers=_headers(False))
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8") or "null")


def post_json(url: str, payload: dict[str, Any], timeout: float = DEFAULT_TIMEOUT_SECONDS) -> Any:
    request = Request(url, data=json.dumps(payload).encode("utf-8"), method="POST", headers=_headers(True))
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8") or "{}")
