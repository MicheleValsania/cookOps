from django.test import TestCase, override_settings
from rest_framework.test import APIClient


class FicheSnapshotImportApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")

    @override_settings(FICHES_API_BASE_URL="")
    def test_import_returns_400_when_fiches_api_not_configured(self):
        response = self.client.post(
            "/api/v1/integration/fiches/snapshots/import/",
            {"limit": 10},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("fiches_api_base_url", response.json().get("detail", "").lower())

    def test_catalog_import_from_fiches_database_no_longer_exists(self):
        response = self.client.post("/api/v1/integration/fiches/catalog/import/", {}, format="json")
        self.assertEqual(response.status_code, 404)
