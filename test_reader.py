import unittest
from unittest.mock import patch

from app.reader import check_grants, reader_connection


class ReaderTests(unittest.TestCase):
    grants = [
        "GRANT USAGE ON *.* TO `schemagpt_reader`@`localhost`",
        "GRANT SELECT ON `shop`.`products` TO `schemagpt_reader`@`localhost`",
    ]

    def test_table_only_reader(self):
        check_grants(self.grants, "shop", {"products"})

    def test_reject_extra_or_missing_grants(self):
        for grants in (self.grants[:1], self.grants + ["GRANT UPDATE ON ..."],
                       [item.replace("schemagpt_reader", "root") for item in self.grants]):
            with self.assertRaises(PermissionError):
                check_grants(grants, "shop", {"products"})

    @patch("app.reader.load_dotenv")
    @patch("app.reader.pymysql.connect")
    def test_no_discovery_fallback(self, connect, load):
        with patch.dict("os.environ", {"DB_READER_PASSWORD": "", "DB_NAME": "shop"}):
            with self.assertRaises(ValueError), reader_connection():
                self.fail("Reader should have rejected empty credentials")
        connect.assert_not_called()

    @patch("app.reader.load_schema", return_value={"products": {}})
    @patch("app.reader.pymysql.connect")
    def test_close_after_failure(self, connect, schema):
        connection = connect.return_value
        cursor = connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [(g,) for g in self.grants]
        with patch.dict("os.environ", {"DB_NAME": "shop", "DB_READER_PASSWORD": "dummy"}):
            with self.assertRaisesRegex(RuntimeError, "test failure"), reader_connection():
                self.assertEqual(connect.call_args.kwargs["user"], "schemagpt_reader")
                cursor.execute.assert_called_with("START TRANSACTION READ ONLY")
                raise RuntimeError("test failure")
        connection.close.assert_called_once()
