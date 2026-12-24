import unittest
from unittest.mock import Mock, call, patch


CLARIFY = {
    "status": "clarification_required",
    "interpretation": "Low inventory needs a threshold",
    "clarification_question": "What quantity?",
}
MISSING = {"status": "insufficient_schema", "interpretation": "Missing weight"}
READY = {
    "status": "ready",
    "interpretation": "Below ten units",
    "query_plan": {"tables": ["inventory"]},
    "sql": "SELECT quantity FROM inventory WHERE quantity < 10",
}


class ClarificationTests(unittest.TestCase):
    def run_session(self, inputs, responses):
        retrieval = Mock()
        with patch.dict("sys.modules", {"app.retrieval": retrieval}):
            from importlib import import_module
            main = import_module("app.main")
            with (
                patch.object(retrieval, "retrieve_relevant_schema") as search,
                patch("app.query_service.generate_sql", side_effect=responses) as generate,
                patch("app.sql_executor.load_schema") as load,
                patch("app.sql_executor.reader_connection") as reader,
                patch("builtins.input", side_effect=inputs),
                patch("builtins.print") as output,
            ):
                search.return_value = [
                    {"document": "Table: inventory", "table": "inventory", "hybrid_score": 0.03}
                ]
                load.return_value = {"inventory": {"columns": [{"name": "quantity", "type": "int"}]}}
                cursor = reader.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
                cursor.description = [("quantity",)]
                cursor.fetchmany.return_value = [(5,)]
                main.run_cli()
                self.assertEqual(reader.call_count, responses.count(READY))
                return search, generate, output

    def test_multiple_answers_and_new_question(self):
        search, generate, output = self.run_session(
            ["Low inventory", "", "10", "Per warehouse", "Weight?", "/exit"],
            [CLARIFY, dict(CLARIFY, clarification_question="Which scope?"), READY, MISSING],
        )
        self.assertEqual(search.call_args_list, [
            call("Low inventory"), call("Low inventory 10"),
            call("Low inventory 10 Per warehouse"), call("Weight?"),
        ])
        prompt = generate.call_args_list[2].kwargs["question"]
        for text in ("Low inventory", "What quantity?", "10", "Which scope?", "Per warehouse"):
            self.assertIn(text, prompt)
        self.assertEqual(generate.call_args.kwargs["question"], "Weight?")
        output.assert_any_call(READY["sql"])

    def test_cancel_and_exit(self):
        search, generate, _ = self.run_session(
            ["Low inventory", "/cancel", "New question", "/exit"], [CLARIFY, CLARIFY]
        )
        self.assertEqual(search.call_args_list, [call("Low inventory"), call("New question")])
        self.assertEqual(generate.call_count, 2)

    def test_invalid_followup_sql_is_rejected(self):
        bad = dict(READY, sql="SELECT weight FROM inventory")
        _, generate, output = self.run_session(
            ["Low inventory", "10", "Next", "/exit"], [CLARIFY, bad, bad, MISSING]
        )
        self.assertNotIn(call(bad["sql"]), output.call_args_list)
        self.assertIn("Column validation failed", str(output.call_args_list))
        self.assertEqual(generate.call_args.kwargs["question"], "Next")
