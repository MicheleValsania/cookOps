import shutil
import tempfile
import zlib
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.catalog.models import Supplier
from apps.core.models import Site
from apps.integration.models import IntegrationDocument
from apps.integration.services.einvoice import (
    EInvoiceError,
    extract_structured_invoice,
    find_invoice_xml,
)
from apps.purchasing.models import Invoice

CII_INVOICE = b"""<?xml version="1.0" encoding="UTF-8"?>
<!-- A long producer comment can precede the root element. -->
<rsm:CrossIndustryInvoice
    xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
    xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
    xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocumentContext>
    <ram:GuidelineSpecifiedDocumentContextParameter><ram:ID>urn:cen.eu:en16931:2017</ram:ID></ram:GuidelineSpecifiedDocumentContextParameter>
  </rsm:ExchangedDocumentContext>
  <rsm:ExchangedDocument>
    <ram:ID>FAC-2026-1022</ram:ID>
    <ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">20261203</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:AssociatedDocumentLineDocument><ram:LineID>1</ram:LineID></ram:AssociatedDocumentLineDocument>
      <ram:SpecifiedTradeProduct>
        <ram:GlobalID schemeID="0160">3228020160116</ram:GlobalID>
        <ram:SellerAssignedID>0261249</ram:SellerAssignedID>
        <ram:Name>BEURRE DOUX 82% PLAQUE 1KG PRESIDENT</ram:Name>
      </ram:SpecifiedTradeProduct>
      <ram:SpecifiedLineTradeAgreement>
        <ram:NetPriceProductTradePrice><ram:ChargeAmount>11.50</ram:ChargeAmount></ram:NetPriceProductTradePrice>
      </ram:SpecifiedLineTradeAgreement>
      <ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="C62">4</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
      <ram:SpecifiedLineTradeSettlement>
        <ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>5.5</ram:RateApplicablePercent></ram:ApplicableTradeTax>
        <ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>46.00</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation>
      </ram:SpecifiedLineTradeSettlement>
    </ram:IncludedSupplyChainTradeLineItem>
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:AssociatedDocumentLineDocument><ram:LineID>2</ram:LineID></ram:AssociatedDocumentLineDocument>
      <ram:SpecifiedTradeProduct>
        <ram:SellerAssignedID>0455010</ram:SellerAssignedID>
        <ram:Name>DOS DE CABILLAUD SANS PEAU</ram:Name>
      </ram:SpecifiedTradeProduct>
      <ram:SpecifiedLineTradeAgreement>
        <ram:NetPriceProductTradePrice><ram:ChargeAmount>2.29</ram:ChargeAmount><ram:BasisQuantity unitCode="KGM">0.1</ram:BasisQuantity></ram:NetPriceProductTradePrice>
      </ram:SpecifiedLineTradeAgreement>
      <ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="KGM">3.250</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
      <ram:SpecifiedLineTradeSettlement>
        <ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>S</ram:CategoryCode><ram:RateApplicablePercent>5.5</ram:RateApplicablePercent></ram:ApplicableTradeTax>
        <ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>74.43</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation>
      </ram:SpecifiedLineTradeSettlement>
    </ram:IncludedSupplyChainTradeLineItem>
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty>
        <ram:Name>METRO France</ram:Name>
        <ram:SpecifiedLegalOrganization><ram:ID schemeID="0002">399315613</ram:ID></ram:SpecifiedLegalOrganization>
        <ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">FR52399315613</ram:ID></ram:SpecifiedTaxRegistration>
      </ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>Camping Les Tournels</ram:Name></ram:BuyerTradeParty>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery>
      <ram:DespatchAdviceReferencedDocument><ram:IssuerAssignedID>BL-88123</ram:IssuerAssignedID></ram:DespatchAdviceReferencedDocument>
    </ram:ApplicableHeaderTradeDelivery>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradePaymentTerms><ram:DueDateDateTime><udt:DateTimeString format="102">20270102</udt:DateTimeString></ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:LineTotalAmount>120.43</ram:LineTotalAmount>
        <ram:TaxBasisTotalAmount>120.43</ram:TaxBasisTotalAmount>
        <ram:TaxTotalAmount currencyID="EUR">6.62</ram:TaxTotalAmount>
        <ram:GrandTotalAmount>127.05</ram:GrandTotalAmount>
        <ram:DuePayableAmount>127.05</ram:DuePayableAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>
"""

UBL_CREDIT_NOTE = b"""<?xml version="1.0" encoding="UTF-8"?>
<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
    xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
    xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>AV-2026-077</cbc:ID>
  <cbc:IssueDate>2026-12-04</cbc:IssueDate>
  <cbc:CreditNoteTypeCode>381</cbc:CreditNoteTypeCode>
  <cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PartyName><cbc:Name>SAS LA POISSONNERIE</cbc:Name></cac:PartyName>
    <cac:PartyTaxScheme><cbc:CompanyID>FR86498489459</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:TaxTotal><cbc:TaxAmount currencyID="EUR">1.10</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:TaxExclusiveAmount currencyID="EUR">20.00</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="EUR">21.10</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="EUR">21.10</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
  <cac:CreditNoteLine>
    <cbc:ID>1</cbc:ID>
    <cbc:CreditedQuantity unitCode="KGM">1</cbc:CreditedQuantity>
    <cbc:LineExtensionAmount currencyID="EUR">20.00</cbc:LineExtensionAmount>
    <cac:Item>
      <cbc:Name>LOUP DE MER 600/800</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>LDM68</cbc:ID></cac:SellersItemIdentification>
      <cac:ClassifiedTaxCategory><cbc:ID>S</cbc:ID><cbc:Percent>5.5</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory>
    </cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="EUR">20.00</cbc:PriceAmount></cac:Price>
  </cac:CreditNoteLine>
</CreditNote>
"""


def facturx_pdf(xml_bytes: bytes) -> bytes:
    """Minimal PDF with the invoice XML as a Flate-compressed embedded file, like Factur-X."""
    compressed = zlib.compress(xml_bytes)
    page = b"BT /F1 12 Tf 72 712 Td (Facture) Tj ET"
    return (
        b"%PDF-1.7\n"
        + b"1 0 obj\n<</Length " + str(len(page)).encode() + b">>\nstream\n" + page + b"\nendstream\nendobj\n"
        + b"2 0 obj\n<</Type /EmbeddedFile /Subtype /text#2fxml /Filter /FlateDecode /Length "
        + str(len(compressed)).encode()
        + b">>\nstream\n" + compressed + b"\nendstream\nendobj\n"
        + b"3 0 obj\n<</Type /Filespec /F (factur-x.xml) /EF <</F 2 0 R>> /AFRelationship /Data>>\nendobj\n"
        + b"%%EOF\n"
    )


class EInvoiceParserTests(SimpleTestCase):
    def test_cii_invoice_lines_keep_codes_units_and_net_prices(self):
        parsed = extract_structured_invoice(CII_INVOICE)

        self.assertEqual(parsed.syntax, "CII")
        payload = parsed.payload
        self.assertEqual(payload["invoice_number"], "FAC-2026-1022")
        self.assertEqual(payload["invoice_date"], "2026-12-03")
        self.assertEqual(payload["due_date"], "2027-01-02")
        self.assertEqual(payload["supplier_name"], "METRO France")
        self.assertEqual(payload["supplier_vat"], "FR52399315613")
        self.assertEqual(payload["delivery_note_number"], "BL-88123")
        self.assertEqual((payload["total_ht"], payload["vat_amount"], payload["total_amount"]), ("120.43", "6.62", "127.05"))
        self.assertEqual(payload["metadata"]["document_kind"], "invoice")
        self.assertEqual(payload["metadata"]["supplier_siren"], "399315613")

        butter, cod = payload["lines"]
        self.assertEqual(
            (butter["supplier_code"], butter["qty_value"], butter["qty_unit"], butter["unit_price"], butter["line_total"]),
            ("0261249", "4.000", "pc", "11.5000", "46.0000"),
        )
        self.assertEqual(butter["vat_rate"], "5.50")
        self.assertEqual(butter["note"], "GTIN 3228020160116")
        # Price given per 0.1 kg is brought back to EUR/kg.
        self.assertEqual((cod["qty_value"], cod["qty_unit"], cod["unit_price"]), ("3.250", "kg", "22.9000"))

    def test_ubl_credit_note_is_negative_and_marked(self):
        parsed = extract_structured_invoice(UBL_CREDIT_NOTE)

        payload = parsed.payload
        self.assertEqual(parsed.syntax, "UBL")
        self.assertEqual(payload["metadata"]["document_kind"], "credit_note")
        self.assertEqual(payload["total_ht"], "-20.00")
        line = payload["lines"][0]
        self.assertEqual((line["supplier_code"], line["qty_value"], line["qty_unit"]), ("LDM68", "-1.000", "kg"))
        self.assertEqual((line["unit_price"], line["line_total"]), ("20.0000", "-20.0000"))

    def test_factur_x_pdf_embedded_xml_is_found(self):
        pdf = facturx_pdf(CII_INVOICE)
        self.assertEqual(find_invoice_xml(pdf).strip(), CII_INVOICE.strip())
        self.assertEqual(extract_structured_invoice(pdf).payload["invoice_number"], "FAC-2026-1022")

    def test_files_without_structured_invoice_return_none(self):
        self.assertIsNone(extract_structured_invoice(b"%PDF-1.4\n1 0 obj\n<<>>\nstream\nabc\nendstream\n%%EOF"))
        self.assertIsNone(extract_structured_invoice(b"\x89PNG\r\n\x1a\n"))
        self.assertIsNone(extract_structured_invoice(b"<?xml version='1.0'?><order xmlns='urn:x'/>"))

    def test_unsafe_or_broken_xml_is_rejected(self):
        with_doctype = CII_INVOICE.replace(
            b'<?xml version="1.0" encoding="UTF-8"?>',
            b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>',
        )
        with self.assertRaises(EInvoiceError):
            extract_structured_invoice(with_doctype)
        with self.assertRaises(EInvoiceError):
            extract_structured_invoice(CII_INVOICE[:-200])

    def test_unknown_units_are_reported(self):
        parsed = extract_structured_invoice(CII_INVOICE.replace(b'unitCode="C62">4', b'unitCode="ZZZ">4'))
        self.assertEqual(parsed.payload["lines"][0]["qty_unit"], "pc")
        self.assertIn("ZZZ", parsed.payload["metadata"]["warnings"][0])


class EInvoiceDocumentFlowTests(APITestCase):
    def setUp(self):
        media_root = tempfile.mkdtemp(prefix="einvoice-tests-")
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        media_override = override_settings(MEDIA_ROOT=media_root)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Tournels", code="TOURNELS-EINV")
        self.metro = Supplier.objects.create(name="METRO France", vat_number="FR 52 399315613")

    def _document(self, filename: str, content: bytes, content_type: str):
        return IntegrationDocument.objects.create(
            site=self.site,
            document_type="invoice",
            source="upload",
            filename=filename,
            content_type=content_type,
            file=SimpleUploadedFile(filename, content, content_type=content_type),
        )

    def test_factur_x_upload_is_read_without_ai_and_ingested(self):
        document = self._document("metro-FAC-2026-1022.pdf", facturx_pdf(CII_INVOICE), "application/pdf")

        extraction = self.client.post(f"/api/v1/integration/documents/{document.id}/extract-claude/", {}, format="json")

        self.assertEqual(extraction.status_code, status.HTTP_201_CREATED, extraction.content)
        data = extraction.json()
        self.assertEqual((data["extractor_name"], data["status"]), ("einvoice", "succeeded"))

        ingest = self.client.post(
            f"/api/v1/integration/documents/{document.id}/ingest/",
            {"extraction_id": data["id"], "target": "invoice", "idempotency_key": "einv-1022"},
            format="json",
        )
        self.assertEqual(ingest.status_code, status.HTTP_201_CREATED, ingest.content)
        invoice = Invoice.objects.get(invoice_number="FAC-2026-1022")
        self.assertEqual(invoice.supplier_id, self.metro.id)
        lines = {line.supplier_code: line for line in invoice.lines.all()}
        self.assertEqual(lines["0261249"].line_total, Decimal("46.0000"))
        self.assertEqual((lines["0455010"].qty_value, lines["0455010"].qty_unit), (Decimal("3.250"), "kg"))

    def test_unreadable_structured_invoice_fails_explicitly(self):
        document = self._document("broken.xml", CII_INVOICE[:-200], "application/xml")

        response = self.client.post(f"/api/v1/integration/documents/{document.id}/extract-claude/", {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Fattura elettronica non leggibile", response.json()["detail"])
