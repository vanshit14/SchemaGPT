
import os
import sys
import json
from pathlib import Path

# Register PyTorch DLL directory
torch_lib = (
    Path(sys.prefix)
    / "Lib"
    / "site-packages"
    / "torch"
    / "lib"
)

_dll_directory = os.add_dll_directory(str(torch_lib))

from sentence_transformers import SentenceTransformer


def generate_embeddings():

    project_root = Path(__file__).resolve().parent.parent

    # Load schema documents
    with open(
        project_root / "schema_documents.json",
        "r",
        encoding="utf-8"
    ) as file:
        documents = json.load(file)

    # Load embedding model
    model = SentenceTransformer("all-MiniLM-L6-v2")

    # Generate vectors
    embeddings = model.encode(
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
    output_path = project_root / "embeddings.json"

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(output, file, indent=4)

    print("Documents:", len(documents))
    print("Embedding dimensions:", embeddings.shape)
    print("Saved embeddings to:", output_path)


if __name__ == "__main__":
    generate_embeddings()
