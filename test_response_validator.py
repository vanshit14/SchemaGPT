import json
import unittest
from unittest.mock import patch

from app.response_validator import validate_response
from app import sql_generator


READY = {
    "status": "ready",
    "interpretation": "Find products priced below 500",
    "clarification_question": None,
    "query_plan": {
        "operation": "filter",
        "tables": ["products"],
        "columns": ["product_name", "price"],
        "conditions": ["price < 500"],
        "group_by": [],
        "order_by": [],
        "limit": None,
    },
    "sql": "SELECT product_name FROM products WHERE price < 500",
}
CLARIFY = {
    "status": "clarification_required",
    "interpretation": "Low inventory needs a threshold",
    "clarification_question": "What quantity counts as low?",
    "query_plan": None,
    "sql": None,
}
INSUFFICIENT = {
    **CLARIFY,
    "status": "insufficient_schema",
    "interpretation": "The schema lacks product weights",
    "clarification_question": None,
}


class ResponseTests(unittest.TestCase):
    def test_valid_answers(self):
        for response in (READY, CLARIFY, INSUFFICIENT):
            with self.subTest(status=response["status"]):
                validate_response(response)

    def test_invalid_answers(self):
        for response in (
            [], {"status": "ready"}, dict(READY, extra=True),
            dict(READY, status="unknown"), dict(READY, interpretation=" "),
            dict(READY, query_plan=None), dict(READY, sql=None),
            dict(READY, sql=" "), dict(READY, clarification_question="Why?"),
            dict(CLARIFY, sql=READY["sql"]), dict(CLARIFY, clarification_question=None),
            dict(INSUFFICIENT, query_plan={}), dict(INSUFFICIENT, clarification_question="?"),
        ):
            with self.subTest(response=response), self.assertRaises(ValueError):
                validate_response(response)

    def test_invalid_plans(self):
        for change in (
            {"operation": "unknown"}, {"tables": []}, {"columns": "price"},
            {"conditions": [None]}, {"order_by": [" "]}, {"extra": []},
            {"limit": True}, {"limit": 0}, {"limit": "5"}, {"limit": 2.5},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_response(dict(READY, query_plan={**READY["query_plan"], **change}))

    def generate(self, text, reason="STOP"):
        candidate = {"finishReason": reason, "content": {"parts": [{"text": text}]}}
        body = json.dumps({"candidates": [candidate]}).encode()
        with patch.object(sql_generator, "API_KEY", "offline"), patch("urllib.request.urlopen") as request:
            request.return_value.__enter__.return_value.read.return_value = body
            return sql_generator.generate_sql("Find products below 500", "Table: products")

    def test_generator_returns_valid_answer(self):
        self.assertEqual(self.generate(json.dumps(READY)), READY)

    def test_generator_enforces_contract(self):
        with self.assertRaisesRegex(ValueError, "sql"):
            self.generate(json.dumps(dict(READY, sql=None)))

    def test_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            self.generate("{")

    def test_incomplete_generation(self):
        with self.assertRaisesRegex(RuntimeError, "MAX_TOKENS"):
            self.generate("{", "MAX_TOKENS")
