import unittest
from unittest.mock import Mock, patch

from app.sql_validator import validate_sql, validate_tables, validate_columns


class SQLTests(unittest.TestCase):
    def test_supported_queries(self):
        for sql in (
            "SELECT product_name FROM products WHERE price < 500;",
            "SELECT 'a;b' AS label FROM products",
            "SELECT c.name, SUM(o.total_amount) AS total FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "GROUP BY c.customer_id, c.name ORDER BY total DESC LIMIT 5",
            "SELECT name FROM customers c WHERE NOT EXISTS "
            "(SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(validate_sql(sql).key, "select")

    def test_invalid_or_unsupported(self):
        for sql in (
            None, "", "SELECT FROM products", "SELECT * FROM",
            "DELETE FROM products", "SELECT * FROM products; SELECT * FROM orders",
            "SELECT * FROM products FOR UPDATE", "SELECT * FROM products FOR SHARE",
            "SELECT * FROM products /* comment */", "SELECT * FROM other.products",
            "SELECT unknown_function(price) FROM products",
            "SELECT * FROM products WHERE EXISTS (SELECT unknown_function(price) FROM orders)",
            "SELECT price INTO @x FROM products",
        ):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                validate_sql(sql)

    def test_known_tables_and_aliases(self):
        schema = {"products": {}, "order_items": {}}
        tree = validate_sql(
            "SELECT p.price FROM `products` AS p "
            "JOIN order_items i ON i.product_id = p.product_id"
        )
        validate_tables(tree, schema)

    def test_unknown_tables(self):
        for sql in (
            "SELECT name FROM employees",
            "SELECT * FROM employees AS products",
            "SELECT * FROM products p JOIN employees e ON p.product_id = e.id",
            "SELECT * FROM products WHERE EXISTS (SELECT 1 FROM employees)",
        ):
            with self.subTest(sql=sql), self.assertRaisesRegex(ValueError, "employees"):
                validate_tables(validate_sql(sql), {"products": {}})

    def test_missing_metadata(self):
        with self.assertRaisesRegex(ValueError, "metadata"):
            validate_tables(validate_sql("SELECT * FROM products"), {})

    def test_application_checks_only_ready_sql(self):
        # Stand in for the embedding model and external API.
        retrieval = Mock()
        retrieval.retrieve_relevant_schema.return_value = [{"document": "Table: products"}]
        with patch.dict("sys.modules", {"app.retrieval": retrieval}):
            from app.query_service import ask_database
            with patch("app.query_service.generate_sql") as generate:
                generate.return_value = {"status": "ready", "sql": "DELETE FROM products"}
                with self.assertRaisesRegex(ValueError, "SELECT"):
                    ask_database("Test")
                schema = {"products": {"columns": [{"name": "price", "type": "int"}]}}
                with patch("app.sql_executor.load_schema", return_value=schema), patch("app.sql_executor.reader_connection"):
                    generate.return_value = {"status": "ready", "sql": "SELECT * FROM products"}
                    self.assertEqual(ask_database("Test")[1]["status"], "ready")
                    generate.return_value["sql"] = "SELECT weight FROM products"
                    with self.assertRaisesRegex(ValueError, "weight"):
                        ask_database("Test")
                    generate.return_value["sql"] = "SELECT * FROM employees"
                    with self.assertRaisesRegex(ValueError, "employees"):
                        ask_database("Test")
                for status in ("clarification_required", "insufficient_schema"):
                    generate.return_value = {"status": status, "sql": None}
                    self.assertEqual(ask_database("Test")[1]["status"], status)


class ColumnTests(unittest.TestCase):
    def setUp(self):
        self.schema = {
            "customers": {"columns": [
                {"name": "customer_id", "type": "int"},
                {"name": "name", "type": "varchar(150)"},
            ]},
            "orders": {"columns": [
                {"name": "customer_id", "type": "int"},
                {"name": "total_amount", "type": "decimal(12,2)"},
            ]},
        }

    def test_valid_columns_preserve_tree(self):
        for sql in (
            "SELECT name FROM customers",
            "SELECT c.* FROM customers c",
            "SELECT COUNT(*) FROM orders",
            "SELECT c.name, SUM(o.total_amount) AS total FROM customers c "
            "JOIN orders o ON c.customer_id = o.customer_id "
            "GROUP BY c.name ORDER BY total DESC",
            "SELECT name FROM customers c WHERE NOT EXISTS "
            "(SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)",
        ):
            with self.subTest(sql=sql):
                tree = validate_sql(sql)
                original = tree.copy()
                validate_columns(tree, self.schema)
                self.assertEqual(tree, original)

    def test_invalid_columns(self):
        for sql in (
            "SELECT weight FROM customers",
            "SELECT x.name FROM customers c",
            "SELECT name FROM customers WHERE weight > 0",
            "SELECT o.name FROM orders o JOIN customers c ON c.customer_id=o.customer_id",
            "SELECT customer_id FROM orders o JOIN customers c ON c.customer_id=o.customer_id",
            "SELECT name FROM customers c WHERE EXISTS "
            "(SELECT 1 FROM orders o WHERE o.unknown_id = c.customer_id)",
        ):
            with self.subTest(sql=sql), self.assertRaisesRegex(ValueError, "Column validation"):
                validate_columns(validate_sql(sql), self.schema)

    def test_missing_columns(self):
        with self.assertRaisesRegex(ValueError, "Missing column metadata"):
            validate_columns(validate_sql("SELECT * FROM orders"), {"orders": {}})
