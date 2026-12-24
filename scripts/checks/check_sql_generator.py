"""Manual live check. Sends the full schema to Gemini without executing SQL."""
import json

from app.paths import DATA_DIR
from app.sql_generator import generate_sql


if __name__ == "__main__":
    documents = json.loads((DATA_DIR / "schema_documents.json").read_text(encoding="utf-8"))
    question = input("Question for Gemini (full schema): ").strip()
    if question:
        print(generate_sql(question, "\n\n".join(documents)))
