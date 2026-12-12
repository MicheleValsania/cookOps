"""Start-up configuration warnings (shown in the deploy logs, never blocking)."""

import base64

from django.test import SimpleTestCase, override_settings

from apps.core.checks import cookops_configuration

WHSEC = "whsec_" + base64.b64encode(b"k" * 24).decode()
CLEAN = dict(
    COOKOPS_INBOUND_EMAIL_DOMAIN="", COOKOPS_INBOUND_EMAIL_SECRETS="", COOKOPS_RESEND_WEBHOOK_SECRETS="",
    COOKOPS_RESEND_API_KEY="", FICHES_API_BASE_URL="", FICHES_API_SERVICE_TOKEN="",
    COOKOPS_LEGACY_PASSWORDS=["pw"], DEBUG=False, ALLOWED_HOSTS=["api.chefside.fr"],
)


def ids(**overrides):
    with override_settings(**{**CLEAN, **overrides}):
        return sorted(item.id for item in cookops_configuration())


class ConfigurationChecksTests(SimpleTestCase):
    def test_clean_configuration_has_no_warning(self):
        self.assertEqual(ids(), [])
        self.assertEqual(
            ids(COOKOPS_INBOUND_EMAIL_DOMAIN="facture.chefside.fr", COOKOPS_RESEND_WEBHOOK_SECRETS=WHSEC, COOKOPS_RESEND_API_KEY="re_x"),
            [],
        )

    def test_inbound_problems(self):
        self.assertEqual(ids(COOKOPS_INBOUND_EMAIL_DOMAIN="facture.chefside.fr"), ["cookops.W001"])
        self.assertIn("cookops.W002", ids(COOKOPS_RESEND_WEBHOOK_SECRETS="not-whsec", COOKOPS_RESEND_API_KEY="re_x"))
        self.assertEqual(ids(COOKOPS_RESEND_API_KEY="re_x"), ["cookops.W003"])
        self.assertEqual(ids(COOKOPS_RESEND_WEBHOOK_SECRETS=WHSEC, COOKOPS_RESEND_API_KEY="re_x"), ["cookops.W004"])

    def test_other_settings(self):
        self.assertEqual(ids(FICHES_API_BASE_URL="https://fiches"), ["cookops.W005"])
        self.assertEqual(ids(COOKOPS_LEGACY_PASSWORDS=[]), ["cookops.W006"])
        self.assertEqual(ids(ALLOWED_HOSTS=["*"]), ["cookops.W007"])
        self.assertEqual(ids(ALLOWED_HOSTS=["*"], COOKOPS_LEGACY_PASSWORDS=[], DEBUG=True), [])
