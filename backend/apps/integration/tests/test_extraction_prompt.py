"""What the AI extraction is asked for invoices: the buyer is named as never being the supplier."""

import sys
import types
from unittest.mock import MagicMock, patch

from django.test import TestCase

from apps.core.models import Site
from apps.integration.models import IntegrationDocument
from apps.integration.services import claude_extractor


class ExtractionPromptTests(TestCase):
    def setUp(self):
        self.site = Site.objects.create(name="Jardin des Essais", code="SITE-PROMPT")
        self.document = IntegrationDocument.objects.create(
            site=self.site, document_type="invoice", source="upload", filename="ats.pdf", content_type="application/pdf"
        )

    def _prompt_and_payload(self, answer: str):
        client = MagicMock()
        client.messages.create.return_value = types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text=answer)])
        fake_module = types.SimpleNamespace(Anthropic=MagicMock(return_value=client))
        with patch.dict(sys.modules, {"anthropic": fake_module}), patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test"}):
            result = claude_extractor._run_claude_extraction(self.document, b"%PDF-1.4")
        prompt = client.messages.create.call_args.kwargs["messages"][0]["content"][0]["text"]
        return prompt, result

    def test_buyer_names_and_quantity_rules_are_in_the_prompt(self):
        prompt, _ = self._prompt_and_payload('{"lines": []}')
        self.assertIn("Jardin des Essais", prompt)
        self.assertIn("never use the buyer's name", prompt)
        self.assertIn("weight_value", prompt)
        self.assertIn("other_charges", prompt)
        # Learned on an Italian invoice: transport "a notre charge" is paid by the supplier, not billed.
        self.assertIn("a notre charge", prompt)

    def test_extracted_lines_get_their_billed_quantity(self):
        _, result = self._prompt_and_payload(
            '{"supplier_name": null, "total_ht": "30.00", "lines": ['
            '{"raw_product_name": "KG FROMAGE", "qty_value": "1", "qty_unit": "pc", "weight_value": "2.50", '
            '"unit_price": "12.00", "line_total": "30.00"}]}'
        )
        self.assertEqual(result.status, "succeeded")
        line = result.normalized_payload["lines"][0]
        self.assertEqual((line["qty_value"], line["qty_unit"]), ("2.500", "kg"))
        self.assertNotIn("checks", result.normalized_payload)
