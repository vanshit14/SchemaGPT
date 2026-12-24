import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import vector_store


class VectorStoreTests(unittest.TestCase):
    def test_refresh_removes_old_tables_and_rolls_back_invalid_snapshot(self):
        first = {"id": "schema_0", "document": "Table: books", "embedding": [1]}
        second = {"id": "schema_1", "document": "Table: loans", "embedding": [2]}
        with TemporaryDirectory() as directory, patch.object(vector_store, "DATA_DIR", Path(directory)):
            path = Path(directory) / "embeddings.json"

            def rebuild(records):
                path.write_text(json.dumps(records), encoding="utf-8")
                with patch("builtins.print"):
                    vector_store.create_vector_store()

            def stored():
                with closing(sqlite3.connect(path.with_name("schema_vectors.db"))) as connection:
                    return connection.execute("SELECT document FROM schema_documents").fetchall()

            rebuild([first, second])
            self.assertEqual(len(stored()), 2)
            rebuild([first])
            self.assertEqual(stored(), [("Table: books",)])
            with self.assertRaises(sqlite3.IntegrityError):
                rebuild([second, second])
            self.assertEqual(stored(), [("Table: books",)])
