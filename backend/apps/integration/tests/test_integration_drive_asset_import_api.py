import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.models import Site
from apps.integration.services.claude_extractor import ClaudeExtractionResult
from apps.integration.models import DocumentSource, DocumentType, IntegrationDocument, IntegrationImportBatch


@override_settings(MEDIA_ROOT=Path(tempfile.gettempdir()) / "cookops_test_media", BACKGROUND_INLINE=True)
class IntegrationDriveAssetImportApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Central Site", code="CENTRAL")

    def import_and_wait(self, payload):
        """The import answers at once (202); here the background part runs inline, then the batch is read."""
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/v1/integration/drive-assets/import/", payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED, response.content)
        batch = self.client.get(f"/api/v1/integration/import-batches/{response.json()['batch_id']}/")
        self.assertEqual(batch.status_code, 200)
        return batch.json()

    @patch("apps.integration.services.document_intake.run_claude_extraction")
    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_import_drive_assets_creates_documents(self, client_cls, extract_mock):
        client = client_cls.return_value
        extract_mock.return_value = ClaudeExtractionResult(status="succeeded", raw_payload={}, normalized_payload={})
        client.folder_id = "folder-001"
        client.iter_folder_files.return_value = iter([
            {
                "id": "drive-001",
                "name": "label-001.jpg",
                "mimeType": "image/jpeg",
                "createdTime": "2026-03-15T08:30:00Z",
                "modifiedTime": "2026-03-15T08:31:00Z",
                "webViewLink": "https://drive.google.com/file/d/drive-001/view",
            }
        ])
        client.download_file.return_value = ({"Content-Type": "image/jpeg"}, b"jpeg-bytes")

        body = self.import_and_wait(
            {"site": str(self.site.id), "limit": 10, "document_type": "label_capture", "idempotency_key": "drive-import-001"}
        )

        self.assertEqual(body["status"], "completed")
        self.assertEqual(body["created_count"], 1)
        self.assertEqual(body["scanned_count"], 1)
        self.assertEqual(body["created"][0]["extraction_status"], "queued")
        document = IntegrationDocument.objects.get()
        self.assertEqual(document.status, "extracted")  # read by the background queue
        self.assertTrue(document.metadata["auto_read"])
        extract_mock.assert_called_once()
        self.assertEqual(document.site, self.site)
        self.assertEqual(document.document_type, DocumentType.LABEL_CAPTURE)
        self.assertEqual(document.source, DocumentSource.DRIVE)
        self.assertEqual(document.metadata["drive_file_id"], "drive-001")
        self.assertEqual(document.metadata["drive_folder_id"], "folder-001")
        self.assertEqual(document.metadata["storage_provider"], "google_drive")
        self.assertEqual(document.metadata["storage_drive_file_id"], "drive-001")
        self.assertEqual(document.storage_path, "gdrive://drive-001/label-001.jpg")
        self.assertFalse(bool(document.file))
        client.upload_file.assert_not_called()
        self.assertEqual(
            IntegrationImportBatch.objects.filter(
                source="drive",
                import_type="asset_import",
                idempotency_key="drive-import-001",
            ).count(),
            1,
        )

    @patch("apps.integration.services.document_intake.run_claude_extraction")
    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_import_drive_assets_skips_existing_drive_file(self, client_cls, extract_mock):
        IntegrationDocument.objects.create(
            site=self.site,
            document_type=DocumentType.LABEL_CAPTURE,
            source=DocumentSource.DRIVE,
            filename="label-001.jpg",
            status="uploaded",
            metadata={"drive_file_id": "drive-001"},
        )
        client = client_cls.return_value
        client.folder_id = "folder-001"
        client.iter_folder_files.return_value = iter([
            {
                "id": "drive-001",
                "name": "label-001.jpg",
                "mimeType": "image/jpeg",
                "webViewLink": "https://drive.google.com/file/d/drive-001/view",
            }
        ])

        body = self.import_and_wait({"site": str(self.site.id), "limit": 10, "document_type": "label_capture"})

        self.assertEqual(body["created_count"], 0)
        self.assertEqual(body["skipped_existing"], 1)
        self.assertEqual(IntegrationDocument.objects.count(), 1)
        client.download_file.assert_not_called()
        extract_mock.assert_not_called()

    @patch("apps.integration.services.document_intake.run_claude_extraction")
    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_import_drive_assets_scans_past_existing_rows_to_find_new_files(self, client_cls, extract_mock):
        IntegrationDocument.objects.create(
            site=self.site,
            document_type=DocumentType.LABEL_CAPTURE,
            source=DocumentSource.DRIVE,
            filename="older-001.jpg",
            status="uploaded",
            metadata={"drive_file_id": "drive-001"},
        )
        extract_mock.return_value = ClaudeExtractionResult(status="succeeded", raw_payload={}, normalized_payload={})
        client = client_cls.return_value
        client.folder_id = "folder-001"
        client.iter_folder_files.return_value = iter([
            {
                "id": "drive-001",
                "name": "older-001.jpg",
                "mimeType": "image/jpeg",
                "webViewLink": "https://drive.google.com/file/d/drive-001/view",
            },
            {
                "id": "drive-002",
                "name": "newer-002.jpg",
                "mimeType": "image/jpeg",
                "createdTime": "2026-04-16T08:30:00Z",
                "modifiedTime": "2026-04-16T08:31:00Z",
                "webViewLink": "https://drive.google.com/file/d/drive-002/view",
            },
        ])
        client.download_file.return_value = ({"Content-Type": "image/jpeg"}, b"jpeg-bytes")

        body = self.import_and_wait({"site": str(self.site.id), "limit": 1, "document_type": "label_capture"})

        self.assertEqual(body["created_count"], 1)
        self.assertEqual(body["skipped_existing"], 1)
        self.assertEqual(body["scanned_count"], 2)
        self.assertTrue(IntegrationDocument.objects.filter(metadata__drive_file_id="drive-002").exists())

    @patch("apps.integration.services.document_intake.run_claude_extraction")
    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_eighty_photos_answer_at_once_and_are_all_read(self, client_cls, extract_mock):
        extract_mock.return_value = ClaudeExtractionResult(status="succeeded", raw_payload={}, normalized_payload={})
        client = client_cls.return_value
        client.folder_id = "folder-001"
        client.iter_folder_files.return_value = iter(
            [{"id": f"drive-{n:03d}", "name": f"label-{n:03d}.jpg", "mimeType": "image/jpeg", "webViewLink": ""} for n in range(80)]
        )
        # 80 different photos: the same bytes would now be one document (one document per content).
        client.download_file.side_effect = lambda file_id: ({"Content-Type": "image/jpeg"}, f"jpeg-{file_id}".encode())

        # Without running the background part: the request only records the import.
        with self.captureOnCommitCallbacks(execute=False):
            response = self.client.post("/api/v1/integration/drive-assets/import/", {"site": str(self.site.id), "limit": 80}, format="json")
        self.assertEqual((response.status_code, response.json()["status"]), (202, "started"))
        client.download_file.assert_not_called()
        IntegrationImportBatch.objects.all().delete()

        body = self.import_and_wait({"site": str(self.site.id), "limit": 80})
        self.assertEqual((body["status"], body["created_count"]), ("completed", 80))
        self.assertEqual(IntegrationDocument.objects.filter(status="extracted").count(), 80)
        self.assertEqual(extract_mock.call_count, 80)

    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_one_import_at_a_time_per_site(self, client_cls):
        with self.captureOnCommitCallbacks(execute=False):
            first = self.client.post("/api/v1/integration/drive-assets/import/", {"site": str(self.site.id)}, format="json").json()
            second = self.client.post("/api/v1/integration/drive-assets/import/", {"site": str(self.site.id)}, format="json").json()
        self.assertEqual(second["batch_id"], first["batch_id"])
        self.assertTrue(second["already_running"])
        self.assertEqual(IntegrationImportBatch.objects.count(), 1)

    @patch("apps.integration.services.drive_importer.DriveClient")
    def test_drive_failure_is_on_the_batch(self, client_cls):
        from apps.integration.services.drive_client import DriveClientError

        client_cls.return_value.iter_folder_files.side_effect = DriveClientError(503, {"detail": "Google OAuth token request failed."})
        body = self.import_and_wait({"site": str(self.site.id)})
        self.assertEqual(body["status"], "failed")
        self.assertIn("OAuth", str(body["errors_detail"]))

    def test_batch_of_another_organization_is_not_shown(self):
        from apps.core.models import Organization

        other = Organization.objects.create(name="Other", slug="other")
        batch = IntegrationImportBatch.objects.create(organization=other, source="drive", import_type="asset_import")
        self.assertEqual(self.client.get(f"/api/v1/integration/import-batches/{batch.id}/").status_code, 404)
