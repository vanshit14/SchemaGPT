import json
import sqlite3

from app.paths import DATA_DIR


def create_vector_store():
    embeddings_path = DATA_DIR / "embeddings.json"
    database_path = DATA_DIR / "schema_vectors.db"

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

        # IDs are positional. Replace the whole snapshot, rolling back on error.
        with connection:
            cursor.execute("DELETE FROM schema_documents")
            cursor.executemany(
                "INSERT INTO schema_documents (id, document, embedding) VALUES (?, ?, ?)",
                ((r["id"], r["document"], json.dumps(r["embedding"])) for r in records),
            )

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
