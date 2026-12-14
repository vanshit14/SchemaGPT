
import json
import sqlite3
from pathlib import Path


def create_vector_store():

    project_root = Path(__file__).resolve().parent.parent

    embeddings_path = project_root / "embeddings.json"
    database_path = project_root / "schema_vectors.db"

    # Load generated embeddings
    with open(embeddings_path, "r", encoding="utf-8") as file:
        records = json.load(file)

    # Connect to SQLite database
    connection = sqlite3.connect(database_path)

    try:
        cursor = connection.cursor()

        # Create table if it doesn't exist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS schema_documents (
                id TEXT PRIMARY KEY,
                document TEXT NOT NULL,
                embedding TEXT NOT NULL
            )
        """)

        # Insert or update documents
        for record in records:

            cursor.execute("""
                INSERT OR REPLACE INTO schema_documents
                (id, document, embedding)
                VALUES (?, ?, ?)
            """, (
                record["id"],
                record["document"],
                json.dumps(record["embedding"])
            ))

        connection.commit()

        cursor.execute(
            "SELECT COUNT(*) FROM schema_documents"
        )

        count = cursor.fetchone()[0]

        print("Vector storage completed!")
        print("Total stored documents:", count)
        print("Database location:", database_path)

    finally:
        connection.close()


if __name__ == "__main__":
    create_vector_store()
