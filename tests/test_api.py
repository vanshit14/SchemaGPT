import unittest
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import ANY, Mock, call, patch
from urllib.error import HTTPError, URLError

from pymysql import MySQLError

from fastapi.testclient import TestClient

from app.api import app
from tests.test_response_validator import CLARIFY, INSUFFICIENT, READY

FOLLOW_UP = {
    "question": "Show inventory records with low stock.",
    "clarifications": [{
        "clarification_question": CLARIFY["clarification_question"],
        "answer": "Below 10 units",
    }],
}


class HealthTests(unittest.TestCase):
    def test_workspace_serves_only_public_assets(self):
        with TestClient(app) as client, patch("app.api.ask_database") as ask:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("text/html", page.headers["content-type"])
            for name in ("app.js", "styles.css", "schema.svg", "logo.svg"):
                path = f"/static/{name}"
                self.assertIn(path, page.text)
                self.assertEqual(client.get(path).status_code, 200)
            for path in ("/static/api.py", "/static/schema_metadata.json", "/static/%2e%2e/api.py"):
                self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(set(client.get("/openapi.json").json()["paths"]), {"/health", "/ask", "/clarify"})
            ask.assert_not_called()

    def test_health(self):
        with TestClient(app) as client:
            response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class QuestionEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(TestClient(app))
        self.ask = self.enterContext(patch("app.api.ask_database"))

    def test_invalid_input_stops_before_service(self):
        for body in ({}, {"question": "   "}, {"question": 42},
                     {"question": "a" * 2001}, {"question": "Hi", "sql": "SELECT 1"}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/ask", json=body).status_code, 422)
        self.ask.assert_not_called()

    def test_ready_filters_internal_fields_and_serializes_values(self):
        result = {
            "columns": ["id", "price", "date", "time", "note"],
            "rows": ((1, Decimal("599.00"), date(2026, 1, 2), datetime(2026, 1, 2, 12), None),),
            "truncated": True,
            "statement": "internal statement",
        }
        self.ask.return_value = (
            [{"table": "products", "document": "private schema"}],
            dict(READY, result=result, service_retried=True),
        )
        response = self.client.post("/ask", json={"question": "  Show products  "})
        self.ask.assert_called_once_with("Show products", (), timings=[])
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["retrieved_tables"], ["products"])
        self.assertEqual(body["sql"], READY["sql"])
        self.assertTrue(body["service_retried"])
        self.assertFalse(body["correction_attempted"])
        self.assertEqual(body["result"], {
            "columns": result["columns"],
            "rows": [[1, "599.00", "2026-01-02", "2026-01-02T12:00:00", None]],
            "truncated": True,
        })
        self.assertNotIn("private schema", response.text)

    def test_no_query_responses(self):
        for answer in (CLARIFY, INSUFFICIENT):
            self.ask.return_value = ([], answer)
            response = self.client.post("/ask", json={"question": "Find products"})
            self.assertEqual(response.status_code, 200)
            body = response.json()
            self.assertEqual(body["status"], answer["status"])
            self.assertEqual(body["clarification_question"], answer["clarification_question"])
            self.assertIsNone(body["sql"])
            self.assertIsNone(body["result"])

    def test_invalid_clarifications_stop_before_service(self):
        exchange = FOLLOW_UP["clarifications"][0]
        for body in (
            {"question": "Low stock"},
            dict(FOLLOW_UP, question="  "),
            dict(FOLLOW_UP, sql="SELECT 1"),
            dict(FOLLOW_UP, clarifications=[]),
            dict(FOLLOW_UP, clarifications=[exchange] * 6),
            dict(FOLLOW_UP, clarifications=[{"answer": "10"}]),
            dict(FOLLOW_UP, clarifications=[dict(exchange, clarification_question=" ")]),
            dict(FOLLOW_UP, clarifications=[dict(exchange, answer="  ")]),
            dict(FOLLOW_UP, clarifications=[dict(exchange, answer="x" * 2001)]),
            dict(FOLLOW_UP, clarifications=[dict(exchange, sql="SELECT 1")]),
        ):
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/clarify", json=body).status_code, 422)
        self.assertEqual(self.client.post("/ask", json=FOLLOW_UP).status_code, 422)
        self.ask.assert_not_called()

    def test_clarification_can_reveal_missing_schema(self):
        self.ask.return_value = ([], INSUFFICIENT)
        body = {
            "question": "  Show products  ",
            "clarifications": [{"clarification_question": " Which details? ", "answer": " Weight "}],
        }
        response = self.client.post("/clarify", json=body)
        self.ask.assert_called_once_with("Show products", [("Which details?", "Weight")], timings=[])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "insufficient_schema")
        self.assertIsNone(response.json()["result"])

    def test_timeout_reports_failed_stage_and_prior_503(self):
        def timeout(question, exchanges, *, timings):
            timings.extend([("Schema retrieval", 2.1), ("Gemini generation", 179.5)])
            raise TimeoutError("private") from HTTPError("private", 503, "private", {}, None)

        self.ask.side_effect = timeout
        with self.assertLogs("uvicorn.error", level="WARNING") as logs:
            response = self.client.post("/ask", json={"question": "private"})
        self.assertEqual(response.status_code, 504)
        self.assertIn("Gemini generation timed out after 179.5 s", response.text)
        self.assertIn("HTTP 503", response.text)
        self.assertIn("Schema retrieval", str(logs.output))
        self.assertNotIn("private", response.text + str(logs.output))

    def test_service_failure_identifies_dependency_without_raw_details(self):
        for cause, expected in [
            (HTTPError("private", 503, "private", {}, None), "HTTP 503"),
            (HTTPError("private", 429, "private", {}, None), "HTTP 429"),
            (URLError("private"), "connect to Gemini"),
            (MySQLError("private"), "MySQL"),
        ]:
            error = RuntimeError("private")
            error.__cause__ = cause
            self.ask.side_effect = error
            with self.assertLogs("uvicorn.error", level="WARNING") as logs:
                response = self.client.post("/ask", json={"question": "Find products"})
            self.assertEqual(response.status_code, 503)
            self.assertIn(expected, response.json()["detail"])
            self.assertNotIn("private", response.text + str(logs.output))

    def test_service_failures_hide_internal_details(self):
        for error, code in [(TimeoutError, 504), (RuntimeError, 503),
                            (PermissionError, 503), (ValueError, 502)]:
            self.ask.side_effect = error("private details")
            response = self.client.post("/ask", json={"question": "Find products"})
            self.assertEqual(response.status_code, code)
            self.assertNotIn("private details", response.text)


class QueryIntegrationTests(unittest.TestCase):
    def test_two_followups_rerank_with_user_answers_and_preserve_prompt_context(self):
        retrieval = Mock()
        search = retrieval.retrieve_relevant_schema
        search.return_value = [{"table": "inventory", "document": "Table: inventory"}]
        second = dict(CLARIFY, clarification_question="Which warehouse?")
        ready = dict(
            READY,
            interpretation="Low stock in warehouse 2",
            sql="SELECT quantity FROM inventory WHERE quantity < 10 AND warehouse_id = 2",
            query_plan=dict(READY["query_plan"], tables=["inventory"], columns=["quantity"],
                            conditions=["quantity < 10", "warehouse_id = 2"]),
        )
        with (
            TestClient(app) as client,
            patch.dict("sys.modules", {"app.retrieval": retrieval}),
            patch("app.query_service.generate_sql", side_effect=[CLARIFY, second, ready, INSUFFICIENT]) as generate,
            patch("app.query_service.execute_sql") as execute,
        ):
            question = FOLLOW_UP["question"]
            first = client.post("/ask", json={"question": question}).json()
            history = [{"clarification_question": first["clarification_question"], "answer": "Below 10 units"}]
            follow_up = {"question": question, "clarifications": history}
            again = client.post("/clarify", json=follow_up).json()
            self.assertEqual(again["status"], "clarification_required")
            execute.assert_not_called()

            history.append({"clarification_question": again["clarification_question"], "answer": "Warehouse 2"})
            execute.return_value = {"columns": ["quantity"], "rows": [(5,)], "truncated": False}
            result = client.post("/clarify", json=follow_up).json()
            self.assertEqual(result["status"], "ready")
            self.assertEqual(result["result"]["rows"], [[5]])
            execute.assert_called_once_with(ready["sql"], timings=ANY)
            self.assertEqual(generate.call_args.kwargs["question"], (
                f"{question}\nClarification asked: What quantity counts as low?\nUser answer: Below 10 units"
                "\nClarification asked: Which warehouse?\nUser answer: Warehouse 2"
            ))

            client.post("/ask", json={"question": "Show product weights"})
            self.assertEqual(generate.call_args.kwargs["question"], "Show product weights")
            self.assertEqual(search.call_args_list, [
                call(question), call(f"{question} Below 10 units"),
                call(f"{question} Below 10 units Warehouse 2"), call("Show product weights"),
            ])

    def test_generated_write_is_blocked_before_mysql(self):
        retrieval = Mock()
        retrieval.retrieve_relevant_schema.return_value = [
            {"table": "products", "document": "Table: products"}
        ]
        with (
            TestClient(app) as client,
            patch.dict("sys.modules", {"app.retrieval": retrieval}),
            patch("app.query_service.generate_sql", return_value=dict(READY, sql="DELETE FROM products")),
            patch("app.sql_executor.reader_connection") as reader,
        ):
            for path, body in (("/ask", {"question": "Show products"}), ("/clarify", FOLLOW_UP)):
                with self.subTest(path=path):
                    self.assertEqual(client.post(path, json=body).status_code, 502)
            reader.assert_not_called()
