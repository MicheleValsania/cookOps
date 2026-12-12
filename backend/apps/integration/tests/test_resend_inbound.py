"""Dedicated invoice addresses received by Resend: Svix signature, recipient lookup, message download."""

import base64
import json
import shutil
import tempfile
import time
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.core.models import Site
from apps.integration.connectors import resend_inbound
from apps.integration.models import IntegrationDocument, InvoiceConnector
from apps.integration.tests.test_einvoice_import import CII_INVOICE, facturx_pdf
from apps.integration.tests.test_invoice_connectors import _mail

KEY = b"k" * 24
SECRET = "whsec_" + base64.b64encode(KEY).decode()
OTHER_SECRET = "whsec_" + base64.b64encode(b"o" * 24).decode()
DOMAIN = "facture.chefside.test"
URL = "/api/v1/integration/inbound-email/resend/"
FETCH = "apps.integration.connectors.resend_inbound.fetch_raw_message"


def event(to, email_id="em_123", received_for=None, kind="email.received"):
    data = {"email_id": email_id, "from": "Metro <factures@metro.fr>", "to": to, "subject": "Facture"}
    if received_for is not None:
        data["received_for"] = received_for
    return json.dumps({"type": kind, "created_at": "2026-12-12T13:00:00Z", "data": data}).encode()


@override_settings(
    COOKOPS_INBOUND_EMAIL_DOMAIN=DOMAIN, COOKOPS_RESEND_WEBHOOK_SECRETS=SECRET, COOKOPS_RESEND_API_KEY="re_test"
)
class ResendInboundWebhookTests(TestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp(prefix="resend-tests-")
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-RS")
        self.connector = InvoiceConnector.objects.create(
            site=self.site,
            kind="inbound_email",
            name="Indirizzo fatture",
            config={"allowed_senders": ["metro.fr", "tournels.com"]},
            inbound_local_part="tournels-abcdefghjk",
        )
        self.address = f"tournels-abcdefghjk@{DOMAIN}"
        self.message = _mail("factures@metro.fr", "Facture", [("FAC-1022.pdf", "application/pdf", facturx_pdf(CII_INVOICE))])

    def post(self, body, *, key=KEY, timestamp=None, msg_id="msg_1", signature=None):
        timestamp = str(int(time.time())) if timestamp is None else timestamp
        if signature is None:
            signature = f"v1,{resend_inbound.sign(key, msg_id, timestamp, body)}"
        return self.client.generic(
            "POST", URL, data=body, content_type="application/json",
            HTTP_SVIX_ID=msg_id, HTTP_SVIX_TIMESTAMP=timestamp, HTTP_SVIX_SIGNATURE=signature,
        )

    def test_received_email_is_downloaded_and_processed_like_the_worker_path(self):
        with patch(FETCH, return_value=self.message) as fetch:
            response = self.post(event([self.address]))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {"created": 1, "duplicates": 0, "skipped": False})
        fetch.assert_called_once_with("em_123")
        document = IntegrationDocument.objects.get(site=self.site)
        self.assertEqual(document.metadata["connector_id"], str(self.connector.id))
        # At-least-once delivery: the same event again is recognised as a duplicate.
        with patch(FETCH, return_value=self.message):
            again = self.post(event([self.address]), msg_id="msg_2")
        self.assertEqual(again.json()["duplicates"], 1)
        self.assertEqual(IntegrationDocument.objects.count(), 1)

    def test_forwarded_message_found_by_envelope_recipient(self):
        with patch(FETCH, return_value=self.message):
            response = self.post(event(["facture@tournels.com"], received_for=[self.address]))
        self.assertEqual(response.json()["created"], 1)

    def test_display_name_and_case_in_addresses(self):
        with patch(FETCH, return_value=self.message):
            response = self.post(event([f"Fatture <{self.address.upper()}>"]))
        self.assertEqual(response.json()["created"], 1)

    def test_bad_signatures_are_refused_and_nothing_is_fetched(self):
        body = event([self.address])
        now = str(int(time.time()))
        signature_of_body = f"v1,{resend_inbound.sign(KEY, 'msg_1', now, body)}"
        with patch(FETCH) as fetch:
            self.assertEqual(self.post(body, key=b"x" * 24).status_code, 401)  # wrong secret
            self.assertEqual(self.post(body, timestamp=str(int(time.time()) - 600)).status_code, 401)  # too old
            self.assertEqual(self.post(body, signature="v1,AAAA").status_code, 401)
            self.assertEqual(self.post(body, signature="").status_code, 401)
            # Valid signature of another body: the event was changed after signing.
            changed = event([self.address], email_id="em_other")
            self.assertEqual(self.post(changed, timestamp=now, signature=signature_of_body).status_code, 401)
        fetch.assert_not_called()
        with patch(FETCH, return_value=self.message):
            self.assertEqual(self.post(body, timestamp=now, signature=signature_of_body).status_code, 200)

    def test_rotation_accepts_both_secrets(self):
        other_key = base64.b64decode(OTHER_SECRET[len("whsec_"):])
        with override_settings(COOKOPS_RESEND_WEBHOOK_SECRETS=f"{OTHER_SECRET},{SECRET}"), patch(FETCH, return_value=self.message):
            self.assertEqual(self.post(event([self.address]), key=other_key).status_code, 200)
            self.assertEqual(self.post(event([self.address]), key=KEY, msg_id="m2").status_code, 200)

    def test_other_events_and_unknown_addresses_are_ignored_without_retry(self):
        with patch(FETCH) as fetch:
            other_type = self.post(event([self.address], kind="email.delivered"))
            unknown = self.post(event([f"someone-else@{DOMAIN}", "a@other-domain.fr"]))
        self.assertEqual((other_type.status_code, other_type.json()), (200, {"ignored": "event type"}))
        self.assertEqual((unknown.status_code, unknown.json()), (200, {"ignored": "unknown address"}))
        fetch.assert_not_called()
        self.assertFalse(IntegrationDocument.objects.exists())

    def test_disabled_connector_is_unknown(self):
        self.connector.enabled = False
        self.connector.save()
        with patch(FETCH) as fetch:
            self.assertEqual(self.post(event([self.address])).json(), {"ignored": "unknown address"})
        fetch.assert_not_called()

    def test_fetch_failure_asks_resend_to_retry(self):
        with patch(FETCH, side_effect=resend_inbound.ResendError("down")):
            response = self.post(event([self.address]))
        self.assertEqual(response.status_code, 502)
        self.assertFalse(IntegrationDocument.objects.exists())

    def test_not_configured(self):
        with override_settings(COOKOPS_RESEND_API_KEY=""):
            self.assertEqual(self.post(event([self.address])).status_code, 503)
        with override_settings(COOKOPS_RESEND_WEBHOOK_SECRETS="not-a-whsec"):
            self.assertEqual(self.post(event([self.address])).status_code, 503)


@override_settings(COOKOPS_RESEND_API_KEY="re_test")
class FetchRawMessageTests(TestCase):
    def test_downloads_the_original_message_through_the_signed_link(self):
        calls = []

        def fake_get(url, headers, limit):
            calls.append((url, headers))
            if "api.resend.com" in url:
                return json.dumps({"id": "em_1", "raw": {"download_url": "https://files.resend.test/raw/em_1?sig=x"}}).encode()
            return b"MIME"

        with patch("apps.integration.connectors.resend_inbound._get", side_effect=fake_get):
            self.assertEqual(resend_inbound.fetch_raw_message("em_1"), b"MIME")
        self.assertEqual(calls[0], ("https://api.resend.com/emails/receiving/em_1", {"Authorization": "Bearer re_test", "Accept": "application/json"}))
        self.assertEqual(calls[1], ("https://files.resend.test/raw/em_1?sig=x", {}))  # no API key sent to the file host

    def test_every_request_carries_our_user_agent(self):
        sent = []

        class FakeResponse:
            def __init__(self, data):
                self.data = data

            def read(self, limit):
                return self.data

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout):
            sent.append(request)
            if "api.resend.com" in request.full_url:
                return FakeResponse(json.dumps({"raw": {"download_url": "https://files.resend.test/raw"}}).encode())
            return FakeResponse(b"MIME")

        with patch("apps.integration.connectors.resend_inbound.urlopen", side_effect=fake_urlopen):
            self.assertEqual(resend_inbound.fetch_raw_message("em_1"), b"MIME")
        self.assertEqual([r.get_header("User-agent") for r in sent], [resend_inbound.USER_AGENT] * 2)
        self.assertEqual(sent[0].get_header("Authorization"), "Bearer re_test")
        self.assertIsNone(sent[1].get_header("Authorization"))

    def test_http_errors_are_reported_with_their_status(self):
        from urllib.error import HTTPError

        error = HTTPError("https://api.resend.com/emails/receiving/em_1", 403, "Forbidden", {}, None)
        with patch("apps.integration.connectors.resend_inbound.urlopen", side_effect=error):
            with self.assertRaisesRegex(resend_inbound.ResendError, "HTTP 403"):
                resend_inbound.fetch_raw_message("em_1")

    def test_missing_or_non_https_link_is_an_error(self):
        for meta in ({"id": "em_1"}, {"raw": {"download_url": "http://insecure/raw"}}):
            with patch("apps.integration.connectors.resend_inbound._get", return_value=json.dumps(meta).encode()):
                with self.assertRaises(resend_inbound.ResendError):
                    resend_inbound.fetch_raw_message("em_1")
        with self.assertRaises(resend_inbound.ResendError):
            resend_inbound.fetch_raw_message("")
