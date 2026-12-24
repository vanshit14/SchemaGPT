import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from unittest.mock import Mock, patch

from scripts.evaluate_sql import DEFAULT_CASES, compare, evaluate, load_cases, main
from scripts.evaluation_reports import combine, new_report


CASES = load_cases(DEFAULT_CASES)[:5]


def result(*values):
    return {"columns": ["id"], "rows": [(v,) for v in values], "truncated": False}


class EvaluationTests(unittest.TestCase):
    def test_separate_schema_and_status_scoring(self):
        path = Mock()
        path.read_text.return_value = json.dumps([
            {"question": "Count books", "sql": "SELECT COUNT(*) FROM books"},
            {"question": "Popular books?", "status": "clarification_required"},
            {"question": "Author height?", "status": "insufficient_schema"},
        ])
        cases = load_cases(path)
        ask = Mock(side_effect=[
            ([], {"status": "ready", "result": result(3)}),
            ([], {"status": "clarification_required"}),
            ([], {"status": "ready", "result": result(3)}),
        ])
        with patch("builtins.print") as output:
            evaluate(ask, cases, [result(3), None, None])
        output.assert_any_call("Correct clarification_required: 1/1")
        output.assert_any_call("Correct insufficient_schema: 0/1")
        output.assert_any_call("Queries executed: 1/1")
        output.assert_any_call(" ", "expected insufficient_schema, got ready")
        self.assertEqual([c.args for c in ask.call_args_list], [(c.question,) for c in cases])

    def test_invalid_benchmarks(self):
        path = Mock()
        for records in ([], [{"question": "Missing SQL"}],
                        [{"question": "Unknown", "status": "other"}],
                        [{"question": "Ambiguous", "status": "clarification_required", "sql": "SELECT 1"}],
                        [{"question": "Repeat", "sql": "SELECT 1"}] * 2):
            with self.subTest(records=records), self.assertRaises(ValueError):
                path.read_text.return_value = json.dumps(records)
                load_cases(path)

    def test_order_depends_on_question(self):
        self.assertEqual(compare(result(1, 2), result(2, 1), False), "match")
        self.assertEqual(compare(result(1, 2), result(2, 1), True), "order mismatch")

    def test_duplicates_matter(self):
        self.assertEqual(compare(result(1, 1), result(1), False), "row mismatch")

    def test_aliases_and_extra_columns(self):
        actual = result(1)
        actual["columns"] = ["product_id"]
        self.assertEqual(compare(result(1), actual, False), "match")
        actual["columns"].append("price")
        self.assertEqual(compare(result(1), actual, False), "column count mismatch")

    def test_no_credit_for_empty_or_truncated_results(self):
        self.assertNotEqual(compare(result(), result(), False), "match")
        actual = dict(result(1), truncated=True)
        self.assertEqual(compare(result(1), actual, False), "truncated")

    def test_timeout_and_wrong_answer_are_separate(self):
        ask = Mock(side_effect=[
            TimeoutError("read timed out"),
            ([], {"status": "ready", "result": result(1)}),
            ([], {"status": "ready", "result": result(2), "sql": "SELECT 2"}),
            ([], {"status": "clarification_required"}),
            RuntimeError("unavailable"),
        ])
        # Only the two executed answers (2 s and 4 s) contribute to the median.
        with patch("builtins.print") as output, patch(
            "scripts.evaluate_sql.perf_counter", side_effect=[0, 180, 180, 182, 182, 186, 186, 190, 190, 191]
        ):
            evaluate(ask, CASES, [result(1)] * len(CASES))
        output.assert_any_call("Queries executed: 2/5")
        output.assert_any_call("Median request time for executed queries: 3.000 s")
        output.assert_any_call("Matches among comparable results: 1/2")
        output.assert_any_call("Outcomes:", {
            "timeout": 1, "match": 1, "row mismatch": 1,
            "clarification_required": 1, "error": 1,
        })

    def test_no_scored_answers(self):
        with patch("builtins.print") as output:
            evaluate(Mock(side_effect=TimeoutError()), CASES, [result(1)] * len(CASES))
        output.assert_any_call("No comparable results. SQL correctness could not be measured.")


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("scripts.evaluation_reports.REPORT_DIR", self.folder))
        self.enterContext(patch("builtins.print"))

    def test_offset_and_repeated_batches(self):
        with patch("scripts.evaluate_sql.execute_sql", return_value=result(1)) as execute, \
             patch("app.main.timed_ask", return_value=([], {"status": "ready", "result": result(1)})) as ask:
            for _ in range(2):
                main(["--offset", "5", "--limit", "5", "--live"])
        batch = load_cases(DEFAULT_CASES)[5:10]
        self.assertEqual([c.args[0] for c in execute.call_args_list], [c.sql for c in batch] * 2)
        self.assertEqual([c.args[0] for c in ask.call_args_list], [c.question for c in batch] * 2)
        paths = list(self.folder.glob("*.json"))
        self.assertEqual(len(paths), 2)
        data = json.loads(paths[0].read_text(encoding="utf-8"))
        self.assertEqual([r["case_number"] for r in data["results"]], [6, 7, 8, 9, 10])
        self.assertEqual(data["summary"]["matches"], 5)
        with self.assertRaisesRegex(ValueError, "Repeated case"):
            combine(paths)

    def test_invalid_offset_and_last_partial_batch(self):
        with patch("scripts.evaluate_sql.execute_sql") as execute, patch("sys.stderr"):
            for offset in ("-1", "40"):
                with self.assertRaises(SystemExit):
                    main(["--offset", offset])
            main(["--offset", "39", "--limit", "5"])
            execute.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_checkpoint_and_merge_exclude_private_data(self):
        error = RuntimeError("private")
        error.__cause__ = HTTPError("private", 503, "private", {}, None)
        first = new_report("demo", "model", [1, 2])
        with self.assertRaises(KeyboardInterrupt):
            evaluate(Mock(side_effect=[error, KeyboardInterrupt()]), CASES[:2],
                     [result(1), result(2)], report=first)
        raw = first[0].read_text(encoding="utf-8")
        self.assertNotIn("private", raw)
        self.assertEqual(json.loads(raw)["results"][0]["http_status"], 503)
        second = new_report("demo", "model", [2])
        answer = {"status": "ready", "result": result("private")}
        evaluate(Mock(return_value=([], answer)), CASES[1:2], [result("private")],
                 offset=1, report=second)
        self.assertNotIn("private", second[0].read_text(encoding="utf-8"))
        stats = combine([second[0], first[0]])
        self.assertEqual(stats["outcomes"], {"match": 1, "error": 1})
        for dataset, model in [("other", "model"), ("demo", "other")]:
            with self.assertRaises(ValueError):
                combine([first[0], new_report(dataset, model, [3])[0]])
