import io
import shutil
import tempfile
import zipfile
from email.message import EmailMessage
from unittest.mock import patch

from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier
from apps.core.models import Organization, Site
from apps.integration.connectors.base import ConnectorError, secret_from_env
from apps.integration.connectors.email_imap import EmailImapConnector
from apps.integration.connectors.mime import sender_allowed
from apps.integration.models import IntegrationDocument, InvoiceConnector
from apps.integration.services.invoice_connectors import run_connector
from apps.integration.tests.test_einvoice_import import CII_INVOICE, facturx_pdf

SECRET_ENV = "COOKOPS_CONNECTOR_SECRET_TEST_MAILBOX"
PLAIN_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _mail(sender: str, subject: str, attachments: list[tuple[str, str, bytes]]) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = "fatture@tournels.test"
    message["Subject"] = subject
    message["Message-ID"] = f"<{subject.replace(' ', '-')}@test>"
    message.set_content("Fattura in allegato.")
    for filename, content_type, data in attachments:
        maintype, subtype = content_type.split("/", 1)
        message.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return message.as_bytes()


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


class FakeImap:
    """Minimal IMAP server: records the commands, never changes the mailbox."""

    mailbox: dict[int, bytes] = {}
    uidvalidity = b"777"
    instances: list["FakeImap"] = []
    fail_login = False

    def __init__(self, host, port, ssl_context=None, timeout=None):
        self.host = host
        self.commands: list[tuple] = []
        FakeImap.instances.append(self)

    def login(self, user, password):
        import imaplib

        if FakeImap.fail_login:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        self.commands.append(("login", user))
        return "OK", [b"logged in"]

    def select(self, mailbox, readonly=False):
        self.commands.append(("select", mailbox, readonly))
        return "OK", [str(len(self.mailbox)).encode()]

    def response(self, code):
        return code, [self.uidvalidity]

    def uid(self, command, *args):
        self.commands.append(("uid", command, *args))
        if command == "search":
            if args[1] == "SINCE":
                found = sorted(self.mailbox)
            else:
                start = int(args[1].split()[1].split(":")[0])
                found = [uid for uid in sorted(self.mailbox) if uid >= start] or [max(self.mailbox)]
            return "OK", [" ".join(str(uid) for uid in found).encode()]
        if command == "fetch":
            uid = int(args[0])
            return "OK", [(f"{uid} (UID {uid} BODY[]".encode(), self.mailbox[uid]), b")"]
        raise AssertionError(command)

    def logout(self):
        self.commands.append(("logout",))


class EmailConnectorTests(TestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp(prefix="connector-tests-")
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        env = patch.dict("os.environ", {SECRET_ENV: "app-password"})
        env.start()
        self.addCleanup(env.stop)
        imap = patch("apps.integration.connectors.email_imap.imaplib.IMAP4_SSL", FakeImap)
        imap.start()
        self.addCleanup(imap.stop)
        FakeImap.instances = []
        FakeImap.fail_login = False
        FakeImap.mailbox = {
            11: _mail("factures@metro.fr", "Facture Metro", [("FAC-1022.pdf", "application/pdf", facturx_pdf(CII_INVOICE))]),
            12: _mail("compta@tournels.fr", "Export Sage", [("export.zip", "application/zip", _zip({"FAC-1022.xml": CII_INVOICE, "notes.txt": b"x"}))]),
            13: _mail("factures@metro.fr", "Scan", [("scan-bl.pdf", "application/pdf", PLAIN_PDF)]),
            14: _mail("factures@metro.fr", "Solo testo", []),
            15: _mail("spam@example.com", "Promo", [("promo.pdf", "application/pdf", PLAIN_PDF + b"promo")]),
        }
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-CONN")
        self.connector = InvoiceConnector.objects.create(
            site=self.site,
            kind="email_imap",
            name="Casella fatture",
            config={
                "host": "imap.example.com",
                "username": "fatture@tournels.test",
                "allowed_senders": ["metro.fr", "compta@tournels.fr"],
            },
            secret_env=SECRET_ENV,
        )

    def test_first_run_brings_documents_reads_e_invoices_and_skips_the_rest(self):
        result = run_connector(self.connector, allow_ai=False)

        self.connector.refresh_from_db()
        self.assertEqual(self.connector.last_status, "ok", self.connector.last_error)
        self.assertEqual(self.connector.cursor, {"uidvalidity": "777", "last_uid": 15})
        # The Factur-X PDF and the XML of the ZIP are different files: both kept (the invoice
        # duplicate check at recording time handles the same invoice number).
        self.assertEqual(result["created"], 3)
        self.assertEqual(result["read_structured"], 2)
        self.assertEqual(result["not_read"], 1)  # plain PDF waits for AI or manual reading
        reasons = {row["uid"]: row["reason"] for row in result["skipped_messages"]}
        self.assertEqual(reasons, {14: "no_pdf_or_xml_attachment", 15: "sender_not_allowed"})

        documents = IntegrationDocument.objects.filter(site=self.site).order_by("filename")
        self.assertEqual([doc.filename for doc in documents], ["FAC-1022.pdf", "FAC-1022.xml", "scan-bl.pdf"])
        self.assertTrue(all(doc.source == "email" and len(doc.content_sha256) == 64 for doc in documents))
        self.assertEqual(documents[0].metadata["email_from"], "factures@metro.fr")
        self.assertEqual(documents[0].metadata["file_sha256"], documents[0].content_sha256)
        self.assertEqual(documents[1].metadata["zip_member"], "FAC-1022.xml")
        self.assertEqual(documents[0].status, "extracted")
        self.assertEqual(documents[2].status, "uploaded")

        # The mailbox is opened read only and messages are not marked as read.
        commands = FakeImap.instances[0].commands
        self.assertIn(('select', '"INBOX"', True), commands)
        self.assertTrue(all(cmd[3] == "(BODY.PEEK[])" for cmd in commands if cmd[:2] == ("uid", "fetch")))

    def test_next_run_reads_only_new_messages_and_skips_known_files(self):
        run_connector(self.connector, allow_ai=False)
        FakeImap.mailbox[16] = _mail(
            "factures@metro.fr", "Rinvio", [("FAC-1022-copia.pdf", "application/pdf", facturx_pdf(CII_INVOICE))]
        )

        result = run_connector(self.connector, allow_ai=False)

        self.assertEqual((result["created"], result["duplicates"]), (0, 1))
        fetched = [cmd[2] for cmd in FakeImap.instances[-1].commands if cmd[:2] == ("uid", "fetch")]
        self.assertEqual(fetched, ["16"])
        self.connector.refresh_from_db()
        self.assertEqual(self.connector.cursor["last_uid"], 16)

    def test_new_uidvalidity_restarts_from_recent_messages_without_duplicates(self):
        run_connector(self.connector, allow_ai=False)
        FakeImap.uidvalidity = b"778"
        self.addCleanup(setattr, FakeImap, "uidvalidity", b"777")

        result = run_connector(self.connector, allow_ai=False)

        self.assertEqual(result["created"], 0)
        self.assertEqual(result["duplicates"], 3)

    def test_ai_reads_plain_pdf_only_when_allowed(self):
        with patch("apps.integration.services.claude_extractor._run_claude_extraction") as ai:
            from apps.integration.services.claude_extractor import ClaudeExtractionResult

            ai.return_value = ClaudeExtractionResult(
                status="succeeded", raw_payload={}, normalized_payload={"invoice_number": "X"}, confidence=90.0
            )
            result = run_connector(self.connector, allow_ai=True)

        self.assertEqual(ai.call_count, 1)
        self.assertEqual((result["read_structured"], result["read_ai"], result["not_read"]), (2, 1, 0))

    def test_refused_login_is_reported_and_cursor_kept(self):
        FakeImap.fail_login = True

        run_connector(self.connector)

        self.connector.refresh_from_db()
        self.assertEqual(self.connector.last_status, "error")
        self.assertIn("Accesso alla casella rifiutato", self.connector.last_error)
        self.assertEqual(self.connector.cursor, {})
        self.assertEqual(IntegrationDocument.objects.count(), 0)

    def test_storage_failure_keeps_cursor_for_the_next_run(self):
        with patch(
            "apps.integration.services.invoice_connectors.create_document_from_bytes",
            side_effect=RuntimeError("Drive non disponibile"),
        ):
            result = run_connector(self.connector, allow_ai=False)

        self.connector.refresh_from_db()
        self.assertEqual(self.connector.last_status, "partial")
        self.assertEqual(self.connector.cursor, {})
        self.assertEqual(len(result["errors"]), 3)

    def test_running_connector_is_not_started_twice(self):
        from apps.integration.services.invoice_connectors import ConnectorBusy

        InvoiceConnector.objects.filter(pk=self.connector.pk).update(last_status="running", last_run_at="2999-01-01T00:00:00Z")
        with self.assertRaises(ConnectorBusy):
            run_connector(self.connector)


class ConnectorRulesTests(TestCase):
    def test_secret_must_use_the_connector_prefix(self):
        with patch.dict("os.environ", {"DJANGO_SECRET_KEY": "server-secret"}):
            with self.assertRaises(ConnectorError):
                secret_from_env("DJANGO_SECRET_KEY")
        with self.assertRaises(ConnectorError):
            secret_from_env("COOKOPS_CONNECTOR_SECRET_MISSING")

    def test_sender_rules(self):
        self.assertTrue(sender_allowed("factures@metro.fr", ["metro.fr"]))
        self.assertTrue(sender_allowed("factures@metro.fr", ["@metro.fr"]))
        self.assertTrue(sender_allowed("compta@tournels.fr", ["compta@tournels.fr"]))
        self.assertFalse(sender_allowed("x@fakemetro.fr", ["metro.fr"]))
        self.assertFalse(sender_allowed("altro@tournels.fr", ["compta@tournels.fr"]))
        self.assertTrue(sender_allowed("chiunque@example.com", []))

    def test_config_is_validated(self):
        with self.assertRaises(ValueError):
            EmailImapConnector.clean_config({"host": "https://imap.example.com", "username": "a"})
        cleaned = EmailImapConnector.clean_config(
            {"host": "IMAP.Example.com", "username": "a", "allowed_senders": "metro.fr, @sysco.fr"}
        )
        self.assertEqual(cleaned["host"], "imap.example.com")
        self.assertEqual(cleaned["port"], 993)
        self.assertEqual(cleaned["allowed_senders"], ["@sysco.fr", "metro.fr"])


class ConnectorApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-CONN-API")
        other = Organization.objects.create(name="Altro ristorante", slug="altro-ristorante")
        self.other_site = Site.objects.create(organization=other, name="Altro", code="ALTRO")
        self.payload = {
            "site": str(self.site.id),
            "kind": "email_imap",
            "name": "Casella fatture",
            "config": {"host": "imap.example.com", "username": "fatture@tournels.test"},
            "secret_env": SECRET_ENV,
        }

    def test_create_list_and_secret_never_returned(self):
        with patch.dict("os.environ", {SECRET_ENV: "app-password"}):
            created = self.client.post("/api/v1/integration/connectors/", self.payload, format="json")
            self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.content)
            listed = self.client.get("/api/v1/integration/connectors/")
        row = listed.json()[0]
        self.assertTrue(row["secret_configured"])
        self.assertEqual(row["config"]["port"], 993)
        self.assertNotIn("app-password", listed.content.decode())
        self.assertNotIn("cursor", row)

    def test_secret_env_outside_prefix_is_refused(self):
        response = self.client.post(
            "/api/v1/integration/connectors/", {**self.payload, "secret_env": "ANTHROPIC_API_KEY"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("secret_env", response.json()["field_errors"])

    def test_other_organization_site_and_connector_are_not_reachable(self):
        response = self.client.post(
            "/api/v1/integration/connectors/", {**self.payload, "site": str(self.other_site.id)}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        foreign = InvoiceConnector.objects.create(
            site=self.other_site, kind="email_imap", name="Loro", config={}, secret_env=SECRET_ENV
        )
        self.assertEqual(self.client.get("/api/v1/integration/connectors/").json(), [])
        run = self.client.post(f"/api/v1/integration/connectors/{foreign.id}/run/", {}, format="json")
        self.assertEqual(run.status_code, status.HTTP_404_NOT_FOUND)

    def test_changing_mailbox_resets_position(self):
        connector = InvoiceConnector.objects.create(
            site=self.site,
            kind="email_imap",
            name="Casella",
            config={"host": "imap.example.com", "username": "a"},
            secret_env=SECRET_ENV,
            cursor={"uidvalidity": "1", "last_uid": 40},
        )
        response = self.client.patch(
            f"/api/v1/integration/connectors/{connector.id}/",
            {"config": {"host": "imap.example.com", "username": "a", "folder": "Fatture"}},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        connector.refresh_from_db()
        self.assertEqual(connector.cursor, {})

    def test_manual_run_does_not_call_ai(self):
        connector = InvoiceConnector.objects.create(
            site=self.site, kind="email_imap", name="Casella", config={"host": "imap.example.com", "username": "a"},
            secret_env=SECRET_ENV,
        )
        with patch("apps.integration.api.v1.connector_views.run_connector") as run:
            response = self.client.post(f"/api/v1/integration/connectors/{connector.id}/run/", {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(run.call_args.kwargs, {"limit": 15, "allow_ai": False})


class SupplierSirenMatchingTests(APITestCase):
    """An e-invoice is matched to the supplier by SIREN even when the name and the VAT key differ."""

    def setUp(self):
        media_root = tempfile.mkdtemp(prefix="siren-tests-")
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-SIREN")

    def _ingest(self, xml: bytes):
        from django.core.files.uploadedfile import SimpleUploadedFile

        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="upload",
            filename="fac.xml",
            content_type="application/xml",
            file=SimpleUploadedFile("fac.xml", xml, content_type="application/xml"),
        )
        extraction = self.client.post(f"/api/v1/integration/documents/{document.id}/extract-claude/", {}, format="json")
        self.assertEqual(extraction.status_code, status.HTTP_201_CREATED, extraction.content)
        ingest = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": extraction.json()["id"], "target": "invoice", "idempotency_key": f"siren-{document.id}"},
            format="json",
        )
        self.assertEqual(ingest.status_code, status.HTTP_201_CREATED, ingest.content)
        from apps.purchasing.models import Invoice

        return Invoice.objects.get(invoice_number="FAC-2026-1022")

    def test_supplier_registered_under_another_name_is_found_by_siren_in_metadata(self):
        metro = Supplier.objects.create(name="Metro Cash & Carry", metadata={"siren": "399315613"})

        invoice = self._ingest(CII_INVOICE)

        self.assertEqual(invoice.supplier_id, metro.id)
        metro.refresh_from_db()
        self.assertEqual(metro.vat_number, "FR52399315613")  # learnt from the invoice
        self.assertEqual(Supplier.objects.count(), 1)

    def test_siren_is_derived_from_a_french_vat_with_a_different_format(self):
        metro = Supplier.objects.create(name="METRO Cash", vat_number="FR-52-399.315.613 ")

        invoice = self._ingest(CII_INVOICE.replace(b"FR52399315613", b"FR00399315613"))

        self.assertEqual(invoice.supplier_id, metro.id)

    def test_new_supplier_keeps_the_siren(self):
        invoice = self._ingest(CII_INVOICE)

        supplier = Supplier.objects.get(id=invoice.supplier_id)
        self.assertEqual(supplier.metadata.get("siren"), "399315613")
