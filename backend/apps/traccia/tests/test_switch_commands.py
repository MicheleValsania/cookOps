from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.catalog.models import Supplier
from apps.core.models import Organization, Site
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

    def test_dry_run_changes_nothing_and_confirmation_is_required(self):
        call_command("reset_test_data", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 1)
        with self.assertRaises(CommandError):
            call_command("reset_test_data", "--execute", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 1)

    def test_execute_empties_records_and_keeps_configuration(self):
        call_command("reset_test_data", "--execute", "--confirm", "SVUOTA", stdout=StringIO())
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(NonConformity.objects.count(), 0)
        self.assertTrue(Site.objects.filter(pk=self.site.pk).exists())
        self.assertTrue(Supplier.objects.filter(pk=self.supplier.pk).exists())
        self.assertEqual(ColdPoint.objects.count(), 1)
