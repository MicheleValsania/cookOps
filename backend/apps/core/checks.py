"""Configuration checks run at start-up (`manage.py check`, `migrate`): warnings in the deploy logs.

They never stop the service: they say which Railway variable is missing or inconsistent, so that a
feature that is half configured is noticed at deploy time instead of failing silently later.
"""

from __future__ import annotations

from django.conf import settings
from django.core.checks import Warning, register


def _set(name: str) -> bool:
    return bool(str(getattr(settings, name, "") or "").strip())


@register("cookops")
def cookops_configuration(app_configs=None, **kwargs):
    # Imported here: checks are registered before every app is loaded.
    from apps.integration.connectors import resend_inbound
    from apps.integration.connectors.inbound_email import inbound_secrets

    found = []
    resend_secret, resend_key = _set("COOKOPS_RESEND_WEBHOOK_SECRETS"), _set("COOKOPS_RESEND_API_KEY")
    resend_ready = resend_inbound.is_configured()
    worker_ready = bool(inbound_secrets())

    if _set("COOKOPS_INBOUND_EMAIL_DOMAIN") and not (resend_ready or worker_ready):
        found.append(Warning(
            "COOKOPS_INBOUND_EMAIL_DOMAIN is set but no way to receive the e-mails is configured.",
            hint="Set COOKOPS_RESEND_WEBHOOK_SECRETS and COOKOPS_RESEND_API_KEY (Resend), "
            "or COOKOPS_INBOUND_EMAIL_SECRETS (Cloudflare Worker).",
            id="cookops.W001",
        ))
    if resend_secret and not resend_inbound.webhook_secrets():
        found.append(Warning(
            "COOKOPS_RESEND_WEBHOOK_SECRETS holds no valid Resend signing secret.",
            hint="Copy the webhook's signing secret from Resend: it starts with whsec_.",
            id="cookops.W002",
        ))
    if resend_secret != resend_key:
        found.append(Warning(
            "Resend inbound is half configured: the webhook secret and the API key go together.",
            hint="Set both COOKOPS_RESEND_WEBHOOK_SECRETS and COOKOPS_RESEND_API_KEY, or neither.",
            id="cookops.W003",
        ))
    if (resend_ready or worker_ready) and not _set("COOKOPS_INBOUND_EMAIL_DOMAIN"):
        found.append(Warning(
            "Inbound e-mail secrets are set but COOKOPS_INBOUND_EMAIL_DOMAIN is empty: no address can be created.",
            hint="Set COOKOPS_INBOUND_EMAIL_DOMAIN, e.g. facture.chefside.fr.",
            id="cookops.W004",
        ))
    if _set("FICHES_API_BASE_URL") != _set("FICHES_API_SERVICE_TOKEN"):
        found.append(Warning(
            "Fiches is half configured: FICHES_API_BASE_URL and FICHES_API_SERVICE_TOKEN go together.",
            hint="Without both, Comande lists and price sync with Fiches do not work.",
            id="cookops.W005",
        ))
    if not settings.DEBUG and not getattr(settings, "COOKOPS_LEGACY_PASSWORDS", None):
        found.append(Warning(
            "COOKOPS_LEGACY_PASSWORDS is empty: the technical API keys are accepted as login passwords.",
            hint="Set COOKOPS_LEGACY_PASSWORDS to a password different from COOKOPS_API_KEYS.",
            id="cookops.W006",
        ))
    if not settings.DEBUG and "*" in settings.ALLOWED_HOSTS:
        found.append(Warning(
            "DJANGO_ALLOWED_HOSTS is not set: every host name is accepted.",
            hint="Set DJANGO_ALLOWED_HOSTS to the backend's host names: api.chefside.fr, the Railway domain "
            "(…up.railway.app) and healthcheck.railway.app.",
            id="cookops.W007",
        ))
    if _set("COOKOPS_EMAIL_FROM") and not resend_key:
        found.append(Warning(
            "COOKOPS_EMAIL_FROM is set but COOKOPS_RESEND_API_KEY is missing: invitations are not e-mailed.",
            hint="Set COOKOPS_RESEND_API_KEY, or leave COOKOPS_EMAIL_FROM empty to copy the links by hand.",
            id="cookops.W008",
        ))
    return found
