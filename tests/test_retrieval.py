"""Offline selection checks with fixed rankings, independent of model scores."""
import unittest
from unittest.mock import patch

from app import retrieval


class SelectionTests(unittest.TestCase):
    graph = {
        "customers": {"orders"},
        "orders": {"customers", "payments"},
        "payments": {"orders", "refunds"},
        "refunds": {"payments"},
    }
    ranked = ["refunds", "customers", "orders", "payments"]

    def test_keep_whole_path_or_skip_candidate(self):
        for cap in (1, 2, 3, 4):
            with self.subTest(cap=cap):
                result = retrieval.select_tables("Refunds by customer", self.ranked, self.graph, cap)
                self.assertEqual(result, self.ranked if cap == 4 else ["refunds"])

    def test_explicit_singular_and_plural_take_priority(self):
        for question in ("Show each customer", "Show customers"):
            self.assertEqual(
                retrieval.select_tables(question, self.ranked, self.graph, 1),
                ["customers"],
            )

    def test_explicit_table_keeps_ranked_candidate(self):
        ranked = ["products", "order_items"]
        graph = {"products": {"order_items"}, "order_items": {"products"}}
        self.assertEqual(retrieval.select_tables("Top products by sales", ranked, graph, 2), ranked)

    def test_invalid_budget(self):
        for cap in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                retrieval.retrieve_relevant_schema("Products", top_k=cap)

    def test_public_api_forwards_budget(self):
        with patch.object(retrieval, "retrieval_stages", return_value={"context": []}) as stages:
            self.assertEqual(retrieval.retrieve_relevant_schema("Orders", top_k=1), [])
            stages.assert_called_once_with("Orders", 1)
