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

    def test_model_specific_request(self):
        for model, level in [("gemini-3.8-flash", "LOW"), ("gemini-3.5-flash-lite", "MINIMAL")]:
            with self.subTest(model=model), patch.object(sql_generator, "MODEL", model), \
                    patch.object(sql_generator, "API_KEY", "offline"), \
                    patch("urllib.request.urlopen", side_effect=TimeoutError) as send:
                with self.assertRaises(TimeoutError):
                    sql_generator.generate_sql("Find products", "Table: products")
                request = send.call_args.args[0]
                self.assertTrue(request.full_url.endswith(f"/{model}:generateContent"))
                config = json.loads(request.data)["generationConfig"]
                self.assertEqual(config["thinkingConfig"]["thinkingLevel"], level)
                self.assertEqual(config["responseMimeType"], "application/json")
                branches = config["responseJsonSchema"]["anyOf"]
                answers = {b["properties"]["status"]["enum"][0]: b for b in branches}
                self.assertEqual(set(answers), {"ready", "clarification_required", "insufficient_schema"})
                for example in (READY, CLARIFY, INSUFFICIENT):
                    branch = answers[example["status"]]
                    self.assertEqual(set(branch["required"]), set(example))
                    self.assertFalse(branch["additionalProperties"])
                    for key in ("sql", "query_plan", "clarification_question"):
                        expected = {str: "string", dict: "object", type(None): "null"}[type(example[key])]
                        self.assertEqual(branch["properties"][key]["type"], expected)

    def test_unsupported_model(self):
        with patch.object(sql_generator, "MODEL", "typo"), patch.object(sql_generator, "API_KEY", "offline"):
            with self.assertRaisesRegex(ValueError, "GEMINI_MODEL"):
                sql_generator.generate_sql("Find products", "Table: products")

    def test_generator_enforces_contract(self):
        with self.assertRaisesRegex(ValueError, "sql"):
            self.generate(json.dumps(dict(READY, sql=None)))

    def test_non_query_generation(self):
        for answer in (CLARIFY, INSUFFICIENT):
            with self.subTest(status=answer["status"]):
                self.assertEqual(self.generate(json.dumps(answer)), answer)
                with self.assertRaisesRegex(ValueError, "query_plan must be null"):
                    self.generate(json.dumps(dict(answer, query_plan=READY["query_plan"])))

    def test_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "invalid JSON"):
            self.generate("{")

    def test_incomplete_generation(self):
        with self.assertRaisesRegex(RuntimeError, "MAX_TOKENS"):
            self.generate("{", "MAX_TOKENS")
