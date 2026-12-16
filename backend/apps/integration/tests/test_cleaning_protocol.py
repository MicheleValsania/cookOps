"""Category protocols: elements get their plans from the category's routines."""

import uuid
from unittest.mock import patch

from rest_framework.test import APITestCase

from apps.core.models import Organization, Site
from apps.integration.models import CleaningCategory, CleaningElement, CleaningPlan, CleaningProcedure, CleaningRoutine
from apps.integration.services.cleaning_schedules import sync_plan_schedules
from apps.integration.tests.test_cleaning_schedules import FakeTraccia

SYNC = "apps.integration.services.cleaning_schedules.TracciaClient"


class CategoryProtocolTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Compta centrale", code="CENTRALE")
        self.traccia = FakeTraccia()
        self.patcher = patch(SYNC, return_value=self.traccia)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.category = CleaningCategory.objects.create(name="Froid positif", organization_id=self.site.organization_id)
        self.wipe = CleaningProcedure.objects.create(name="Poignées et joints", organization_id=self.site.organization_id)
        self.full = CleaningProcedure.objects.create(name="Nettoyage complet", organization_id=self.site.organization_id)
        self.kitchen = str(uuid.uuid4())
        self.pizzeria = str(uuid.uuid4())

    def add_routine(self, procedure, cadence, due_time="22:00", dry_run=False, **extra):
        url = "/api/v1/haccp/cleaning/routines/" + ("?dry_run=1" if dry_run else "")
        return self.client.post(
            url,
            {"category": str(self.category.id), "procedure": str(procedure.id), "cadence": cadence, "due_time": due_time, **extra},
            format="json",
        )

    def add_element(self, name, zones):
        return self.client.post(
            "/api/v1/haccp/cleaning/elements/",
            {
                "site": str(self.site.id),
                "name": name,
                "category": str(self.category.id),
                "areas": [{"sector_id": zone_id, "sector_name": label} for zone_id, label in zones],
            },
            format="json",
        )

    def plans(self, **filters):
        return CleaningPlan.objects.filter(routine__isnull=False, **filters)

    def test_operation_steps_reach_traccia_and_site_product_suggestion_does_not_change_them(self):
        steps = ["Retrait des résidus — Raclette", "Lavage — Produit A — Consigne du site", "Rinçage"]
        procedure = self.client.post(
            "/api/v1/haccp/cleaning/procedures/", {"name": "Entretien du grill", "steps": steps}, format="json"
        )
        self.assertEqual(procedure.status_code, 201, procedure.content)
        method = CleaningProcedure.objects.get(pk=procedure.json()["id"])
        self.assertEqual(self.add_routine(method, "daily", "19:00").status_code, 201)
        self.assertEqual(self.add_element("Grill", [(self.kitchen, "Cuisine")]).status_code, 201)

        habits_url = f"/api/v1/haccp/cleaning/sites/{self.site.id}/product-habits/"
        for product in ("Produit A", "Produit B"):
            response = self.client.patch(habits_url, [{"usage": "  Surfaces  ", "product": product}], format="json")
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json(), {"surfaces": product})
        self.assertEqual(self.client.get(habits_url).json(), {"surfaces": "Produit B"})
        self.assertTrue(self.traccia.rows)
        self.assertTrue(all(row["metadata"]["cleaning_steps"] == steps for row in self.traccia.rows))
        method.refresh_from_db()
        self.assertEqual(method.steps, [{"text": text, "product_type": None} for text in steps])

    def test_steps_carry_a_generic_product_type(self):
        url = "/api/v1/haccp/cleaning/procedures/"
        steps = [
            {"text": "Enlever les résidus", "product_type": None},
            {"text": "Laver", "product_type": "detergent"},
            {"text": "Désinfecter", "product_type": "disinfectant"},
            {"text": "", "product_type": None},
        ]
        created = self.client.post(url, {"name": "Plans de travail", "steps": steps}, format="json")
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["steps"], steps[:3])
        method = CleaningProcedure.objects.get(pk=created.json()["id"])
        self.add_routine(method, "daily", "22:00")
        self.add_element("Plan de travail", [(self.kitchen, "Cuisine")])
        self.assertTrue(self.traccia.rows)
        metadata = self.traccia.rows[-1]["metadata"]
        self.assertEqual(metadata["cleaning_steps"], ["Enlever les résidus", "Laver", "Désinfecter"])
        self.assertEqual(metadata["cleaning_products"], ["detergent", "disinfectant"])

        refused = self.client.post(url, {"name": "X", "steps": [{"text": "Laver", "product_type": "bleach42"}]}, format="json")
        self.assertEqual(refused.status_code, 400)
        # Procedures saved before product types (plain strings) read as steps without product.
        old = CleaningProcedure.objects.create(name="Ancienne", steps=["Rincer"], organization_id=self.site.organization_id)
        listed = {row["id"]: row for row in self.client.get(url).json()}
        self.assertEqual(listed[str(old.id)]["steps"], [{"text": "Rincer", "product_type": None}])

    def test_product_suggestions_are_isolated_by_site_and_organization(self):
        neighbor = Site.objects.create(name="Neighbor", code="NEIGHBOR")
        foreign = Site.objects.create(name="Other", code="OTHER", organization=Organization.objects.create(name="Other", slug="other"))
        payload = [{"usage": "Worktop", "product": "Product A"}]
        base = "/api/v1/haccp/cleaning/sites"
        self.assertEqual(self.client.patch(f"{base}/{self.site.id}/product-habits/", payload, format="json").status_code, 200)
        self.assertEqual(self.client.get(f"{base}/{neighbor.id}/product-habits/").json(), {})
        foreign_url = f"{base}/{foreign.id}/product-habits/"
        self.assertEqual(self.client.get(foreign_url).status_code, 404)
        self.assertEqual(self.client.patch(foreign_url, payload, format="json").status_code, 404)

    def test_site_products_keep_sheet_details_and_can_be_removed(self):
        url = f"/api/v1/haccp/cleaning/sites/{self.site.id}/product-habits/"
        row = {
            "usage": "detergent_disinfectant",
            "product": "Bactalim PAE",
            "dilution": "Prêt à l'emploi",
            "contact_time": "5 min",
            "technical_sheet_url": "https://example.com/ft.pdf",
            "safety_sheet_url": "https://example.com/fds.pdf",
        }
        saved = self.client.patch(url, [row], format="json")
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved.json(), {"detergent_disinfectant": "Bactalim PAE"})
        self.assertEqual(self.client.get(f"{url}?detail=1").json(), [row])
        # A product change without details keeps the details already there.
        self.client.patch(url, [{"usage": "detergent_disinfectant", "product": "Bactalim PAE 750 ml"}], format="json")
        detail = self.client.get(f"{url}?detail=1").json()[0]
        self.assertEqual((detail["product"], detail["contact_time"]), ("Bactalim PAE 750 ml", "5 min"))
        # Only web links.
        bad = self.client.patch(url, [{**row, "safety_sheet_url": "javascript:alert(1)"}], format="json")
        self.assertEqual(bad.status_code, 400)
        # An empty product removes the row.
        self.assertEqual(self.client.patch(url, [{"usage": "detergent_disinfectant", "product": ""}], format="json").json(), {})

    def test_tasks_carry_the_site_products_and_follow_sheet_changes(self):
        url = "/api/v1/haccp/cleaning/procedures/"
        method = self.client.post(
            url, {"name": "Plans de travail", "steps": [{"text": "Laver", "product_type": "detergent"}]}, format="json"
        ).json()
        self.client.patch(
            f"/api/v1/haccp/cleaning/sites/{self.site.id}/product-habits/",
            [{"usage": "detergent", "product": "Bactalim PAE", "dilution": "2 %", "contact_time": "5 min"}],
            format="json",
        )
        self.add_routine(CleaningProcedure.objects.get(pk=method["id"]), "daily", "22:00")
        self.add_element("Plan de travail", [(self.kitchen, "Cuisine")])
        rows = [row for row in self.traccia.rows if row["status"] == "planned"]
        self.assertTrue(rows)
        self.assertEqual(
            rows[0]["metadata"]["cleaning_site_products"],
            {"detergent": {"product": "Bactalim PAE", "dilution": "2 %", "contact_time": "5 min"}},
        )
        # Tasks already in Traccia are refreshed on the next sync, keeping what Traccia added.
        rows[0]["metadata"]["office_validation"] = {"validated_by": "Michele"}
        self.client.patch(
            f"{url}{method['id']}/",
            {"steps": [{"text": "Laver", "product_type": "detergent"}, {"text": "Désinfecter", "product_type": "disinfectant"}]},
            format="json",
        )
        plan = CleaningPlan.objects.filter(is_active=True).first()
        result = sync_plan_schedules(plan, client=self.traccia)
        self.assertGreater(result.updated, 0)
        self.assertEqual(result.created, 0)
        refreshed = next(row for row in self.traccia.rows if row["id"] == rows[0]["id"])
        self.assertEqual(refreshed["metadata"]["cleaning_steps"], ["Laver", "Désinfecter"])
        self.assertEqual(refreshed["metadata"]["office_validation"], {"validated_by": "Michele"})
        # Nothing changed: no update.
        self.assertEqual(sync_plan_schedules(plan, client=self.traccia).updated, 0)

    def test_an_element_gets_one_plan_per_routine_and_zone(self):
        self.add_routine(self.wipe, "daily")
        self.add_routine(self.full, "weekly", "15:00", executed_by="Commis", checked_by="Chef", source_note="GBPH 2015 p. 22")
        response = self.add_element("Table réfrigérée", [(self.kitchen, "Cuisine"), (self.pizzeria, "Pizzeria")])
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["protocol"]["created"], 4)
        self.assertEqual(self.plans(is_active=True).count(), 4)
        titles = {row["title"] for row in self.traccia.rows}
        self.assertEqual({row["metadata"]["cleaning_checked_by"] for row in self.traccia.rows}, {"", "Chef"})
        self.assertIn("Table réfrigérée · Nettoyage complet", titles)
        self.assertIn("Table réfrigérée · Poignées et joints", titles)

    def test_linking_existing_equipment_to_a_category_moving_and_unlinking_it(self):
        # Equipment created without category, then attached from the category card (PATCH with only "category").
        self.add_routine(self.full, "weekly", "15:00")
        element = self.client.post(
            "/api/v1/haccp/cleaning/elements/",
            {"site": str(self.site.id), "name": "Table réfrigérée 2", "areas": [{"sector_id": self.kitchen, "sector_name": "Chaud"}]},
            format="json",
        ).json()
        self.assertEqual(element["protocol"]["created"], 0)
        url = f"/api/v1/haccp/cleaning/elements/{element['id']}/"
        linked = self.client.patch(url, {"category": str(self.category.id)}, format="json")
        self.assertEqual(linked.status_code, 200, linked.content)
        self.assertEqual(linked.json()["protocol"]["created"], 1)
        self.assertEqual(self.plans(is_active=True, element_id=element["id"]).count(), 1)
        # Moved to a category without protocol: the old plan is switched off, none is created.
        other = CleaningCategory.objects.create(name="Réfrigérateur", organization_id=self.site.organization_id)
        moved = self.client.patch(url, {"category": str(other.id)}, format="json")
        self.assertEqual(moved.status_code, 200, moved.content)
        self.assertEqual(self.plans(is_active=True, element_id=element["id"]).count(), 0)
        self.client.patch(url, {"category": str(self.category.id)}, format="json")
        unlinked = self.client.patch(url, {"category": None}, format="json")
        self.assertEqual(unlinked.status_code, 200, unlinked.content)
        self.assertIsNone(unlinked.json()["category"])
        self.assertEqual(self.plans(is_active=True, element_id=element["id"]).count(), 0)

    def test_a_new_routine_reaches_existing_elements_and_preview_saves_nothing(self):
        self.add_element("Armoire 1", [(self.kitchen, "Cuisine")])
        self.add_element("Armoire 2", [(self.kitchen, "Cuisine")])
        preview = self.add_routine(self.full, "weekly", dry_run=True)
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()["preview"]["created"], 2)
        self.assertFalse(CleaningRoutine.objects.exists())
        self.assertFalse(CleaningPlan.objects.exists())
        self.assertEqual(self.traccia.rows, [])
        self.assertEqual(self.add_routine(self.full, "weekly").status_code, 201)
        self.assertEqual(self.plans(is_active=True).count(), 2)

    def test_changing_a_routine_follows_except_an_element_with_its_own_time(self):
        routine_id = self.add_routine(self.full, "weekly", "15:00").json()["id"]
        self.add_element("Armoire 1", [(self.kitchen, "Cuisine")])
        self.add_element("Armoire 2", [(self.kitchen, "Cuisine")])
        own = self.plans(element__name="Armoire 2").get()
        self.client.patch(f"/api/v1/haccp/cleaning/plans/{own.id}/", {"due_time": "10:00"}, format="json")
        response = self.client.patch(
            f"/api/v1/haccp/cleaning/routines/{routine_id}/", {"cadence": "monthly", "due_time": "16:00"}, format="json"
        )
        self.assertEqual(response.status_code, 200, response.content)
        first = self.plans(element__name="Armoire 1").get()
        own.refresh_from_db()
        self.assertEqual((first.cadence, first.due_time.strftime("%H:%M")), ("monthly", "16:00"))
        self.assertEqual((own.cadence, own.due_time.strftime("%H:%M"), own.time_overridden), ("monthly", "10:00", True))

    def test_an_exception_stays_off_and_a_protocol_plan_cannot_be_reshaped(self):
        self.add_routine(self.full, "weekly")
        self.add_element("Four à pizza", [(self.pizzeria, "Pizzeria")])
        plan = self.plans().get()
        self.assertEqual(self.client.patch(f"/api/v1/haccp/cleaning/plans/{plan.id}/", {"is_active": False}, format="json").status_code, 200)
        self.add_routine(self.wipe, "daily")  # re-applies the protocol to the element
        plan.refresh_from_db()
        self.assertFalse(plan.is_active)
        self.assertEqual(self.client.patch(f"/api/v1/haccp/cleaning/plans/{plan.id}/", {"cadence": "daily"}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(f"/api/v1/haccp/cleaning/plans/{plan.id}/").status_code, 400)

    def test_removing_a_zone_or_a_routine_switches_plans_off_and_cancels_tasks(self):
        routine_id = self.add_routine(self.full, "daily").json()["id"]
        element_id = self.add_element("Plan de travail", [(self.kitchen, "Cuisine"), (self.pizzeria, "Pizzeria")]).json()["id"]
        self.assertTrue(self.traccia.planned())
        self.client.patch(
            f"/api/v1/haccp/cleaning/elements/{element_id}/",
            {"areas": [{"sector_id": self.kitchen, "sector_name": "Cuisine"}]},
            format="json",
        )
        self.assertEqual(self.plans(is_active=True).count(), 1)
        preview = self.client.delete(f"/api/v1/haccp/cleaning/routines/{routine_id}/?dry_run=1")
        self.assertEqual(preview.json()["preview"]["disabled"], 2)
        self.assertEqual(self.client.delete(f"/api/v1/haccp/cleaning/routines/{routine_id}/").status_code, 204)
        self.assertFalse(CleaningPlan.objects.exists())
        self.assertEqual(self.traccia.planned(), [])

    def test_plans_made_by_hand_are_left_alone(self):
        element = CleaningElement.objects.create(site=self.site, name="Hotte", category=self.category)
        manual = CleaningPlan.objects.create(site=self.site, element=element, cadence="monthly", due_time="09:00", start_date="2026-12-01")
        self.add_routine(self.full, "weekly")
        manual.refresh_from_db()
        self.assertTrue(manual.is_active)
        self.assertEqual(manual.cadence, "monthly")

    def test_a_routine_needs_a_category_of_the_organisation(self):
        response = self.client.post(
            "/api/v1/haccp/cleaning/routines/",
            {"category": str(uuid.uuid4()), "cadence": "daily"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
