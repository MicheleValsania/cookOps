from decimal import Decimal
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.integration.models import DocumentExtraction, IntegrationDocument, IntegrationImportBatch
from apps.inventory.models import InventoryMovement
from apps.purchasing.models import GoodsReceipt, Invoice, InvoiceLine


class IntegrationIngestApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Ingest Site", code="SITE-INGEST")
        self.supplier = Supplier.objects.create(name="Ingest Supplier")

    def test_ingest_goods_receipt_from_extraction_returns_201(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="goods_receipt",
            source="api",
            filename="bl-ocr-001.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="ocr-engine",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "delivery_note_number": "BL-OCR-001",
                "received_at": "2026-02-27T10:00:00Z",
                "metadata": {"source": "ocr"},
                "lines": [{"raw_product_name": "Tomato", "qty_value": "3.000", "qty_unit": "kg"}],
            },
        )

        payload = {
            "extraction_id": str(extraction.id),
            "idempotency_key": "ocr-gr-001",
        }

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(GoodsReceipt.objects.count(), 1)
        self.assertEqual(
            IntegrationImportBatch.objects.filter(source="ocr", import_type="goods_receipt", idempotency_key="ocr-gr-001").count(),
            1,
        )

    def test_ingest_goods_receipt_is_idempotent(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="goods_receipt",
            source="api",
            filename="bl-ocr-002.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="ocr-engine",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "delivery_note_number": "BL-OCR-002",
                "received_at": "2026-02-27T10:00:00Z",
                "metadata": {},
                "lines": [{"raw_product_name": "Onion", "qty_value": "1.000", "qty_unit": "kg"}],
            },
        )
        payload = {"extraction_id": str(extraction.id), "idempotency_key": "ocr-gr-002"}

        first = self.client.post(f"/api/v1/integration/documents/{document.id}/ingest/", payload, format="json")
        second = self.client.post(f"/api/v1/integration/documents/{document.id}/ingest/", payload, format="json")

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(GoodsReceipt.objects.count(), 1)

    def test_ingest_requires_succeeded_extraction(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="goods_receipt",
            source="api",
            filename="bl-ocr-003.json",
            status="processing",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="ocr-engine",
            status="pending",
            normalized_payload={"dummy": True},
        )

        payload = {"extraction_id": str(extraction.id), "idempotency_key": "ocr-gr-003"}
        response = self.client.post(f"/api/v1/integration/documents/{document.id}/ingest/", payload, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()["code"], "validation_error")
        self.assertIn("extraction_id", response.json()["field_errors"])

    def test_ingest_invoice_normalizes_alias_fields(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-ocr-001.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "document_number": "FCL-ALIAS-001",
                "document_date": "2026-03-01",
                "currency": "EUR",
                "total_amount": "123.45",
                "lines": [
                    {
                        "description": "Tomato",
                        "quantity": "2,500",
                        "unit": "kg",
                        "price": "4,20",
                        "total": "10,50",
                        "tva": "5,5",
                    }
                ],
            },
        )

        payload = {
            "extraction_id": str(extraction.id),
            "idempotency_key": "ocr-inv-alias-001",
            "target": "invoice",
        }

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Invoice.objects.count(), 1)
        line = Invoice.objects.first().lines.first()
        self.assertEqual(str(line.qty_value), "2.500")
        self.assertEqual(line.qty_unit, "kg")

    def test_ingest_auto_resolves_supplier_from_extraction_name_and_vat(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="goods_receipt",
            source="api",
            filename="bl-ocr-auto-supplier.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": None,
                "supplier_name": "Auto Supplier OCR",
                "supplier_vat": "FR12 345 678 901",
                "delivery_note_number": "BL-AUTO-001",
                "received_at": "2026-03-03T10:00:00Z",
                "lines": [{"raw_product_name": "Milk", "qty_value": "1.000", "qty_unit": "l"}],
            },
        )

        payload = {
            "extraction_id": str(extraction.id),
            "idempotency_key": "ocr-gr-auto-supplier-001",
            "target": "goods_receipt",
        }

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            payload,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        receipt = GoodsReceipt.objects.get(delivery_note_number="BL-AUTO-001")
        self.assertEqual(receipt.supplier.name, "Auto Supplier OCR")

    def test_ingest_auto_resolves_supplier_from_normalized_name(self):
        canonical_supplier = Supplier.objects.create(name="ATSCASH")
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="goods_receipt",
            source="api",
            filename="bl-ocr-normalized-supplier.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": None,
                "supplier_name": "ATS CASH",
                "delivery_note_number": "BL-AUTO-002",
                "received_at": "2026-03-03T10:00:00Z",
                "lines": [{"raw_product_name": "Milk", "qty_value": "1.000", "qty_unit": "l"}],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-gr-auto-supplier-002",
                "target": "goods_receipt",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        receipt = GoodsReceipt.objects.get(delivery_note_number="BL-AUTO-002")
        self.assertEqual(receipt.supplier_id, canonical_supplier.id)

    def test_ingest_invoice_preserves_existing_supplier_product_uom_over_packaging_name(self):
        product = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="5KG RIZ BASMATI DAAWAT",
            supplier_sku="008534",
            uom="pc",
        )
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-ocr-history-uom.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-HISTORY-001",
                "invoice_date": "2026-03-05",
                "lines": [
                    {
                        "supplier_code": "008534",
                        "raw_product_name": "5KG RIZ BASMATI DAAWAT",
                        "qty_value": "1.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-history-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        product.refresh_from_db()
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-HISTORY-001")
        self.assertEqual(line.supplier_product_id, product.id)
        self.assertEqual(line.qty_unit, "pc")
        self.assertEqual(product.uom, "pc")

    def test_ingest_invoice_keeps_existing_packaging_uom_when_name_prefix_disagrees(self):
        product = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="700ML SAUCE SOJA SUCREE HEALTHYBOY",
            supplier_sku="008204",
            uom="pc",
            pack_qty="700.000",
        )
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-ocr-history-uom-2.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-HISTORY-002",
                "invoice_date": "2026-03-06",
                "lines": [
                    {
                        "supplier_code": "008204",
                        "raw_product_name": "700ML SAUCE SOJA SUCREE HEALTHYBOY",
                        "qty_value": "3.000",
                        "qty_unit": "ml",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-history-002",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        product.refresh_from_db()
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-HISTORY-002")
        self.assertEqual(line.qty_unit, "pc")
        self.assertEqual(product.uom, "pc")

    def test_ingest_invoice_backfills_supplier_code_from_matched_product_name(self):
        product = SupplierProduct.objects.create(
            supplier=self.supplier,
            name="CREME TENUE FOISONNEMENT 35% DEBIC (Poche=5L)",
            supplier_sku="0261249",
            uom="l",
        )
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-ocr-missing-code.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-MISSING-CODE-001",
                "invoice_date": "2026-04-14",
                "lines": [
                    {
                        "raw_product_name": "CREME TENUE FOISONNEMENT 35% DEBIC (Poche=5L)",
                        "qty_value": "10.000",
                        "qty_unit": "l",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-missing-code-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-MISSING-CODE-001")
        movement = InventoryMovement.objects.get(ref_type="invoice_line_fallback", ref_id=str(line.id))
        self.assertEqual(line.supplier_product_id, product.id)
        self.assertEqual(line.supplier_code, "0261249")
        self.assertEqual(movement.supplier_code, "0261249")

    def test_ingest_invoice_marks_duplicate_even_with_different_filename(self):
        first_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="supplier-a.pdf",
            status="extracted",
        )
        first_extraction = DocumentExtraction.objects.create(
            document=first_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "FAC-2026-001",
                "invoice_date": "2026-03-10",
                "total_amount": "120.00",
                "lines": [
                    {
                        "raw_product_name": "Tomate",
                        "qty_value": "2.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )
        second_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="scan-renamed.pdf",
            status="extracted",
        )
        second_extraction = DocumentExtraction.objects.create(
            document=second_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "FAC-2026-001",
                "invoice_date": "2026-03-10",
                "total_amount": "120.00",
                "lines": [
                    {
                        "raw_product_name": "Tomate",
                        "qty_value": "2.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )

        first = self.client.post(
            f"/api/v1/integration/documents/{first_document.id}/ingest/",
            {"extraction_id": str(first_extraction.id), "idempotency_key": "dup-file-1", "target": "invoice"},
            format="json",
        )
        second = self.client.post(
            f"/api/v1/integration/documents/{second_document.id}/ingest/",
            {"extraction_id": str(second_extraction.id), "idempotency_key": "dup-file-2", "target": "invoice"},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(Invoice.objects.count(), 1)
        second_document.refresh_from_db()
        self.assertEqual(second_document.status, "archived_duplicate")
        self.assertEqual(second_document.metadata["duplicate"]["reason"], "invoice_number_normalized")

    def test_ingest_invoice_same_number_from_other_supplier_is_not_marked_duplicate(self):
        # Same invoice number + same supplier is the same invoice (unique constraint);
        # the same number issued by another supplier must create a new invoice.
        other_supplier = Supplier.objects.create(name="Other Supplier")
        first_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="supplier-a.pdf",
            status="extracted",
        )
        first_extraction = DocumentExtraction.objects.create(
            document=first_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "FAC-2026-XYZ",
                "invoice_date": "2026-03-10",
                "total_amount": "120.00",
                "lines": [
                    {
                        "raw_product_name": "Tomate",
                        "qty_value": "2.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )
        self.client.post(
            f"/api/v1/integration/documents/{first_document.id}/ingest/",
            {"extraction_id": str(first_extraction.id), "idempotency_key": "dup-safe-1", "target": "invoice"},
            format="json",
        )

        second_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="supplier-b.pdf",
            status="extracted",
        )
        second_extraction = DocumentExtraction.objects.create(
            document=second_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(other_supplier.id),
                "invoice_number": "FAC-2026-XYZ",
                "invoice_date": "2026-03-11",
                "total_amount": "189.00",
                "lines": [
                    {
                        "raw_product_name": "Tomate",
                        "qty_value": "3.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{second_document.id}/ingest/",
            {"extraction_id": str(second_extraction.id), "idempotency_key": "dup-safe-2", "target": "invoice"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        second_document.refresh_from_db()
        self.assertEqual(second_document.status, "extracted")
        self.assertNotIn("duplicate", second_document.metadata)

    def test_ingest_invoice_content_match_without_strong_key_is_not_marked_duplicate(self):
        first_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="ocr-a.pdf",
            status="extracted",
        )
        first_extraction = DocumentExtraction.objects.create(
            document=first_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "FA-7781",
                "invoice_date": "2026-03-12",
                "total_amount": "238.50",
                "total_ht": "220.00",
                "lines": [
                    {
                        "supplier_code": "A100",
                        "raw_product_name": "Tomate ronde",
                        "qty_value": "4.000",
                        "qty_unit": "kg",
                        "unit_price": "2.50",
                    },
                    {
                        "supplier_code": "B200",
                        "raw_product_name": "Mozzarella",
                        "qty_value": "3.000",
                        "qty_unit": "pc",
                        "unit_price": "70.00",
                    },
                ],
            },
        )
        second_document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="ocr-b.pdf",
            status="extracted",
        )
        second_extraction = DocumentExtraction.objects.create(
            document=second_document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "FA 778I",
                "invoice_date": "2026-03-12",
                "total_amount": "238,50",
                "total_ht": "220,00",
                "lines": [
                    {
                        "supplier_code": "B200",
                        "raw_product_name": "Mozzarella",
                        "qty_value": "3.000",
                        "qty_unit": "pc",
                        "unit_price": "70.00",
                    },
                    {
                        "supplier_code": "A100",
                        "raw_product_name": "Tomate ronde",
                        "qty_value": "4.000",
                        "qty_unit": "kg",
                        "unit_price": "2.50",
                    },
                ],
            },
        )

        first = self.client.post(
            f"/api/v1/integration/documents/{first_document.id}/ingest/",
            {"extraction_id": str(first_extraction.id), "idempotency_key": "dup-semantic-1", "target": "invoice"},
            format="json",
        )
        second = self.client.post(
            f"/api/v1/integration/documents/{second_document.id}/ingest/",
            {"extraction_id": str(second_extraction.id), "idempotency_key": "dup-semantic-2", "target": "invoice"},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Invoice.objects.count(), 2)
        second_document.refresh_from_db()
        self.assertEqual(second_document.status, "extracted")
        self.assertNotIn("duplicate", second_document.metadata)

    def test_ingest_invoice_keeps_standard_packaged_products_as_pieces(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-sriracha.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-SRIRACHA-001",
                "invoice_date": "2026-03-14",
                "lines": [
                    {
                        "supplier_code": "SRI-455",
                        "raw_product_name": "455ML SAUCE SRIRACHA MAYO THAI DANCER",
                        "qty_value": "1.000",
                        "qty_unit": "pc",
                        "product_category": "epicerie",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-sriracha-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-SRIRACHA-001")
        self.assertEqual(str(line.qty_value), "1.000")
        self.assertEqual(line.qty_unit, "pc")
        self.assertEqual(line.supplier_product.uom, "pc")
        self.assertEqual(str(line.supplier_product.pack_qty), "455.000")
        self.assertEqual(line.supplier_product.metadata.get("pack_uom"), "ml")

    def test_ingest_invoice_keeps_variable_weight_products_in_real_unit(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-viande.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-VIANDE-001",
                "invoice_date": "2026-03-15",
                "lines": [
                    {
                        "supplier_code": "MEAT-1",
                        "raw_product_name": "1KG ENTRECOTE BOEUF",
                        "qty_value": "2.000",
                        "qty_unit": "pc",
                        "product_category": "viande",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-viande-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-VIANDE-001")
        self.assertEqual(str(line.qty_value), "2.000")
        self.assertEqual(line.qty_unit, "kg")

    def test_ingest_invoice_infers_surgeles_category_from_product_name(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-surgeles.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-SURGELES-001",
                "invoice_date": "2026-03-16",
                "lines": [
                    {
                        "supplier_code": "SURG-1",
                        "raw_product_name": "CREVETTES SURGELEES IQF",
                        "qty_value": "2.000",
                        "qty_unit": "kg",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-surgeles-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-SURGELES-001")
        self.assertEqual(line.supplier_product.category, "surgeles")

    def test_ingest_invoice_infers_glaces_category_before_surgeles(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="inv-glaces.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-GLACES-001",
                "invoice_date": "2026-03-17",
                "lines": [
                    {
                        "supplier_code": "GLACE-1",
                        "raw_product_name": "5L GLACE CHOCOLAT SURGELEE",
                        "qty_value": "1.000",
                        "qty_unit": "pc",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-inv-glaces-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-GLACES-001")
        self.assertEqual(line.supplier_product.category, "glaces")

    def test_ingest_credit_note_creates_out_inventory_movement(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="avoir-ocr-001.json",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "AV-2026-001",
                "invoice_date": "2026-04-20",
                "total_amount": "-328.11",
                "total_ht": "-311.00",
                "vat_amount": "-17.11",
                "metadata": {"document_kind": "credit_note"},
                "lines": [
                    {
                        "supplier_code": "0000050.001",
                        "raw_product_name": "Avoir commercial",
                        "qty_value": "-1.000",
                        "qty_unit": "pc",
                        "unit_price": "311.0000",
                        "line_total": "-311.0000",
                        "vat_rate": "5.50",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-credit-note-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        invoice = Invoice.objects.get(invoice_number="AV-2026-001")
        line = invoice.lines.get()
        movement = InventoryMovement.objects.get(ref_type="invoice_line_fallback", ref_id=str(line.id))
        self.assertEqual(str(line.qty_value), "-1.000")
        self.assertEqual(movement.movement_type, "OUT")
        self.assertEqual(str(movement.qty_value), "1.000")
        self.assertEqual(movement.qty_unit, "pc")
        self.assertEqual(invoice.metadata.get("document_kind"), "credit_note")

    def test_ingest_infers_credit_note_metadata_from_negative_totals(self):
        document = IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="api",
            filename="gineys-avoir-03527411.pdf",
            status="extracted",
        )
        extraction = DocumentExtraction.objects.create(
            document=document,
            extractor_name="claude",
            status="succeeded",
            normalized_payload={
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "03527411",
                "invoice_date": "2026-03-26",
                "total_amount": "-328.11",
                "total_ht": "-311.00",
                "vat_amount": "-17.11",
                "lines": [
                    {
                        "supplier_code": "0000050.001",
                        "raw_product_name": "Avoir commercial",
                        "qty_value": "-1.000",
                        "qty_unit": "pc",
                        "unit_price": "311.0000",
                        "line_total": "-311.0000",
                    }
                ],
            },
        )

        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {
                "extraction_id": str(extraction.id),
                "idempotency_key": "ocr-credit-note-infer-001",
                "target": "invoice",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        invoice = Invoice.objects.get(invoice_number="03527411")
        self.assertEqual(invoice.metadata.get("document_kind"), "credit_note")


class PurchaseLineAmountsIngestTests(APITestCase):
    """Fixed after the tartare of 18/12/2026: 10 x 170 g at 3.75 became 1 700 g at 3.75 (6 375 EUR)."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Jardin des Tests", code="SITE-AMOUNTS")
        self.supplier = Supplier.objects.create(name="Grossiste Test")

    def _ingest(self, payload, key):
        document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="api", filename=f"{key}.json", status="extracted"
        )
        extraction = DocumentExtraction.objects.create(
            document=document, extractor_name="claude", status="succeeded", normalized_payload=payload
        )
        return self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": str(extraction.id), "idempotency_key": key, "target": "invoice"},
            format="json",
        )

    def test_weighed_portions_keep_the_invoiced_amount(self):
        response = self._ingest(
            {
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-PORTIONS-1",
                "invoice_date": "2026-10-27",
                "lines": [
                    {
                        "supplier_code": "TART-1",
                        "raw_product_name": "170G TARTARE BOEUF",
                        "product_category": "viande",
                        "qty_value": "10.000",
                        "qty_unit": "pc",
                        "unit_price": "3.75",
                        "line_total": "37.50",
                    }
                ],
            },
            "inv-portions-1",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        line = InvoiceLine.objects.get(invoice__invoice_number="INV-PORTIONS-1")
        self.assertEqual(line.qty_unit, "kg")
        self.assertEqual(str(line.qty_value), "1.700")
        self.assertAlmostEqual(float(line.qty_value * line.unit_price), 37.50, places=2)
        self.assertEqual(line.supplier_product.uom, "kg")

    def test_other_charges_and_vat_table_are_kept_with_the_invoice(self):
        response = self._ingest(
            {
                "site": str(self.site.id),
                "supplier": str(self.supplier.id),
                "invoice_number": "INV-CHARGES-1",
                "invoice_date": "2026-10-27",
                "total_ht": "14.00",
                "other_charges": [{"label": "Frais admin", "amount": "2.00"}, {"label": "Emballage", "amount": "2.00"}],
                "vat_summary": [{"vat_rate": "5.5", "base_ht": "14.00", "vat_amount": "0.77"}],
                "lines": [{"raw_product_name": "1KG FARINE", "qty_value": "10", "qty_unit": "pc", "unit_price": "1", "line_total": "10"}],
            },
            "inv-charges-1",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        invoice = Invoice.objects.get(invoice_number="INV-CHARGES-1")
        self.assertEqual([c["label"] for c in invoice.metadata["other_charges"]], ["Frais admin", "Emballage"])
        self.assertEqual(invoice.metadata["vat_summary"][0]["vat_amount"], "0.77")
        self.assertEqual(invoice.metadata["total_ht"], "14.00")

    def test_the_restaurant_is_never_created_as_supplier(self):
        # ATS documents print no supplier: the only company name is the buyer's.
        response = self._ingest(
            {
                "site": str(self.site.id),
                "supplier_name": "EURL LE JARDIN DES TESTS / LA PAILLOTTE",
                "invoice_number": "INV-NO-SUPPLIER-1",
                "invoice_date": "2026-10-27",
                "lines": [{"raw_product_name": "1KG FARINE", "qty_value": "1", "qty_unit": "pc", "unit_price": "1", "line_total": "1"}],
            },
            "inv-no-supplier-1",
        )

        self.assertFalse(Supplier.objects.filter(name__icontains="JARDIN DES TESTS").exists())
        self.assertFalse(Invoice.objects.filter(invoice_number="INV-NO-SUPPLIER-1").exists())
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertEqual(response.data["code"], "supplier_missing")


class CustomerNumberMemoryTests(APITestCase):
    """ATS prints 'Code client 1466' and no supplier: chosen once, proposed the next times."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Jardin des Mémoires", code="SITE-MEMORY")
        self.ats = Supplier.objects.create(name="ATS")

    def _ingest(self, payload, key):
        document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="api", filename=f"{key}.pdf", status="extracted"
        )
        extraction = DocumentExtraction.objects.create(
            document=document, extractor_name="claude", status="succeeded", normalized_payload=payload
        )
        return self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": str(extraction.id), "idempotency_key": key, "target": "invoice"},
            format="json",
        )

    def _payload(self, number, **extra):
        return {
            "site": str(self.site.id),
            "supplier_name": "EURL LE JARDIN DES MÉMOIRES",
            "customer_number": "1466",
            "invoice_number": number,
            "invoice_date": "2026-10-27",
            "lines": [{"raw_product_name": "1KG FARINE", "qty_value": "1", "qty_unit": "pc", "unit_price": "1", "line_total": "1"}],
            **extra,
        }

    def test_first_choice_is_remembered_and_used_next_time(self):
        from apps.integration.services.supplier_memory import propose_supplier

        # Before: unknown number, the review asks for the supplier.
        self.assertEqual(self._ingest(self._payload("C-1"), "mem-1").status_code, status.HTTP_400_BAD_REQUEST)
        # The chef picks ATS once.
        first = self._ingest(self._payload("C-1", supplier=str(self.ats.id)), "mem-2")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        self.ats.refresh_from_db()
        self.assertEqual(self.ats.metadata["customer_numbers"], ["1466"])
        # Next document: proposed in the review, and recorded with ATS without choosing.
        proposed = propose_supplier(self._payload("C-2"), self.ats.organization_id, lambda name: "MEMOIRES" in name.upper() or "MÉMOIRES" in name.upper())
        self.assertEqual((proposed["supplier"], proposed["supplier_source"]), (str(self.ats.id), "customer_number"))
        second = self._ingest(self._payload("C-2"), "mem-3")
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)
        self.assertEqual(Invoice.objects.get(invoice_number="C-2").supplier_id, self.ats.id)

    def test_a_printed_supplier_is_never_replaced(self):
        from apps.integration.services.supplier_memory import propose_supplier

        self.ats.metadata = {"customer_numbers": ["1466"]}
        self.ats.save()
        payload = self._payload("C-3", supplier_name="Sysco France")
        self.assertNotIn("supplier", propose_supplier(payload, self.ats.organization_id))

    def test_an_ambiguous_number_proposes_nothing(self):
        from apps.integration.services.supplier_memory import supplier_for_customer_number

        self.ats.metadata = {"customer_numbers": ["1466"]}
        self.ats.save()
        Supplier.objects.create(name="Autre", metadata={"customer_numbers": ["1466"]})
        self.assertIsNone(supplier_for_customer_number(self.ats.organization_id, "1466"))


class RecordSameDocumentAgainTests(APITestCase):
    """Recording a document again (new extraction, corrections) replaces its invoice; it is not its own duplicate."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Site Again", code="SITE-AGAIN")
        self.supplier = Supplier.objects.create(name="ATS Again")
        self.document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="api", filename="cmd.pdf", status="extracted"
        )

    def _record(self, qty, key):
        payload = {
            "site": str(self.site.id),
            "supplier": str(self.supplier.id),
            "invoice_number": "17927003-902876",
            "invoice_date": "2026-10-22",
            "total_ht": str(qty),
            "lines": [{"raw_product_name": "5KG POLPA", "qty_value": str(qty), "qty_unit": "pc", "unit_price": "1", "line_total": str(qty)}],
        }
        extraction = DocumentExtraction.objects.create(
            document=self.document, extractor_name="claude", status="succeeded", normalized_payload=payload
        )
        return self.client.post(
            f"/api/v1/integration/documents/{self.document.id}/ingest/",
            {"extraction_id": str(extraction.id), "idempotency_key": key, "target": "invoice"},
            format="json",
        )

    def test_second_recording_replaces_the_first(self):
        first = self._record(20, "again-1")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED, first.data)
        second = self._record(19, "again-2")
        self.assertEqual(second.status_code, status.HTTP_201_CREATED, second.data)

        invoices = Invoice.objects.filter(invoice_number="17927003-902876")
        self.assertEqual(invoices.count(), 1)
        self.assertEqual(invoices.get().lines.get().qty_value, Decimal("19.000"))
        self.document.refresh_from_db()
        self.assertNotEqual(self.document.status, "archived_duplicate")
        self.assertNotIn("duplicate", self.document.metadata)
        self.assertEqual(self.document.metadata["ingest"]["record_id"], str(invoices.get().id))

    def test_refused_second_recording_keeps_the_first(self):
        self.assertEqual(self._record(20, "keep-1").status_code, status.HTTP_201_CREATED)
        from unittest.mock import patch

        from rest_framework.exceptions import ValidationError

        with patch("apps.integration.api.v1.views.InvoiceSerializer.save", side_effect=ValidationError({"lines": ["refused"]})):
            bad = self._record(19, "keep-2")
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST, bad.data)
        self.assertEqual(Invoice.objects.get(invoice_number="17927003-902876").lines.get().qty_value, Decimal("20.000"))


class SupplierNameAliasTests(APITestCase):
    """AEM invoices print the brand "ANGELA MARCO": chosen once as AEM, proposed as AEM the next times."""

    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Site Alias", code="SITE-ALIAS")
        self.aem = Supplier.objects.create(name="AEM")

    def _ingest(self, payload, key):
        document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="api", filename=f"{key}.pdf", status="extracted"
        )
        extraction = DocumentExtraction.objects.create(
            document=document, extractor_name="claude", status="succeeded", normalized_payload=payload
        )
        return self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": str(extraction.id), "idempotency_key": key, "target": "invoice"},
            format="json",
        )

    def _payload(self, number, **extra):
        return {
            "site": str(self.site.id),
            "supplier_name": "ANGELA MARCO",
            "invoice_number": number,
            "invoice_date": "2026-04-24",
            "lines": [{"raw_product_name": "TROFIE 1 kg", "qty_value": "3", "qty_unit": "kg", "unit_price": "5.89", "line_total": "17.67"}],
            **extra,
        }

    def test_chosen_once_then_proposed_and_recorded(self):
        from apps.integration.services.supplier_memory import propose_supplier

        # Before: unknown name, nothing proposed.
        self.assertNotIn("supplier", propose_supplier(self._payload("2606-1"), self.aem.organization_id))
        # The chef picks AEM; the review replaced the name with the supplier's, the read name is kept.
        chosen = self._payload("2606-1", supplier=str(self.aem.id), supplier_name="AEM", supplier_name_read="ANGELA MARCO")
        self.assertEqual(self._ingest(chosen, "alias-1").status_code, status.HTTP_201_CREATED)
        self.aem.refresh_from_db()
        self.assertEqual(self.aem.metadata["name_aliases"], ["ANGELAMARCO"])
        # Next document: proposed in the review, and recorded with AEM even without choosing (no new supplier).
        proposed = propose_supplier(self._payload("2606-2"), self.aem.organization_id)
        self.assertEqual((proposed["supplier"], proposed["supplier_source"]), (str(self.aem.id), "name_alias"))
        self.assertEqual(self._ingest(self._payload("2606-3"), "alias-2").status_code, status.HTTP_201_CREATED)
        self.assertEqual(Invoice.objects.get(invoice_number="2606-3").supplier_id, self.aem.id)
        self.assertEqual(Supplier.objects.filter(name__iexact="ANGELA MARCO").count(), 0)

    def test_read_name_taken_from_first_extraction_when_not_kept(self):
        payload = self._payload("2606-4")
        document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="api", filename="old.pdf", status="extracted"
        )
        DocumentExtraction.objects.create(document=document, extractor_name="claude", status="succeeded", normalized_payload=payload)
        corrected = DocumentExtraction.objects.create(
            document=document, extractor_name="manual", status="succeeded",
            normalized_payload={**payload, "supplier": str(self.aem.id), "supplier_name": "AEM"},
        )
        response = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": str(corrected.id), "idempotency_key": "alias-old", "target": "invoice"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.aem.refresh_from_db()
        self.assertEqual(self.aem.metadata["name_aliases"], ["ANGELAMARCO"])

    def test_same_name_as_supplier_is_not_an_alias(self):
        from apps.integration.services.supplier_memory import remember_name_alias

        self.assertFalse(remember_name_alias(self.aem, "aem"))
