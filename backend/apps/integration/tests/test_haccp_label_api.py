from unittest.mock import patch

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from apps.core.models import Site


@override_settings(TRACCIA_API_BASE_URL="https://traccia.test")
class HaccpLabelApiTests(APITestCase):
    def setUp(self):
        self.client.credentials(HTTP_X_API_KEY="dev-api-key")
        self.site = Site.objects.create(name="Site HACCP", code="SITE-HACCP")

    @patch("apps.integration.api.v1.haccp_views.TracciaClient.request_json")
    def test_label_profile_list_and_create_are_proxied(self, request_json_mock):
        request_json_mock.side_effect = [
            (
                status.HTTP_200_OK,
                {
                    "results": [
                        {
                            "id": "prof-1",
                            "site": str(self.site.id),
                            "name": "Supreme poulet",
                            "category": "Carni",
                            "template_type": "PREPARATION",
                        }
                    ]
                },
            ),
            (
                status.HTTP_201_CREATED,
                {
                    "id": "prof-2",
                    "site": str(self.site.id),
                    "name": "Poisson frais",
                    "category": "Pesci",
                    "template_type": "RAW_MATERIAL",
                },
            ),
        ]

        list_response = self.client.get(f"/api/v1/haccp/label-profiles/?site={self.site.id}")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.json()["results"][0]["id"], "prof-1")

        create_response = self.client.post(
            "/api/v1/haccp/label-profiles/",
            {
                "site": str(self.site.id),
                "name": "Poisson frais",
                "category": "Pesci",
                "template_type": "RAW_MATERIAL",
                "shelf_life_value": 2,
                "shelf_life_unit": "days",
                "packaging": "bac gastro",
                "storage_hint": "0/+2 C",
                "allergens_text": "Poisson",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_response.json()["id"], "prof-2")
        create_call = request_json_mock.call_args_list[1]
        self.assertEqual(create_call.args[1], "/api/v1/haccp/label-profiles/")
        self.assertEqual(create_call.kwargs["data"]["site"], str(self.site.id))
        self.assertEqual(create_call.kwargs["data"]["category"], "Pesci")

    @patch("apps.integration.api.v1.haccp_views.TracciaClient.request_json")
    def test_label_session_list_and_create_are_proxied(self, request_json_mock):
        request_json_mock.side_effect = [
            (
                status.HTTP_200_OK,
                {
                    "results": [
                        {
                            "id": "sess-1",
                            "site": str(self.site.id),
                            "profile_id": "prof-1",
                            "quantity": 12,
                            "status": "planned",
                        }
                    ]
                },
            ),
            (
                status.HTTP_201_CREATED,
                {
                    "id": "sess-2",
                    "site": str(self.site.id),
                    "profile_id": "prof-1",
                    "quantity": 8,
                    "status": "planned",
                },
            ),
        ]

        list_response = self.client.get(f"/api/v1/haccp/label-sessions/?site={self.site.id}")
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.json()["results"][0]["id"], "sess-1")

        create_response = self.client.post(
            "/api/v1/haccp/label-sessions/",
            {
                "site": str(self.site.id),
                "profile_id": "4f1dc6ba-3ebf-4cf0-9b6b-87b0f1ab2b9b",
                "quantity": 8,
                "status": "planned",
            },
            format="json",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(create_response.json()["id"], "sess-2")

    @patch("apps.integration.api.v1.haccp_views.TracciaClient.request_json")
    def test_new_label_fields_are_forwarded(self, request_json_mock):
        request_json_mock.return_value = (status.HTTP_201_CREATED, {"id": "x"})
        self.client.post(
            "/api/v1/haccp/label-profiles/",
            {"site": str(self.site.id), "name": "Dorade sous vide", "template_type": "VACUUM", "creates_production_lot": True},
            format="json",
        )
        sent = request_json_mock.call_args.kwargs["data"]
        self.assertEqual((sent["template_type"], sent["creates_production_lot"]), ("VACUUM", True))

        self.client.post(
            "/api/v1/haccp/label-sessions/",
            {"site": str(self.site.id), "profile_id": "11111111-1111-1111-1111-111111111111", "quantity": 2, "status": "done",
             "label_name": "Dorade", "produced_at": "2026-07-14T08:30:00Z", "origin_lot_codes": ["REC-7"]},
            format="json",
        )
        sent = request_json_mock.call_args.kwargs["data"]
        self.assertEqual((sent["label_name"], sent["origin_lot_codes"]), ("Dorade", ["REC-7"]))
        self.assertTrue(sent["produced_at"].startswith("2026-07-14T08:30"))

    @patch("apps.integration.api.v1.haccp_views.TracciaClient.request_json")
    def test_partial_profile_update_does_not_reset_production_lot(self, request_json_mock):
        request_json_mock.return_value = (status.HTTP_200_OK, {"id": "x"})
        self.client.patch(
            f"/api/v1/haccp/label-profiles/22222222-2222-2222-2222-222222222222/?site={self.site.id}",
            {"site": str(self.site.id), "name": "Renamed"},
            format="json",
        )
        self.assertNotIn("creates_production_lot", request_json_mock.call_args.kwargs["data"])
