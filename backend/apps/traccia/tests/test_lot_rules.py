"""Step 5: origin lot at the label — DLC/DDM, block, older lot still open, traced product without lot, closing,
date correction with history."""

import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.catalog.models import Supplier, SupplierProduct
from apps.core.models import Site
from apps.traccia.kitchen_time import kitchen_today
from apps.traccia.labels import LabelError, print_label
from apps.traccia.lot_actions import LotActionError, close_lot, correct_date, reopen_lot, set_block
from apps.traccia.lot_rules import closure
from apps.traccia.models import FicheProduct, LabelProfile, Lot, LotStatus, MembershipRole
from apps.traccia.tests.helpers import default_organization, grant, login


class LotRulesTestCase(TestCase):
    def setUp(self):
        self.organization = default_organization()
        self.site = Site.objects.create(organization=self.organization, code="CUI", name="Cuisine")
        self.today = kitchen_today()
        self.bream = FicheProduct.objects.create(id=uuid.uuid4(), title="Dorade")
        self.profile = LabelProfile.objects.create(
            site=self.site, name="Dorade ouverte", template_type="OPENING", shelf_life_value=2, shelf_life_unit="days",
        )

    def lot(self, code, days=3, **extra):
        extra.setdefault("status", LotStatus.ACTIVE)
        return Lot.objects.create(site=self.site, internal_lot_code=code,
                                  dlc_date=self.today + timedelta(days=days) if days is not None else None, **extra)


class DateKindTests(LotRulesTestCase):
    def test_use_by_passed_is_refused_best_before_passed_is_a_warning(self):
        dlc = self.lot("DLC-1", days=-1)
        ddm = self.lot("DDM-1", days=-10, date_kind="DDM")
        with self.assertRaises(LabelError) as caught:
            print_label(self.profile, origin_lots=[dlc])
        self.assertEqual(caught.exception.code, "origin_lot_expired")
        job = print_label(self.profile, origin_lots=[ddm])
        self.assertEqual(job.payload["warnings"], [{"code": "best_before_passed", "lots": ["DDM-1"]}])

    def test_blocked_lot_is_refused(self):
        lot = self.lot("BLK-1")
        set_block(lot, blocked=True, reason="origine à vérifier", by="chef")
        lot.refresh_from_db()
        with self.assertRaises(LabelError) as caught:
            print_label(self.profile, origin_lots=[lot])
        self.assertEqual(caught.exception.code, "origin_lot_blocked")


class OlderLotTests(LotRulesTestCase):
    def test_older_lot_still_open_gives_a_warning_until_its_last_pieces(self):
        older = self.lot("OLD-1", days=1, fiche_product=self.bream)
        newer = self.lot("NEW-1", days=4, fiche_product=self.bream)
        job = print_label(self.profile, origin_lots=[newer])
        self.assertEqual(job.payload["warnings"], [{"code": "older_lot_open", "lot": "NEW-1", "older_lots": ["OLD-1"]}])
        older.refresh_from_db()
        self.assertEqual(older.status, LotStatus.ACTIVE)  # never closed automatically
        print_label(self.profile, origin_lots=[older], last_pieces=[older.id])
        self.assertNotIn("warnings", print_label(self.profile, origin_lots=[newer]).payload)

    def test_overlapping_lots_both_named(self):
        older = self.lot("OLD-2", days=1, fiche_product=self.bream)
        newer = self.lot("NEW-2", days=4, fiche_product=self.bream)
        job = print_label(self.profile, origin_lots=[older, newer])
        self.assertNotIn("warnings", job.payload)
        self.assertEqual(set(job.origin_lots.values_list("internal_lot_code", flat=True)), {"OLD-2", "NEW-2"})


class SensitiveWithoutLotTests(LotRulesTestCase):
    def setUp(self):
        super().setUp()
        supplier = Supplier.objects.create(name="Marée")
        self.product = SupplierProduct.objects.create(supplier=supplier, name="Dorade royale", category="poissons")
        self.profile.supplier_product = self.product
        self.profile.save(update_fields=["supplier_product"])

    def test_traced_product_needs_its_lot(self):
        with self.assertRaises(LabelError) as caught:
            print_label(self.profile)
        self.assertEqual(caught.exception.code, "origin_lot_required")
        print_label(self.profile, origin_lots=[self.lot("REC-1")])
        print_label(self.profile, allocate_production_lot=False)  # a session planned in CookOps

    def test_product_outside_the_list_prints_without_lot(self):
        self.product.category = "epicerie"
        self.product.save(update_fields=["category"])
        print_label(self.profile)


class LotActionTests(LotRulesTestCase):
    def test_wrong_date_corrected_with_history(self):
        lot = self.lot("OCR-1", days=-2, ai_payload={"to_check": ["supplier_lot_code"]})
        lot = correct_date(lot, dlc_date=self.today + timedelta(days=5), date_kind=None, reason="OCR: 2 lu 7", by="chef", evidence="photo 2")
        self.assertEqual(lot.dlc_date, self.today + timedelta(days=5))
        [correction] = lot.ai_payload["corrections"]
        self.assertEqual((correction["field"], correction["reason"], correction["by"]), ("dlc_date", "OCR: 2 lu 7", "chef"))
        print_label(self.profile, origin_lots=[lot])  # usable again
        with self.assertRaises(LotActionError):
            correct_date(lot, dlc_date=None, date_kind=None, reason=" ", by="chef")

    def test_missing_date_is_to_check(self):
        lot = self.lot("OCR-2", days=4)
        lot = correct_date(lot, dlc_date=None, date_kind="DDM", reason="pas de date", by="chef")
        self.assertIn("dlc_date", lot.ai_payload["to_check"])
        self.assertEqual((lot.date_kind, lot.ai_payload["date_kind"]), ("DDM", "DDM"))
        self.assertEqual([row["field"] for row in lot.ai_payload["corrections"]], ["dlc_date", "date_kind"])

    def test_close_and_reopen(self):
        lot = self.lot("END-1")
        lot = close_lot(lot, outcome="returned", by="chef", note="odeur")
        self.assertEqual((lot.status, lot.closed_by, lot.closure_note), (LotStatus.RETURNED, "chef", "odeur"))
        self.assertIsNotNone(lot.closed_at)
        self.assertEqual(closure(lot)["outcome"], "returned")
        with self.assertRaises(LotActionError):
            close_lot(lot, outcome="consumed", by="chef")
        lot = reopen_lot(lot, by="chef", reason="trouvé en chambre froide")
        self.assertEqual((lot.status, lot.closed_at, closure(lot)), (LotStatus.ACTIVE, None, None))
        self.assertEqual(len(lot.ai_payload["corrections"]), 2)

    def test_block_changes_the_status_and_only_an_active_lot_is_blocked(self):
        lot = set_block(self.lot("BLK-3"), blocked=True, reason="rappel", by="chef")
        self.assertEqual((lot.status, lot.ai_payload["block"]["reason"]), (LotStatus.BLOCKED, "rappel"))
        lot = set_block(lot, blocked=False, reason="fournisseur: lot hors rappel", by="chef")
        self.assertEqual(lot.status, LotStatus.ACTIVE)
        finished = close_lot(self.lot("BLK-4"), outcome="consumed", by="chef")
        with self.assertRaises(LotActionError) as caught:
            set_block(finished, blocked=True, reason="rappel", by="chef")
        self.assertEqual(caught.exception.code, "lot_not_active")


class LotRulesApiTests(LotRulesTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.cook = get_user_model().objects.create_user(username="cook-rules", password="x")
        grant(self.cook, self.site, MembershipRole.OPERATOR)
        login(self.client, self.cook)

    def test_search_offers_past_best_before_with_flag_and_hides_blocked(self):
        self.lot("DDM-2", days=-3, date_kind="DDM")
        self.lot("BLK-2", status=LotStatus.BLOCKED)
        self.lot("DLC-2", days=-1)
        rows = self.client.get("/api/traccia/lots/active-search?site_code=CUI").json()
        self.assertEqual([(row["internal_lot_code"], row["date_kind"], row["best_before_passed"]) for row in rows], [("DDM-2", "DDM", True)])

    def test_phone_closes_a_lot(self):
        lot = self.lot("END-2")
        resp = self.client.post(f"/api/traccia/lots/{lot.id}/close", {"site_code": "CUI", "outcome": "consumed"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        lot.refresh_from_db()
        self.assertEqual(lot.status, LotStatus.CONSUMED)

    def test_date_correction_is_reserved_to_the_person_in_charge(self):
        lot = self.lot("OCR-3", days=-1)
        body = {"site": str(self.site.id), "dlc_date": (self.today + timedelta(days=3)).isoformat(), "reason": "OCR"}
        resp = self.client.post(f"/api/v1/haccp/lots/{lot.id}/date/", body, format="json")
        self.assertEqual(resp.status_code, 403)
        chef = get_user_model().objects.create_user(username="chef-rules", password="x")
        grant(chef, self.site, MembershipRole.MANAGER)
        login(self.client, chef)
        resp = self.client.post(f"/api/v1/haccp/lots/{lot.id}/date/", body, format="json")
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual(resp.json()["corrections"][0]["before"], (self.today - timedelta(days=1)).isoformat())
        resp = self.client.post(f"/api/v1/haccp/lots/{lot.id}/block/", {"site": str(self.site.id), "blocked": True, "reason": "rappel"}, format="json")
        self.assertEqual((resp.status_code, resp.json()["block"]["active"]), (200, True))
