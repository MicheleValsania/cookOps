import uuid
from datetime import date, datetime, time, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APITestCase

from apps.core.models import Site
from apps.integration.models import CleaningElement, CleaningPlan
from apps.integration.services.cleaning_schedules import due_dates, sync_plan_schedules

PARIS = ZoneInfo("Europe/Paris")


class FakeTraccia:
    """In-memory stand-in for Traccia's /haccp/schedules/ endpoints."""

    def __init__(self):
        self.rows = []

    def request_json(self, method, path, params=None, data=None, headers=None):
        if method == "GET":
            return 200, {"results": [dict(row) for row in self.rows]}
        if method == "POST":
            row = {**data, "id": str(uuid.uuid4())}
            row["starts_at"] = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00")).isoformat()  # Traccia's format
            self.rows.append(row)
            return 201, row
        if method == "PATCH":
            row_id = path.rstrip("/").split("/")[-1]
            for row in self.rows:
                if row["id"] == row_id:
                    row.update(data)
            return 200, {}
        raise AssertionError(method)

    def planned(self):
        return sorted(
            datetime.fromisoformat(row["starts_at"]).astimezone(PARIS)
            for row in self.rows
            if row["status"] == "planned"
        )


class DueDatesTests(TestCase):
    def test_weekly_keeps_the_start_weekday(self):
        monday = date(2026, 12, 7)
        dates = due_dates(cadence="weekly", start_date=monday, first_day=date(2026, 12, 10), last_day=date(2026, 12, 31))
        self.assertEqual(dates, [date(2026, 12, 14), date(2026, 12, 21), date(2026, 12, 28)])

    def test_twice_weekly_uses_two_fixed_weekdays(self):
        dates = due_dates(cadence="twice_weekly", start_date=date(2026, 12, 7), first_day=date(2026, 12, 7), last_day=date(2026, 12, 20))
        self.assertEqual(dates, [date(2026, 12, 7), date(2026, 12, 10), date(2026, 12, 14), date(2026, 12, 17)])

    def test_monthly_clamps_to_month_end(self):
        dates = due_dates(cadence="monthly", start_date=date(2026, 1, 31), first_day=date(2026, 1, 1), last_day=date(2026, 4, 30))
        self.assertEqual(dates, [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)])

    def test_future_start_date_is_respected(self):
        dates = due_dates(cadence="daily", start_date=date(2026, 12, 20), first_day=date(2026, 12, 7), last_day=date(2026, 12, 22))
        self.assertEqual(dates, [date(2026, 12, 20), date(2026, 12, 21), date(2026, 12, 22)])


class SyncPlanSchedulesTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        self.element = CleaningElement.objects.create(site=self.site, name="Plan de travail")
        self.plan = CleaningPlan.objects.create(
            site=self.site, element=self.element, cadence="daily", due_time=time(9, 0), start_date=date(2026, 12, 1)
        )
        self.traccia = FakeTraccia()
        self.today = date(2026, 12, 7)

    def sync(self, **kwargs):
        return sync_plan_schedules(self.plan, client=self.traccia, today=self.today, **kwargs)

    def test_tasks_start_today_at_local_time(self):
        self.sync(horizon_days=2)
        planned = self.traccia.planned()
        self.assertEqual([dt.date() for dt in planned], [date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)])
        self.assertTrue(all(dt.time() == time(9, 0) for dt in planned))  # 09:00 in Paris, not 10:00

    def test_running_twice_creates_nothing_new(self):
        self.sync(horizon_days=3)
        second = self.sync(horizon_days=3)
        self.assertEqual(second.created, 0)
        self.assertEqual(second.cancelled, 0)
        self.assertEqual(len(self.traccia.rows), 4)

    def test_time_change_replaces_future_tasks(self):
        self.sync(horizon_days=1)
        self.plan.due_time = time(15, 30)
        result = self.sync(horizon_days=1)
        self.assertEqual((result.created, result.cancelled), (2, 2))
        self.assertTrue(all(dt.time() == time(15, 30) for dt in self.traccia.planned()))

    def test_disabled_plan_cancels_future_tasks_but_keeps_done_ones(self):
        self.sync(horizon_days=2)
        self.traccia.rows[0]["status"] = "done"
        self.plan.is_active = False
        result = self.sync(horizon_days=2)
        self.assertEqual(result.cancelled, 2)
        self.assertEqual(self.traccia.planned(), [])
        self.assertEqual([row["status"] for row in self.traccia.rows].count("done"), 1)

    def test_done_day_is_not_recreated(self):
        self.sync(horizon_days=1)
        self.traccia.rows[0]["status"] = "done"
        result = self.sync(horizon_days=1)
        self.assertEqual(result.created, 0)

    def test_duplicate_tasks_of_a_day_are_cancelled(self):
        self.sync(horizon_days=0)
        self.traccia.rows.append({**self.traccia.rows[0], "id": str(uuid.uuid4())})
        result = self.sync(horizon_days=0)
        self.assertEqual(result.cancelled, 1)
        self.assertEqual(len(self.traccia.planned()), 1)

    def test_past_tasks_are_never_touched(self):
        self.traccia.rows.append(
            {"id": "old", "status": "planned", "starts_at": datetime(2026, 12, 5, 8, tzinfo=timezone.utc).isoformat(),
             "metadata": {"cleaning_plan_id": str(self.plan.id)}}
        )
        self.sync(horizon_days=0)
        self.assertEqual(self.traccia.rows[0]["status"], "planned")

    def test_daily_command_syncs_active_plans(self):
        with patch("apps.integration.services.cleaning_schedules.TracciaClient", return_value=self.traccia):
            call_command("generate_cleaning_schedules", "--horizon-days", "1", stdout=open("/dev/null", "w"))
        self.assertEqual(len(self.traccia.planned()), 2)


class CleaningPlanApiSyncTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        self.element = CleaningElement.objects.create(site=self.site, name="Hotte")
        self.traccia = FakeTraccia()

    def test_creating_a_plan_generates_its_tasks(self):
        with patch("apps.integration.services.cleaning_schedules.TracciaClient", return_value=self.traccia):
            response = self.client.post(
                "/api/v1/haccp/cleaning/plans/",
                {"site": str(self.site.id), "element": str(self.element.id), "cadence": "weekly", "due_time": "10:00", "start_date": "2026-12-07"},
                format="json",
            )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertGreaterEqual(response.json()["schedules"]["created"], 2)

    def test_plan_is_saved_even_when_traccia_is_unreachable(self):
        response = self.client.post(
            "/api/v1/haccp/cleaning/plans/",
            {"site": str(self.site.id), "element": str(self.element.id), "cadence": "daily", "due_time": "10:00", "start_date": "2026-12-07"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertTrue(CleaningPlan.objects.filter(site=self.site).exists())
        self.assertTrue(response.json()["schedules"]["errors"])


class OfficeValidationTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        self.traccia = FakeTraccia()
        self.kitchen = str(uuid.uuid4())
        self.terrace = str(uuid.uuid4())

    def add_task(self, *, sector, status="planned"):
        row = {
            "id": str(uuid.uuid4()),
            "task_type": "cleaning",
            "sector": sector,
            "status": status,
            "starts_at": "2026-12-14T08:00:00+00:00",
            "metadata": {"cleaning_plan_id": "plan-1", "cleaning_cadence": "daily"},
        }
        self.traccia.rows.append(row)
        return row["id"]

    def validate(self, ids, **extra):
        body = {"site": str(self.site.id), "schedule_ids": ids, "validated_by": "Michele", "note": "Fatto, conferma dimenticata"}
        body.update(extra)
        with patch("apps.integration.api.v1.cleaning_views.TracciaClient", return_value=self.traccia):
            return self.client.post("/api/v1/haccp/cleaning/schedules/complete/", body, format="json")

    def test_name_and_note_are_required(self):
        task = self.add_task(sector=self.kitchen)
        self.assertEqual(self.validate([task], validated_by="").status_code, 400)
        self.assertEqual(self.validate([task], note="  ").status_code, 400)
        self.assertEqual(self.traccia.rows[0]["status"], "planned")

    def test_validation_is_signed_and_keeps_the_task_metadata(self):
        first, second = self.add_task(sector=self.kitchen), self.add_task(sector=self.kitchen)
        response = self.validate([first, second])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["completed"], 2)
        for row in self.traccia.rows:
            self.assertEqual(row["status"], "done")
            self.assertEqual(row["metadata"]["cleaning_plan_id"], "plan-1")
            stamp = row["metadata"]["office_validation"]
            self.assertEqual(stamp["source"], "cookops_office")
            self.assertEqual(stamp["validated_by"], "Michele")
            self.assertEqual(stamp["note"], "Fatto, conferma dimenticata")
            self.assertTrue(stamp["validated_at"])

    def test_one_zone_at_a_time(self):
        response = self.validate([self.add_task(sector=self.kitchen), self.add_task(sector=self.terrace)])
        self.assertEqual(response.status_code, 400)
        self.assertTrue(all(row["status"] == "planned" for row in self.traccia.rows))

    def test_done_or_unknown_tasks_are_refused(self):
        done = self.add_task(sector=self.kitchen, status="done")
        self.assertEqual(self.validate([done]).status_code, 400)
        self.assertEqual(self.validate([str(uuid.uuid4())]).status_code, 400)


class ElementDeleteTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        self.element = CleaningElement.objects.create(site=self.site, name="Hotte")
        self.traccia = FakeTraccia()

    def test_deleting_an_element_cancels_the_future_tasks_of_its_plans(self):
        with patch("apps.integration.services.cleaning_schedules.TracciaClient", return_value=self.traccia):
            self.client.post(
                "/api/v1/haccp/cleaning/plans/",
                {"site": str(self.site.id), "element": str(self.element.id), "cadence": "daily", "due_time": "23:59", "start_date": "2026-12-01"},
                format="json",
            )
            self.assertTrue(self.traccia.planned())
            response = self.client.delete(f"/api/v1/haccp/cleaning/elements/{self.element.id}/")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.traccia.planned(), [])
        self.assertFalse(CleaningPlan.objects.filter(site=self.site).exists())
