import json
import unittest
from unittest.mock import MagicMock, Mock, patch

import pymysql

from tests.test_response_validator import READY, INSUFFICIENT
from app.query_service import ask_database


def reply(answer):
    candidate = {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(answer)}]}}
    http = MagicMock()
    http.__enter__.return_value.read.return_value = json.dumps({"candidates": [candidate]}).encode()
    return http


BAD = dict(READY, sql="SELECT product_name FROM products WHERE cost < 500")


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        retrieval = Mock()
        self.enterContext(patch.dict("sys.modules", {"app.retrieval": retrieval}))
        self.search = self.enterContext(patch.object(retrieval, "retrieve_relevant_schema"))
        self.search.return_value = [{"document": "Table: products, product_name, price"}]
        self.enterContext(patch("app.sql_generator.API_KEY", "offline"))
        self.http = self.enterContext(patch("urllib.request.urlopen"))
        self.enterContext(patch("app.sql_executor.load_schema", return_value={
            "products": {"columns": [{"name": "price", "type": "int"},
                                     {"name": "product_name", "type": "text"}]}
        }))
        self.reader = self.enterContext(patch("app.sql_executor.reader_connection"))
        conn = self.reader.return_value.__enter__.return_value
        self.cursor = conn.cursor.return_value.__enter__.return_value
        self.cursor.description = [("product_name",)]
        self.cursor.fetchmany.return_value = []

    def test_repair_and_empty_result(self):
        self.http.side_effect = [reply(BAD), reply(READY)]
        _, answer = ask_database("Cheap products", [("Below what price?", "500")])
        self.assertEqual(answer["result"]["rows"], [])
        self.assertTrue(answer["correction_attempted"])
        self.assertEqual(self.http.call_count, 2)
        self.search.assert_called_once()
        self.cursor.execute.assert_called_once()
        prompt = json.loads(self.http.call_args.args[0].data)["contents"][0]["parts"][0]["text"]
        for text in ("Cheap products", "Below what price?", "User answer: 500",
                     "Table: products", BAD["sql"], "Column validation failed"):
            self.assertIn(text, prompt)

    def test_recheck_and_stop(self):
        self.http.side_effect = [reply(BAD), reply(BAD)]
        with self.assertRaisesRegex(ValueError, "cost"):
            ask_database("Cheap products")
        self.assertEqual(self.http.call_count, 2)
        self.reader.assert_not_called()

    def test_schema_missing(self):
        self.http.side_effect = [reply(BAD), reply(INSUFFICIENT)]
        _, answer = ask_database("Product weights")
        self.assertEqual(answer["status"], "insufficient_schema")
        self.reader.assert_not_called()

    def test_mysql_feedback_is_sanitized(self):
        self.http.side_effect = [reply(READY), reply(READY)]
        self.cursor.execute.side_effect = [pymysql.OperationalError(1055, "private details"), None]
        ask_database("Cheap products")
        self.assertEqual(self.cursor.execute.call_count, 2)
        body = self.http.call_args.args[0].data
        self.assertIn(b"Invalid grouping", body)
        self.assertNotIn(b"private details", body)

    def test_no_retry_for_operational_errors(self):
        self.http.return_value = reply(READY)
        for code in (1045, 2003, 3024):
            self.http.reset_mock()
            self.cursor.execute.side_effect = pymysql.OperationalError(code, "failed")
            with self.assertRaises(RuntimeError):
                ask_database("Cheap products")
            self.http.assert_called_once()

    def test_blocked_statement(self):
        self.http.return_value = reply(dict(READY, sql="DELETE FROM products"))
        with self.assertRaisesRegex(ValueError, "SELECT"):
            ask_database("Cheap products")
        self.http.assert_called_once()
        self.reader.assert_not_called()
