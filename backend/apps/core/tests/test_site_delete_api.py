import datetime

from django.conf import settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier
from apps.core.models import Organization, Site
from apps.purchasing.models import Invoice


class SiteDeleteApiTests(APITestCase):
    """The confirmation phrase is shown in the UI language: every supported language is accepted."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)

    def _delete(self, site, text):
        return self.client.delete(f"/api/v1/sites/{site.id}/", {"confirm_text": text}, format="json")

    def test_phrase_accepted_in_each_language_ignoring_case_and_accents(self):
        for index, text in enumerate(["ELIMINA DEFINITIVAMENTE", "Supprimer définitivement", "delete  permanently "]):
            site = Site.objects.create(organization=self.org, name=f"Test {index}", code=f"DEL_{index}")
            response = self._delete(site, text)
            self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT, (text, response.content))
            self.assertFalse(Site.objects.filter(pk=site.pk).exists())

    def test_wrong_phrase_is_refused_with_a_code(self):
        site = Site.objects.create(organization=self.org, name="Keep", code="KEEP")
        response = self._delete(site, "SUPPRIMER")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()["code"], "invalid_confirmation")
        self.assertTrue(Site.objects.filter(pk=site.pk).exists())

    def test_site_with_records_to_keep_answers_conflict_instead_of_server_error(self):
        site = Site.objects.create(organization=self.org, name="With invoices", code="WITH_INV")
        supplier = Supplier.objects.create(organization=self.org, name="Metro")
        Invoice.objects.create(site=site, supplier=supplier, invoice_number="F1", invoice_date=datetime.date(2026, 6, 1))
        response = self._delete(site, "SUPPRIMER DEFINITIVEMENT")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.content)
        self.assertEqual(response.json()["code"], "site_has_records")
        self.assertEqual(response.json()["blocking"], {"purchasing.invoice": 1})
        self.assertTrue(Site.objects.filter(pk=site.pk).exists())
