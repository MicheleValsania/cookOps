"""Reception check: delivery note lines against the lots photographed, exceptions only."""

import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.api.tokens import issue_access_token
from apps.core.models import Organization, OrganizationMembership, Site
from apps.integration.models import DocumentStatus, DocumentType, IntegrationDocument
from apps.purchasing.models import GoodsReceipt, GoodsReceiptLine, Invoice, InvoiceLine
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.models import AuditLog, FicheProduct, LabelProfile, Lot, LotStatus

URL = "/api/v1/haccp/reception-checks/"


class ReceptionCheckTests(APITestCase):
    def setUp(self):
        self.org = Organization.objects.get(pk=settings.DEFAULT_ORGANIZATION_ID)
        self.site = Site.objects.create(organization=self.org, name="Réception", code="REC")
        user = get_user_model().objects.create_user(username="chef@example.com", email="chef@example.com", password="x" * 12)
        OrganizationMembership.objects.create(organization=self.org, user=user, role="manager")
        token = issue_access_token(organization_id=self.org.id, user_id=user.id, role="manager", kind="personal")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.supplier = Supplier.objects.create(organization=self.org, name="Pêcherie du Port")
        self.dorade = SupplierProduct.objects.create(supplier=self.supplier, name="Dorade royale 400/600", uom="kg", category="poissons")
        self.flour = SupplierProduct.objects.create(supplier=self.supplier, name="Farine T55", uom="kg", category="epicerie")
        self.delivery_id = str(uuid.uuid4())
        self.today = kitchen_today()

    # --- fixtures ----------------------------------------------------------------------------------------------

    def receipt(self, *lines, number="BL-1", phone=True):
        receipt = GoodsReceipt.objects.create(site=self.site, supplier=self.supplier, delivery_note_number=number, received_at=timezone.now())
        for product, extra in lines:
            GoodsReceiptLine.objects.create(receipt=receipt, supplier_product=product, raw_product_name=product.name if product else extra.pop("name"),
                                            qty_value=extra.pop("qty", Decimal("5")), qty_unit="kg", **extra)
        if phone:
            IntegrationDocument.objects.create(
                site=self.site, document_type=DocumentType.GOODS_RECEIPT, filename="bl.pdf", status=DocumentStatus.EXTRACTED,
                metadata={"reception": True, "delivery_id": self.delivery_id, "ingest": {"target": "goods_receipt", "record_id": str(receipt.id)}},
            )
        return receipt

    def photo(self, code, *, product="Dorade royale", lot_code="", dlc=None, delivery=True, supplier="", status=LotStatus.ACTIVE, to_check=None):
        lot = Lot.objects.create(site=self.site, internal_lot_code=code, supplier_lot_code=lot_code, dlc_date=dlc, status=status,
                                 supplier_name=supplier, received_date=self.today,
                                 ai_payload={"product_guess": product, "to_check": to_check or []})
        document = IntegrationDocument.objects.create(
            site=self.site, document_type=DocumentType.LABEL_CAPTURE, filename=f"{code}.jpg", status=DocumentStatus.EXTRACTED,
            metadata={"reception": True, "delivery_id": self.delivery_id, "lot_id": str(lot.id)} if delivery else {},
        )
        lot.ai_payload = {**lot.ai_payload, "source_document_id": str(document.id)}
        if not delivery:
            lot.ai_payload["delivery_id"] = ""
        lot.save()
        return lot

    def check(self):
        response = self.client.get(URL, {"site": str(self.site.id)})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["deliveries"]

    def kinds(self, delivery):
        return sorted(exception["kind"] for exception in delivery["exceptions"])

    # --- cases -------------------------------------------------------------------------------------------------

    def test_complete_delivery_is_linked_automatically_and_shows_the_invoice(self):
        receipt = self.receipt((self.dorade, {"supplier_lot_code": "L 2607"}), (self.flour, {}))
        lot = self.photo("REC-1", lot_code="L2607")
        invoice = Invoice.objects.create(site=self.site, supplier=self.supplier, invoice_number="F-77", invoice_date=self.today)
        InvoiceLine.objects.create(invoice=invoice, goods_receipt_line=receipt.lines.first(), raw_product_name="Dorade", qty_value=5, qty_unit="kg")

        [delivery] = self.check()
        self.assertEqual((delivery["status"], delivery["delivery_id"]), ("ok", self.delivery_id))
        dorade_line, flour_line = delivery["lines"]
        self.assertEqual((dorade_line["sensitive"], flour_line["sensitive"]), (True, False))
        self.assertEqual([(row["lot_id"], row["how"]) for row in dorade_line["lots"]], [(str(lot.id), "auto")])
        self.assertIn("lot_code", dorade_line["lots"][0]["reasons"])
        self.assertEqual([row["invoice_number"] for row in delivery["receipt"]["invoices"]], ["F-77"])

    def test_sensitive_line_without_photo_until_explained(self):
        receipt = self.receipt((self.dorade, {}), (self.flour, {}))
        [delivery] = self.check()
        line_id = str(receipt.lines.get(supplier_product=self.dorade).id)
        self.assertEqual(delivery["exceptions"], [{"kind": "missing_photo", "line_id": line_id}])

        response = self.client.post(f"{URL}lines/{line_id}/", {"site": str(self.site.id), "reason": "non_conformity", "note": "Plus en stock"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        [delivery] = self.check()
        self.assertEqual(delivery["status"], "ok")
        self.assertEqual(delivery["lines"][0]["resolution"]["reason"], "non_conformity")
        self.assertTrue(AuditLog.objects.filter(action="RECEPTION_CHECK_LINE_RESOLVED", object_id=line_id).exists())

    def test_photo_without_line_until_put_aside(self):
        self.receipt((self.flour, {}))
        salmon = self.photo("REC-2", product="Pavé de saumon")
        [delivery] = self.check()
        self.assertEqual(delivery["exceptions"], [{"kind": "photo_without_line", "lot_id": str(salmon.id)}])
        response = self.client.post(f"{URL}lots/{salmon.id}/", {"site": str(self.site.id), "action": "no_line"}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.check()[0]["status"], "ok")

    def test_two_lines_of_one_product_and_one_lot(self):
        self.receipt((self.dorade, {"qty": Decimal("3")}), (self.dorade, {"qty": Decimal("2")}))
        self.photo("REC-3")
        [delivery] = self.check()
        self.assertEqual(delivery["status"], "ok")
        self.assertEqual([line["resolution"] for line in delivery["lines"]][1], {"reason": "same_product", "auto": True})

    def test_doubtful_link_is_confirmed_with_one_tap(self):
        receipt = self.receipt((self.dorade, {}), (None, {"name": "Dorade grise entière"}))
        lot = self.photo("REC-4", product="Dorade")
        [delivery] = self.check()
        self.assertIn("doubtful", self.kinds(delivery))
        line_id = str(receipt.lines.get(supplier_product=self.dorade).id)
        response = self.client.post(f"{URL}lots/{lot.id}/", {"site": str(self.site.id), "action": "link", "line_id": line_id}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        [delivery] = self.check()
        linked = next(line for line in delivery["lines"] if line["id"] == line_id)
        self.assertEqual(linked["lots"][0]["how"], "confirmed")
        self.assertNotIn("doubtful", self.kinds(delivery))
        # M5: the confirmed link is a column; «not this line» or «reset» removes it.
        lot.refresh_from_db()
        self.assertEqual(str(lot.goods_receipt_line_id), line_id)
        self.client.post(f"{URL}lots/{lot.id}/", {"site": str(self.site.id), "action": "unlink", "line_id": line_id}, format="json")
        lot.refresh_from_db()
        self.assertIsNone(lot.goods_receipt_line_id)

    def test_m5_copy_from_payload(self):
        import importlib

        from django.apps import apps as django_apps

        migration = importlib.import_module("apps.traccia.migrations.0006_lot_goods_receipt_line")
        receipt = self.receipt((self.dorade, {}))
        line = receipt.lines.get()
        lot = self.photo("REC-9", product="Dorade")
        lot.ai_payload = {**(lot.ai_payload or {}), "reception_check": {"action": "link", "line_id": str(line.id)}}
        lot.save(update_fields=["ai_payload"])
        other = self.photo("REC-10", product="Dorade")
        other.ai_payload = {**(other.ai_payload or {}), "reception_check": {"action": "link", "line_id": "not-a-uuid"}}
        other.save(update_fields=["ai_payload"])
        migration.copy_from_payload(django_apps, None)
        lot.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(lot.goods_receipt_line_id, line.id)
        self.assertIsNone(other.goods_receipt_line_id)

    def test_product_of_the_label_model_links_purchases_and_kitchen(self):
        fiche = FicheProduct.objects.create(id=uuid.uuid4(), title="Poisson du jour")
        LabelProfile.objects.create(site=self.site, name="Poisson", template_type="VACUUM", shelf_life_value=2, shelf_life_unit="days",
                                    fiche_product=fiche, supplier_product=self.dorade)
        self.receipt((self.dorade, {}))
        lot = self.photo("REC-5", product="Filet")
        lot.fiche_product = fiche
        lot.save()
        [delivery] = self.check()
        self.assertEqual(delivery["status"], "ok")
        self.assertIn("product", delivery["lines"][0]["lots"][0]["reasons"])

    def test_labels_without_note_and_incomplete_lots(self):
        self.photo("REC-6", status=LotStatus.DRAFT)
        self.photo("REC-7", to_check=["dlc_date"])
        [delivery] = self.check()
        self.assertEqual(self.kinds(delivery), ["lot_incomplete", "lot_incomplete", "note_missing"])

    def test_lot_photographed_outside_a_delivery_joins_the_note_of_the_day_and_supplier(self):
        self.receipt((self.dorade, {"supplier_lot_code": "L9"}), phone=False)
        self.photo("REC-8", lot_code="L9", delivery=False, supplier="PECHERIE DU PORT")
        [delivery] = self.check()
        self.assertEqual((delivery["status"], len(delivery["lots"])), ("ok", 1))

    def test_traced_categories_are_a_setting_of_the_establishment(self):
        self.org.settings = {"traceability_sensitive_categories": ["bof"]}
        self.org.save()
        self.receipt((self.dorade, {}))
        self.assertEqual(self.check()[0]["status"], "ok")
        self.dorade.traceability_flag = True  # marked one by one
        self.dorade.save()
        self.assertEqual(self.kinds(self.check()[0]), ["missing_photo"])

    def test_other_organization_and_old_deliveries_are_not_shown(self):
        other = Site.objects.create(organization=Organization.objects.create(name="Autre", slug="autre"), name="X", code="X")
        self.assertEqual(self.client.get(URL, {"site": str(other.id)}).status_code, 400)
        receipt = self.receipt((self.dorade, {}), phone=False)
        GoodsReceipt.objects.filter(id=receipt.id).update(received_at=timezone.now() - timedelta(days=10))
        self.assertEqual(self.check(), [])
        self.assertEqual(self.client.get(URL, {"site": str(self.site.id), "date_from": "2026-01-01", "date_to": "2026-12-31"}).status_code, 400)
