import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from app.query_service import ask_database
from tests.test_correction import BAD, reply
from tests.test_response_validator import INSUFFICIENT


def unavailable(headers=None):
    return HTTPError("https://example.org", 503, "Unavailable", headers or {}, None)


class RetryTests(unittest.TestCase):
    def setUp(self):
        retrieval = Mock()
        self.enterContext(patch.dict("sys.modules", {"app.retrieval": retrieval}))
        self.enterContext(patch.object(retrieval, "retrieve_relevant_schema",
                                       return_value=[{"document": "Table: products"}]))
        self.enterContext(patch.dict("os.environ", {"GEMINI_TIMEOUT_SECONDS": "10"}))
        self.enterContext(patch("app.sql_generator.API_KEY", "offline"))
        self.send = self.enterContext(patch("urllib.request.urlopen"))
        self.sleep = self.enterContext(patch("app.sql_generator.sleep"))
        self.clock = self.enterContext(patch("app.sql_generator.monotonic", return_value=0))

    def test_retry_same_request_with_remaining_time(self):
        self.clock.side_effect = [0, 0, 2, 5]
        self.send.side_effect = [unavailable({"Retry-After": "3"}), reply(INSUFFICIENT)]
        _, answer = ask_database("Product weights")
        self.assertTrue(answer["service_retried"])
        self.assertNotIn("correction_attempted", answer)
        self.sleep.assert_called_once_with(3)
        first, second = self.send.call_args_list
        self.assertEqual(first.args[0].data, second.args[0].data)
        self.assertEqual([first.kwargs["timeout"], second.kwargs["timeout"]], [10, 5])

    def test_correction_cannot_reset_retry_budget(self):
        self.send.side_effect = [unavailable(), reply(BAD), unavailable()]
        schema = {"products": {"columns": [{"name": "product_name", "type": "text"}]}}
        with patch("app.sql_executor.load_schema", return_value=schema):
            with self.assertRaisesRegex(RuntimeError, "503"):
                ask_database("Cheap products")
        self.assertEqual(self.send.call_count, 3)
        self.sleep.assert_called_once()

    def test_skip_backoff_when_out_of_time(self):
        self.clock.side_effect = [0, 0, 9.5]
        self.send.side_effect = unavailable()
        with self.assertRaises(TimeoutError):
            ask_database("Products")
        self.send.assert_called_once()
        self.sleep.assert_not_called()

    def test_do_not_retry_other_failures(self):
        for error, expected in [
            (unavailable({"Retry-After": "60"}), RuntimeError),
            (HTTPError("https://example.org", 403, "Forbidden", {}, None), RuntimeError),
            (HTTPError("https://example.org", 429, "Quota", {}, None), RuntimeError),
            (URLError(TimeoutError()), TimeoutError),
            (TimeoutError(), TimeoutError),
        ]:
            self.send.reset_mock()
            self.send.side_effect = error
            with self.subTest(error=error), self.assertRaises(expected):
                ask_database("Products")
            self.send.assert_called_once()
            self.sleep.assert_not_called()

    def test_bad_timeout_fails_before_network(self):
        with patch.dict("os.environ", {"GEMINI_TIMEOUT_SECONDS": "0"}):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                ask_database("Products")
        self.send.assert_not_called()
