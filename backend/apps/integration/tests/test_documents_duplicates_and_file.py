"""One document per content (Drive import too) and a readable reason when the original on Drive cannot be read."""

import hashlib
from unittest.mock import patch

from rest_framework.test import APITestCase

from apps.core.models import Site
from apps.integration.models import DocumentSource, DocumentType, IntegrationDocument
from apps.integration.services.drive_client import DriveClientError
from apps.integration.services.drive_importer import import_drive_assets_for_site


class DriveImportDuplicateContentTests(APITestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Compta", code="COMPTA")

    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_same_pdf_already_received_by_email_is_not_imported_again(self, client_cls):
        IntegrationDocument.objects.create(
            site=self.site, document_type=DocumentType.INVOICE, source=DocumentSource.EMAIL, filename="facture.pdf",
            content_sha256=hashlib.sha256(b"same-pdf").hexdigest(),
        )
        client = client_cls.return_value
        client.folder_id = "folder"
        client.iter_folder_files.return_value = iter([
            {"id": "drive-a", "name": "facture.pdf", "mimeType": "application/pdf"},
            {"id": "drive-b", "name": "autre.pdf", "mimeType": "application/pdf"},
        ])
        client.download_file.side_effect = [({"Content-Type": "application/pdf"}, b"same-pdf"),
                                            ({"Content-Type": "application/pdf"}, b"other-pdf")]
        result = import_drive_assets_for_site(site=self.site, document_type="invoice", auto_extract=False)
        self.assertEqual(result.skipped_existing, 1)
        self.assertEqual(IntegrationDocument.objects.count(), 2)
        self.assertTrue(IntegrationDocument.objects.filter(filename="autre.pdf").exists())


class DocumentFileDriveErrorTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta", code="COMPTA")
        self.document = IntegrationDocument.objects.create(
            site=self.site, document_type=DocumentType.INVOICE, source=DocumentSource.EMAIL, filename="f.pdf",
            metadata={"storage_drive_file_id": "gone", "storage_drive_folder_id": "folder"},
        )

    def get_with(self, error):
        with patch("apps.integration.services.document_storage.DriveClient") as client_cls:
            client_cls.return_value.download_file.side_effect = error
            return self.client.get(f"/api/v1/integration/documents/{self.document.id}/file/")

    def test_document_list_gives_the_content_hash_read_only(self):
        self.document.content_sha256 = "a" * 64
        self.document.save(update_fields=["content_sha256"])
        response = self.client.get(f"/api/v1/integration/documents/{self.document.id}/")
        self.assertEqual(response.json()["content_sha256"], "a" * 64)
        self.client.patch(f"/api/v1/integration/documents/{self.document.id}/", {"content_sha256": "b" * 64}, format="json")
        self.document.refresh_from_db()
        self.assertEqual(self.document.content_sha256, "a" * 64)

    def test_file_removed_on_drive(self):
        response = self.get_with(DriveClientError(404, {"detail": "File not found: gone."}))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "drive_file_missing")

    def test_drive_sign_in_refused(self):
        response = self.get_with(DriveClientError(400, {"detail": "invalid_grant"}))
        self.assertEqual(response.status_code, 502)
        self.assertEqual((response.json()["code"], response.json()["detail"]), ("drive_unavailable", "invalid_grant"))


class DocumentDeleteDriveFileTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta", code="COMPTA")

    def doc(self, **metadata):
        return IntegrationDocument.objects.create(
            site=self.site, document_type=DocumentType.INVOICE, source=DocumentSource.DRIVE, filename="f.pdf", metadata=metadata
        )

    def delete(self, document):
        with patch("apps.integration.services.document_storage.DriveClient") as client_cls:
            response = self.client.delete(f"/api/v1/integration/documents/{document.id}/")
            self.assertIn(response.status_code, (200, 204), response.content)
            return client_cls.return_value.delete_file

    def test_duplicate_of_a_drive_import_keeps_the_shared_file(self):
        first = self.doc(drive_file_id="d1", storage_drive_file_id="d1")
        self.doc(drive_file_id="d1", storage_drive_file_id="d1")
        self.delete(first).assert_not_called()

    def test_last_document_imported_from_drive_keeps_the_original(self):
        self.delete(self.doc(drive_file_id="d1", storage_drive_file_id="d1")).assert_not_called()

    def test_file_uploaded_by_cookops_is_removed_when_no_one_else_uses_it(self):
        self.delete(self.doc(storage_drive_file_id="u1", storage_drive_folder_id="f")).assert_called_once_with("u1")

    def test_file_uploaded_by_cookops_shared_by_a_duplicate_is_kept(self):
        first = self.doc(storage_drive_file_id="u1")
        self.doc(storage_drive_file_id="u1")
        self.delete(first).assert_not_called()


class DriveImportOneAtATimeTests(APITestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Compta", code="COMPTA")

    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_second_import_of_the_same_folder_waits_for_the_first(self, client_cls):
        from apps.integration.services import drive_importer

        client = client_cls.return_value
        client.folder_id = "folder"
        client.iter_folder_files.return_value = iter([{"id": "d1", "name": "f.pdf", "mimeType": "application/pdf"}])
        client.download_file.return_value = ({"Content-Type": "application/pdf"}, b"pdf")
        # Another import holds the folder, from another thread (its own database connection, as another
        # gunicorn process or the worker thread would).
        import threading

        from django.db import connection

        held, release, outcome = threading.Event(), threading.Event(), {}

        def other_import():
            try:
                with drive_importer._folder_import_lock("folder") as acquired:
                    outcome["acquired"] = acquired
                    held.set()
                    release.wait(5)
            finally:
                connection.close()

        thread = threading.Thread(target=other_import)
        thread.start()
        held.wait(5)
        try:
            busy = import_drive_assets_for_site(site=self.site, folder_id="folder", document_type="invoice", auto_extract=False)
        finally:
            release.set()
            thread.join(5)
        self.assertTrue(outcome["acquired"])
        self.assertTrue(busy.busy)
        self.assertEqual(IntegrationDocument.objects.count(), 0)
        done = import_drive_assets_for_site(site=self.site, folder_id="folder", document_type="invoice", auto_extract=False)
        self.assertEqual((done.busy, done.created_count), (False, 1))


class UploadDuplicateContentTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta", code="COMPTA")

    def upload(self, content: bytes, name: str):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.client.post(
            "/api/v1/integration/documents/",
            {"site": str(self.site.id), "document_type": "invoice", "source": "upload",
             "file": SimpleUploadedFile(name, content, content_type="application/pdf")},
            format="multipart",
        )

    def test_same_pdf_under_another_name_is_refused_with_the_existing_document(self):
        first = self.upload(b"%PDF-invoice-42", "facture.pdf")
        self.assertEqual(first.status_code, 201, first.content)
        again = self.upload(b"%PDF-invoice-42", "copie.pdf")
        self.assertEqual(again.status_code, 409)
        body = again.json()
        self.assertEqual(body["code"], "duplicate_content")
        self.assertEqual((body["existing_document"]["id"], body["existing_document"]["site_name"]), (first.json()["id"], "Compta"))
        self.assertEqual(IntegrationDocument.objects.count(), 1)

    def test_another_pdf_is_accepted(self):
        self.assertEqual(self.upload(b"%PDF-a", "a.pdf").status_code, 201)
        self.assertEqual(self.upload(b"%PDF-b", "b.pdf").status_code, 201)
