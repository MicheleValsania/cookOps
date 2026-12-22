"""Reception from the phone: delivery note and label photos become CookOps documents and lots at once."""

import shutil
import tempfile
import uuid
from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.core.models import Organization, Site
from apps.integration.models import DocumentStatus, DocumentType, IntegrationDocument
from apps.integration.services.claude_extractor import ClaudeExtractionResult
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.models import FicheProduct, LabelProfile, Lot, LotStatus, MembershipRole
from apps.traccia.reception import match_fiche_product
from apps.traccia.tests.helpers import default_organization, grant, login

READER = "apps.integration.services.document_intake.run_claude_extraction"


def photo(color="white", name="photo.jpg"):
    out = BytesIO()
    Image.new("RGB", (60, 40), color).save(out, "JPEG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


def read_as(payload=None, *, failed=False):
    def reader(document):
        if failed:
            return ClaudeExtractionResult(status="failed", raw_payload={}, normalized_payload={}, error_message="AI down")
        return ClaudeExtractionResult(status="succeeded", raw_payload={}, normalized_payload=dict(payload or {}))

    return reader


class ReceptionTestCase(TestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.settings_override = override_settings(MEDIA_ROOT=self.media, GOOGLE_DRIVE_UPLOAD_FOLDER_ID="", RECEPTION_READ_INLINE=True)
        self.settings_override.enable()
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="REC", name="Réception centrale")
        self.client = APIClient()
        user = get_user_model().objects.create_user(username="magasinier", password="test123")
        grant(user, self.site, MembershipRole.OPERATOR)
        login(self.client, user)
        self.delivery_id = str(uuid.uuid4())

    def tearDown(self):
        self.settings_override.disable()
        shutil.rmtree(self.media, ignore_errors=True)

    def send_label(self, reader, *, client_ref="", delivery_id=None, file=None):
        with patch(READER, side_effect=reader), self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                "/api/traccia/reception/labels",
                {"site_code": "REC", "delivery_id": delivery_id or self.delivery_id, "client_ref": client_ref, "photo": file or photo()},
                format="multipart",
            )


class DeliveryNoteTests(ReceptionTestCase):
    def test_pages_become_one_goods_receipt_read_at_once(self):
        reader = read_as({"supplier_name": "Pêcherie du Port", "document_number": "BL-881"})
        with patch(READER, side_effect=reader), self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(
                "/api/traccia/reception/delivery-notes",
                {"site_code": "REC", "delivery_id": self.delivery_id, "client_ref": "note-1", "pages": [photo(), photo("gray")]},
                format="multipart",
            )
        self.assertEqual(resp.status_code, 201, resp.content)
        document = IntegrationDocument.objects.get(id=resp.json()["document_id"])
        self.assertEqual((document.document_type, document.site_id, document.content_type), (DocumentType.GOODS_RECEIPT, self.site.id, "application/pdf"))
        self.assertEqual((document.metadata["delivery_id"], document.metadata["page_count"]), (self.delivery_id, 2))
        self.assertEqual(document.status, DocumentStatus.EXTRACTED)
        with document.file.open("rb") as handle:
            self.assertTrue(handle.read(5).startswith(b"%PDF"))

        again = self.client.post(
            "/api/traccia/reception/delivery-notes",
            {"site_code": "REC", "delivery_id": self.delivery_id, "client_ref": "note-1", "pages": [photo()]},
            format="multipart",
        )
        self.assertEqual((again.status_code, again.json()["document_id"]), (200, str(document.id)))
        self.assertEqual(IntegrationDocument.objects.count(), 1)

    def test_a_note_without_readable_page_is_refused(self):
        resp = self.client.post(
            "/api/traccia/reception/delivery-notes",
            {"site_code": "REC", "delivery_id": self.delivery_id, "pages": [SimpleUploadedFile("a.jpg", b"not a photo", content_type="image/jpeg")]},
            format="multipart",
        )
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "invalid_photo"))
        resp = self.client.post("/api/traccia/reception/delivery-notes", {"site_code": "REC", "delivery_id": self.delivery_id}, format="multipart")
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "no_pages"))
        self.assertFalse(IntegrationDocument.objects.exists())


class LabelPhotoTests(ReceptionTestCase):
    def setUp(self):
        super().setUp()
        restaurant = Site.objects.create(organization=self.organization, code="JDP", name="Jardin")
        self.dorade = FicheProduct.objects.create(id=uuid.uuid4(), title="Dorade")
        LabelProfile.objects.create(site=restaurant, name="Dorade sous vide", template_type="VACUUM", shelf_life_value=3,
                                    shelf_life_unit="days", fiche_product=self.dorade)
        self.dlc = kitchen_today() + timedelta(days=4)
        self.label = {"supplier_name": "Pêcherie du Port", "supplier_lot_code": "l2607a", "dlc_date": self.dlc.isoformat(),
                      "product_guess": "Filets de dorade royale", "weight_value": "2,5", "weight_unit": "kg"}

    def test_photo_gives_a_lot_at_once_filled_by_the_reading(self):
        resp = self.send_label(read_as(self.label), client_ref="shot-1")
        self.assertEqual(resp.status_code, 201, resp.content)
        body = resp.json()
        lot = Lot.objects.get(id=body["lot_id"])
        self.assertEqual(body["internal_lot_code"], lot.internal_lot_code)
        self.assertTrue(lot.internal_lot_code.startswith("REC-"))
        self.assertEqual((lot.status, lot.supplier_lot_code, lot.dlc_date, lot.fiche_product_id), (LotStatus.ACTIVE, "L2607A", self.dlc, self.dorade.id))
        self.assertEqual((str(lot.quantity_value), lot.quantity_unit, lot.received_date), ("2.500", "kg", kitchen_today()))
        self.assertEqual(lot.ai_payload["source_document_id"], body["document_id"])
        self.assertEqual(lot.ai_payload["to_check"], [])
        self.assertTrue(lot.alerts.exists())
        document = IntegrationDocument.objects.get(id=body["document_id"])
        self.assertEqual((document.document_type, document.metadata["lot_id"]), (DocumentType.LABEL_CAPTURE, str(lot.id)))

        # Usable for labels of this product right away (FEFO search of the phone).
        search = self.client.get(f"/api/traccia/lots/active-search?site_code=REC&fiche_product={self.dorade.id}")
        self.assertEqual([row["internal_lot_code"] for row in search.json()], [lot.internal_lot_code])

        # Sent again by the offline queue: the same lot, no new one.
        again = self.send_label(read_as(self.label), client_ref="shot-1")
        self.assertEqual((again.status_code, again.json()["lot_id"]), (200, str(lot.id)))
        self.assertEqual(Lot.objects.count(), 1)

    def test_two_photos_of_one_lot_give_one_lot_with_both_photos(self):
        first = self.send_label(read_as(self.label)).json()
        second = self.send_label(read_as({**self.label, "supplier_lot_code": "L2607A "})).json()
        self.assertEqual(Lot.objects.count(), 1)
        lot = Lot.objects.get()
        self.assertEqual(lot.internal_lot_code, first["internal_lot_code"])
        self.assertEqual(lot.ai_payload["source_document_ids"], [first["document_id"], second["document_id"]])
        summary = self.client.get(f"/api/traccia/reception/delivery?site_code=REC&delivery_id={self.delivery_id}").json()
        self.assertEqual([row["internal_lot_code"] for row in summary["labels"]], [lot.internal_lot_code] * 2)
        self.assertEqual(summary["labels"][1]["merged_into"], lot.internal_lot_code)

    def test_missing_lot_number_or_date_is_to_check(self):
        lot_id = self.send_label(read_as({"product_guess": "Dorade"})).json()["lot_id"]
        lot = Lot.objects.get(id=lot_id)
        self.assertEqual((lot.status, lot.ai_payload["to_check"]), (LotStatus.ACTIVE, ["supplier_lot_code", "dlc_date"]))

    def test_failed_reading_keeps_a_provisional_lot(self):
        lot_id = self.send_label(read_as(failed=True)).json()["lot_id"]
        lot = Lot.objects.get(id=lot_id)
        self.assertEqual((lot.status, lot.ai_payload["reading"]), (LotStatus.DRAFT, "failed"))
        self.assertEqual(self.client.get("/api/traccia/lots/active-search?site_code=REC").json(), [])

    def test_site_of_another_organization_or_bad_delivery_is_refused(self):
        other = Organization.objects.create(name="Autre", slug="autre")
        Site.objects.create(organization=other, code="OTH", name="Autre")
        resp = self.client.post("/api/traccia/reception/labels", {"site_code": "OTH", "delivery_id": self.delivery_id, "photo": photo()}, format="multipart")
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "unknown_site"))
        resp = self.client.post("/api/traccia/reception/labels", {"site_code": "REC", "delivery_id": "x", "photo": photo()}, format="multipart")
        self.assertEqual((resp.status_code, resp.json()["code"]), (400, "invalid_delivery_id"))
        self.assertFalse(Lot.objects.exists())

    def test_unread_photo_is_read_by_the_cron(self):
        with override_settings(RECEPTION_READ_INLINE=False), self.captureOnCommitCallbacks(execute=False):
            resp = self.client.post("/api/traccia/reception/labels", {"site_code": "REC", "delivery_id": self.delivery_id, "photo": photo()}, format="multipart")
        document = IntegrationDocument.objects.get(id=resp.json()["document_id"])
        self.assertEqual(document.status, DocumentStatus.UPLOADED)
        IntegrationDocument.objects.filter(id=document.id).update(updated_at=timezone.now() - timedelta(minutes=10))
        with patch(READER, side_effect=read_as(self.label)):
            call_command("read_reception_documents", stdout=StringIO())
        self.assertEqual(Lot.objects.get(id=resp.json()["lot_id"]).status, LotStatus.ACTIVE)
        with patch(READER, side_effect=AssertionError("read twice")):
            call_command("read_reception_documents", stdout=StringIO())


class ProductMatchTests(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="JDP", name="Jardin")

    def product(self, title, site=None):
        product = FicheProduct.objects.create(id=uuid.uuid4(), title=title)
        LabelProfile.objects.create(site=site or self.site, name=title, template_type="VACUUM", shelf_life_value=1,
                                    shelf_life_unit="days", fiche_product=product)
        return product

    def test_the_most_precise_title_wins_and_ties_give_nothing(self):
        dorade = self.product("Dorade")
        fillet = self.product("Filet de dorade")
        self.assertEqual(match_fiche_product(self.site, "FILETS DE DORADE royale"), dorade)  # «filets» is not «filet»
        self.assertEqual(match_fiche_product(self.site, "Filet de dorade royale"), fillet)
        self.product("Dorade grise")
        self.product("Dorade royale")
        self.assertIsNone(match_fiche_product(self.site, "Dorade grise royale"))

    def test_accents_and_case_do_not_matter_and_other_organizations_are_ignored(self):
        lamb = self.product("Épaule d'agneau")
        self.assertEqual(match_fiche_product(self.site, "EPAULE D AGNEAU DESOSSEE"), lamb)
        other = Site.objects.create(organization=Organization.objects.create(name="Autre", slug="autre"), code="X", name="X")
        self.product("Paleron", site=other)
        self.assertIsNone(match_fiche_product(self.site, "Paleron de boeuf"))
