import shutil
import tempfile
import time
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.models import Organization, Site
from apps.integration.connectors.inbound_email import sign, verify_signature
from apps.integration.models import IntegrationDocument, InvoiceConnector
from apps.integration.services.invoice_connectors import run_connector
from apps.integration.tests.test_einvoice_import import CII_INVOICE, facturx_pdf
from apps.integration.tests.test_invoice_connectors import PLAIN_PDF, _mail

SECRET = "s" * 40
OTHER_SECRET = "t" * 40
DOMAIN = "facture.chefside.test"
URL = "/api/v1/integration/inbound-email/"


@override_settings(COOKOPS_INBOUND_EMAIL_SECRETS=SECRET, COOKOPS_INBOUND_EMAIL_DOMAIN=DOMAIN)
class InboundWebhookTests(TestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp(prefix="inbound-tests-")
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-IN")
        self.connector = InvoiceConnector.objects.create(
            site=self.site,
            kind="inbound_email",
            name="Indirizzo fatture",
            config={"allowed_senders": ["metro.fr", "tournels.com"]},
            inbound_local_part="tournels-abcdefghjk",
        )
        self.recipient = f"tournels-abcdefghjk@{DOMAIN}"

    def _post(self, body: bytes, *, recipient=None, secret=SECRET, timestamp=None, signature=None):
        recipient = recipient or self.recipient
        timestamp = str(int(time.time())) if timestamp is None else timestamp
        signature = signature or sign(secret, timestamp, recipient, body)
        return self.client.generic(
            "POST",
            URL,
            data=body,
            content_type="message/rfc822",
            HTTP_X_COOKOPS_TIMESTAMP=timestamp,
            HTTP_X_COOKOPS_RECIPIENT=recipient,
            HTTP_X_COOKOPS_SIGNATURE=signature,
        )

    def test_signed_message_brings_the_invoice_and_reads_the_e_invoice(self):
        body = _mail("factures@metro.fr", "Facture", [("FAC-1022.pdf", "application/pdf", facturx_pdf(CII_INVOICE))])

        response = self._post(body)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"created": 1, "duplicates": 0, "skipped": False})
        document = IntegrationDocument.objects.get(site=self.site)
        self.assertEqual((document.source, document.status), ("email", "extracted"))
        self.assertEqual(document.metadata["source_app"], "inbound_email")
        self.assertEqual(document.metadata["connector_id"], str(self.connector.id))
        self.connector.refresh_from_db()
        self.assertEqual(self.connector.last_status, "ok")

        # Same message again (forwarded twice): recognised, not created again.
        again = self._post(body)
        self.assertEqual(again.json()["duplicates"], 1)
        self.assertEqual(IntegrationDocument.objects.count(), 1)

    def test_outlook_forward_as_attachment_is_understood(self):
        import email as email_lib
        from email import policy
        from email.message import EmailMessage

        inner = email_lib.message_from_bytes(
            _mail("factures@lerda.fr", "Facture Lerda", [("F-2026.pdf", "application/pdf", PLAIN_PDF)]),
            policy=policy.default,
        )
        outer = EmailMessage()
        outer["From"] = "facture@tournels.com"
        outer["To"] = self.recipient
        outer["Subject"] = "TR: Facture Lerda"
        outer.set_content("Voir pièce jointe")
        outer.add_attachment(inner)

        response = self._post(outer.as_bytes())

        self.assertEqual(response.json()["created"], 1)
        self.assertEqual(IntegrationDocument.objects.get(site=self.site).filename, "F-2026.pdf")

    def test_plain_pdf_waits_for_the_automatic_run_which_reads_it_with_ai(self):
        self._post(_mail("factures@metro.fr", "Scan", [("scan.pdf", "application/pdf", PLAIN_PDF)]))
        document = IntegrationDocument.objects.get(site=self.site)
        self.assertEqual(document.status, "uploaded")

        with patch("apps.integration.services.claude_extractor._run_claude_extraction") as ai:
            from apps.integration.services.claude_extractor import ClaudeExtractionResult

            ai.return_value = ClaudeExtractionResult(status="succeeded", raw_payload={}, normalized_payload={"x": 1}, confidence=90.0)
            result = run_connector(self.connector, allow_ai=True)

        self.assertEqual((ai.call_count, result["read_ai"]), (1, 1))
        document.refresh_from_db()
        self.assertEqual(document.status, "extracted")

    def test_forged_stale_or_wrong_recipient_requests_are_refused(self):
        body = _mail("factures@metro.fr", "Facture", [("a.pdf", "application/pdf", PLAIN_PDF)])
        now = str(int(time.time()))

        self.assertEqual(self._post(body, secret=OTHER_SECRET).status_code, 401)
        self.assertEqual(self._post(body, timestamp=str(int(time.time()) - 3600)).status_code, 401)
        # Signature made for another address cannot be replayed on this one.
        signed_for_other = sign(SECRET, now, f"altro@{DOMAIN}", body)
        self.assertEqual(self._post(body, timestamp=now, signature=signed_for_other).status_code, 401)
        # Body changed after signing.
        good = sign(SECRET, now, self.recipient, body)
        self.assertEqual(self._post(body + b"x", timestamp=now, signature=good).status_code, 401)
        self.assertEqual(IntegrationDocument.objects.count(), 0)

    def test_unknown_or_disabled_address_answers_404(self):
        body = _mail("factures@metro.fr", "Facture", [("a.pdf", "application/pdf", PLAIN_PDF)])
        self.assertEqual(self._post(body, recipient=f"nessuno-xxxx@{DOMAIN}").status_code, 404)
        InvoiceConnector.objects.filter(pk=self.connector.pk).update(enabled=False)
        self.assertEqual(self._post(body).status_code, 404)

    def test_sender_not_allowed_is_accepted_but_nothing_created(self):
        response = self._post(_mail("promo@example.com", "Promo", [("p.pdf", "application/pdf", PLAIN_PDF)]))

        self.assertEqual(response.json(), {"created": 0, "duplicates": 0, "skipped": True})
        self.connector.refresh_from_db()
        self.assertEqual(self.connector.last_result["skipped_messages"][0]["reason"], "sender_not_allowed")

    def test_storage_failure_answers_error_so_the_worker_keeps_the_message(self):
        with patch(
            "apps.integration.services.invoice_connectors.create_document_from_bytes",
            side_effect=RuntimeError("Drive non disponibile"),
        ), self.assertLogs("apps.integration.api.v1.inbound_email_views", level="ERROR"):
            response = self._post(_mail("factures@metro.fr", "F", [("a.pdf", "application/pdf", PLAIN_PDF)]))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("Drive", response.content.decode())

    def test_too_large_and_unconfigured(self):
        response = self.client.generic(
            "POST", URL, data=b"x", content_type="message/rfc822", CONTENT_LENGTH=str(30 * 1024 * 1024)
        )
        self.assertEqual(response.status_code, 413)
        with override_settings(COOKOPS_INBOUND_EMAIL_SECRETS=""):
            self.assertEqual(self._post(b"x").status_code, 503)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get(URL).status_code, 405)


class SignatureRotationTests(TestCase):
    def test_previous_secret_still_accepted_during_rotation(self):
        body = b"Subject: x\r\n\r\nx"
        ts = str(int(time.time()))
        with override_settings(COOKOPS_INBOUND_EMAIL_SECRETS=f"{OTHER_SECRET},{SECRET}"):
            self.assertTrue(verify_signature(timestamp=ts, recipient="A@B.C", body=body, signature=sign(SECRET, ts, "a@b.c", body)))
        with override_settings(COOKOPS_INBOUND_EMAIL_SECRETS="corto"):
            # Secrets shorter than 32 characters are ignored: the endpoint stays closed.
            self.assertFalse(verify_signature(timestamp=ts, recipient="a@b.c", body=body, signature=sign("corto", ts, "a@b.c", body)))


@override_settings(COOKOPS_INBOUND_EMAIL_DOMAIN=DOMAIN)
class InboundConnectorApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Tournels", code="TOURNELS")

    def test_create_gives_a_random_address_without_secret_and_regenerate_changes_it(self):
        created = self.client.post(
            "/api/v1/integration/connectors/",
            {"site": str(self.site.id), "kind": "inbound_email", "name": "Fatture", "config": {"allowed_senders": "metro.fr"}},
            format="json",
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.content)
        data = created.json()
        self.assertRegex(data["inbound_address"], rf"^tournels-[a-z2-9]{{10}}@{DOMAIN}$")
        self.assertTrue(data["secret_configured"])
        self.assertEqual(data["secret_env"], "")

        regenerated = self.client.post(f"/api/v1/integration/connectors/{data['id']}/regenerate-address/", {}, format="json")
        self.assertEqual(regenerated.status_code, status.HTTP_200_OK)
        self.assertNotEqual(regenerated.json()["inbound_address"], data["inbound_address"])

    def test_other_organization_cannot_regenerate(self):
        other = Organization.objects.create(name="Altro", slug="altro-in")
        other_site = Site.objects.create(organization=other, name="Altro", code="ALTRO-IN")
        foreign = InvoiceConnector.objects.create(site=other_site, kind="inbound_email", name="X", inbound_local_part="altro-x")
        response = self.client.post(f"/api/v1/integration/connectors/{foreign.id}/regenerate-address/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
