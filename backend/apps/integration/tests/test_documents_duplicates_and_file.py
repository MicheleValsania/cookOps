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

    def test_file_removed_on_drive(self):
        response = self.get_with(DriveClientError(404, {"detail": "File not found: gone."}))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "drive_file_missing")

    def test_drive_sign_in_refused(self):
        response = self.get_with(DriveClientError(400, {"detail": "invalid_grant"}))
        self.assertEqual(response.status_code, 502)
        self.assertEqual((response.json()["code"], response.json()["detail"]), ("drive_unavailable", "invalid_grant"))
