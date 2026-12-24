import json

from app.paths import DATA_DIR
from app.embedding_model import get_model


def generate_embeddings():
    # Load schema documents
    with open(
        DATA_DIR / "schema_documents.json",
        "r",
        encoding="utf-8"
    ) as file:
        documents = json.load(file)

    # Generate vectors
    embeddings = get_model().encode(
        documents,
        normalize_embeddings=True
    )

    # Prepare output
    output = []

    for index, document in enumerate(documents):

        output.append({
            "id": f"schema_{index}",
            "document": document,
            "embedding": embeddings[index].tolist()
        })

    # Save embeddings
    output_path = DATA_DIR / "embeddings.json"

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=4)

    print("Documents:", len(documents))
    print("Embedding dimensions:", embeddings.shape)
    print("Saved embeddings to:", output_path)


if __name__ == "__main__":
    generate_embeddings()
