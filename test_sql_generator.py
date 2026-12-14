
import json
from pathlib import Path

from app.sql_generator import generate_sql

project_root = Path(__file__).resolve().parent

with open(
    project_root / "schema_documents.json",
    "r",
    encoding="utf-8"
) as file:
    documents = json.load(file)

# Temporary test: provide the complete schema.
# We will connect this to hybrid retrieval next.
schema_context = "\n\n".join(documents)

question = "Show customer names and their order amounts."

sql = generate_sql(question, schema_context)

print("\nGenerated SQL:\n")
print(sql)
