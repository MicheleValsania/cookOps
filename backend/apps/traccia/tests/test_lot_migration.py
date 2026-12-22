"""Migration 0004 (M2 + M3 + M6): the data recorded in Lot.ai_payload before it is copied into the new columns."""

from datetime import date

from django.apps import apps
from django.test import TestCase

from apps.core.models import Site
from apps.traccia.models import Lot, LotStatus
from apps.traccia.tests.helpers import default_organization

copy_module = __import__("apps.traccia.migrations.0004_lot_status_date_kind_closure", fromlist=["copy_from_payload"])


class LotMigrationCopyTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(organization=default_organization(), code="MIG", name="Migration")

    def lot(self, code, status, payload):
        return Lot.objects.create(site=self.site, internal_lot_code=code, status=status, ai_payload=payload,
                                  dlc_date=date(2027, 1, 10))

    def test_payload_is_copied_into_the_columns_and_back(self):
        ddm = self.lot("M-DDM", LotStatus.ACTIVE, {"date_kind": "DDM"})
        blocked = self.lot("M-BLK", LotStatus.ACTIVE, {"block": {"active": True, "reason": "rappel"}})
        released = self.lot("M-REL", LotStatus.ACTIVE, {"block": {"active": False}})
        returned = self.lot("M-RET", LotStatus.DISCARDED, {"closure": {"outcome": "returned", "at": "2026-12-20T09:30:00+00:00",
                                                                        "by": "chef", "note": "odeur"}})
        consumed = self.lot("M-CON", LotStatus.CONSUMED, {"closure": {"outcome": "consumed", "at": "2026-12-21T18:00:00+00:00", "by": "cuisinier"}})
        plain = self.lot("M-PLN", LotStatus.ACTIVE, {"reading": "done"})

        copy_module.copy_from_payload(apps, None)
        for lot in (ddm, blocked, released, returned, consumed, plain):
            lot.refresh_from_db()
        self.assertEqual((ddm.date_kind, plain.date_kind), ("DDM", "DLC"))
        self.assertEqual((blocked.status, released.status), (LotStatus.BLOCKED, LotStatus.ACTIVE))
        self.assertEqual((returned.status, returned.closed_by, returned.closure_note), (LotStatus.RETURNED, "chef", "odeur"))
        self.assertEqual(returned.closed_at.isoformat(), "2026-12-20T09:30:00+00:00")
        self.assertEqual((consumed.status, consumed.closed_by), (LotStatus.CONSUMED, "cuisinier"))
        self.assertIsNone(plain.closed_at)

        copy_module.back_to_old_statuses(apps, None)
        blocked.refresh_from_db()
        returned.refresh_from_db()
        self.assertEqual((blocked.status, returned.status), (LotStatus.ACTIVE, LotStatus.DISCARDED))
