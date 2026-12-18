from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.catalog.models import Supplier
from apps.core.models import Organization, Site
from apps.integration.models import CleaningCategory, CleaningElement, InvoiceConnector
from apps.inventory.models import InventorySector
from apps.purchasing.models import Invoice
from apps.traccia.models import ColdPoint, ColdSector, NonConformity


class ResetTestDataTests(TestCase):
    def setUp(self):
        org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=org, name="Jardin des Pins", code="JDP")
        self.supplier = Supplier.objects.create(organization=org, name="Metro")
        Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number="F-1", invoice_date="2026-07-01")
        sector = ColdSector.objects.create(site=self.site, name="Cuisine")
        ColdPoint.objects.create(site=self.site, sector=sector, name="Frigo 1", min_temp_celsius=0, max_temp_celsius=4)
        NonConformity.objects.create(site=self.site, source="manual", title="Test")
        self.category = CleaningCategory.objects.create(organization=org, name="Enceintes froides")
        CleaningElement.objects.create(site=self.site, name="Table réfrigérée", category=self.category)
        InventorySector.objects.create(site=self.site, name="Réserve")
        self.connector = InvoiceConnector.objects.create(
            site=self.site, kind="email_imap", name="Boîte factures", config={"host": "imap.example.test"},
            cursor={"last_uid": 120}, last_status="ok",
        )

    def test_dry_run_changes_nothing_and_confirmation_is_required(self):
        call_command("reset_test_data", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 1)
        with self.assertRaises(CommandError):
            call_command("reset_test_data", "--execute", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 1)

    def test_execute_empties_records_and_keeps_configuration(self):
        call_command("reset_test_data", "--execute", "--confirm", "SVUOTA", stdout=StringIO())
        # The mailbox connector stays, with its settings, and reads the mailbox again from the start.
        self.connector.refresh_from_db()
        self.assertEqual(self.connector.config, {"host": "imap.example.test"})
        self.assertEqual(self.connector.cursor, {})
        self.assertEqual(self.connector.last_status, "never")
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(NonConformity.objects.count(), 0)
        self.assertTrue(Site.objects.filter(pk=self.site.pk).exists())
        self.assertTrue(Supplier.objects.filter(pk=self.supplier.pk).exists())
        # Places and equipment entered for tests go too (recreated for real).
        self.assertEqual(ColdPoint.objects.count(), 0)
        self.assertEqual(ColdSector.objects.count(), 0)
        self.assertEqual(CleaningElement.objects.count(), 0)
        self.assertEqual(InventorySector.objects.count(), 0)
        # The cleaning knowledge stays.
        self.assertTrue(CleaningCategory.objects.filter(pk=self.category.pk).exists())
