
import json
from pathlib import Path


def load_schema_metadata():

    project_root = Path(__file__).resolve().parent.parent
    metadata_path = project_root / "schema_metadata.json"

    with open(metadata_path, "r", encoding="utf-8") as file:
        return json.load(file)


def create_schema_documents():

    schema = load_schema_metadata()
    documents = []

    for table_name, metadata in schema.items():

        document = f"Table: {table_name}\n"

        document += "\nColumns:\n"

        for column in metadata["columns"]:
            document += (
                f"- {column['name']} "
                f"({column['type']})\n"
            )

        document += "\nPrimary Keys:\n"

        for pk in metadata["primary_keys"]:
            document += f"- {pk}\n"

        document += "\nForeign Keys:\n"

        for fk in metadata["foreign_keys"]:
            document += (
                f"- {fk['column']} references "
                f"{fk['referenced_table']}."
                f"{fk['referenced_column']}\n"
            )

        documents.append(document)

    return documents


if __name__ == "__main__":

    documents = create_schema_documents()

    project_root = Path(__file__).resolve().parent.parent
    output_path = project_root / "schema_documents.json"

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(documents, file, indent=4)

    print("Total documents:", len(documents))
    print("Documents saved to:", output_path)
