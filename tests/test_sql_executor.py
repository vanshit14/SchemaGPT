import unittest
from unittest.mock import patch

import pymysql

from app.sql_executor import execute_sql, prepare_sql


@patch("app.sql_executor.load_schema", return_value={
    "products": {"columns": [{"name": "price", "type": "decimal(12,2)"}]}
})
class ExecutorTests(unittest.TestCase):
    def test_outer_limit(self, schema):
        sql = "SELECT price FROM products"
        self.assertTrue(prepare_sql(sql).endswith("LIMIT 101"))
        self.assertTrue(prepare_sql(sql + " LIMIT 0").endswith("LIMIT 0"))
        self.assertTrue(prepare_sql(sql + " LIMIT 5").endswith("LIMIT 5"))
        self.assertTrue(prepare_sql(sql + " LIMIT 999 OFFSET 2").endswith("LIMIT 101 OFFSET 2"))

    def test_reject_before_connection(self, schema):
        with patch("app.sql_executor.reader_connection") as reader:
            for sql in ("DELETE FROM products", "SELECT weight FROM products",
                        "SELECT * FROM employees", "SELECT price FROM products LIMIT -1"):
                with self.subTest(sql=sql), self.assertRaises(ValueError):
                    execute_sql(sql)
            reader.assert_not_called()

    def test_row_counts(self, schema):
        with patch("app.sql_executor.reader_connection") as reader:
            conn = reader.return_value.__enter__.return_value
            cursor = conn.cursor.return_value.__enter__.return_value
            cursor.description = [("price",)]
            for count in (0, 5, 100, 101):
                cursor.fetchmany.return_value = [(x,) for x in range(count)]
                result = execute_sql("SELECT price FROM products")
                self.assertEqual(result["columns"], ["price"])
                self.assertEqual(len(result["rows"]), min(100, count))
                self.assertEqual(result["truncated"], count > 100)

    def test_reader_errors(self, schema):
        for code, message in [(3024, "timeout"), (1142, "denied"), (2003, "connection")]:
            with patch("app.sql_executor.reader_connection") as reader:
                reader.side_effect = pymysql.OperationalError(code, "test")
                with self.assertRaisesRegex(RuntimeError, message):
                    execute_sql("SELECT price FROM products")
                reader.assert_called_once()
