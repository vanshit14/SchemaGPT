import unittest
from unittest.mock import Mock, patch

from app.sql_validator import CorrectableSQLError
from app.main import timed_ask
from app.query_service import ask_database


class TimingTests(unittest.TestCase):
    def setUp(self):
        retrieval = Mock()
        self.enterContext(patch.dict("sys.modules", {"app.retrieval": retrieval}))
        self.enterContext(patch.object(retrieval, "retrieve_relevant_schema",
                                       return_value=[{"document": "Table: products"}]))
        self.generate = self.enterContext(patch("app.query_service.generate_sql"))
        self.reader = self.enterContext(patch("app.sql_executor.reader_connection"))
        self.prepare = self.enterContext(patch("app.sql_executor.prepare_sql"))

    def test_timeout_preserves_elapsed_time_and_error(self):
        self.generate.side_effect = TimeoutError("read timed out")
        with patch("app.timing.perf_counter", side_effect=[0, 0, 1, 1, 181, 181]), \
                patch("builtins.print") as output:
            with self.assertRaises(TimeoutError):
                timed_ask("Find products")
        lines = [call.args[0].split() for call in output.call_args_list]
        self.assertIn(["Gemini", "generation", "180.000", "s"], lines)
        self.assertIn(["Total", "request", "181.000", "s"], lines)
        self.reader.assert_not_called()

    def test_correction_keeps_both_validation_attempts(self):
        self.generate.return_value = {"status": "ready", "sql": "SELECT * FROM products"}
        self.prepare.side_effect = [CorrectableSQLError("bad column"), "SELECT * FROM products"]
        timings = []
        ask_database("Find products", timings=timings)
        self.assertEqual([stage for stage, _ in timings], [
            "Schema retrieval", "Gemini generation", "SQL validation",
            "Gemini correction", "SQL validation", "MySQL access",
        ])

    def test_clarification_skips_sql(self):
        self.generate.return_value = {"status": "clarification_required"}
        timings = []
        ask_database("Cheap products", timings=timings)
        self.assertEqual([stage for stage, _ in timings], ["Schema retrieval", "Gemini generation"])
        self.reader.assert_not_called()
