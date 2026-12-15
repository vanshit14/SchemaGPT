
import os
import sys
import json
import re
import sqlite3
from pathlib import Path
from collections import deque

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
from app.schema_graph import build_schema_graph


# Load model once instead of loading it for every question
model = SentenceTransformer("all-MiniLM-L6-v2")


def tokenize(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def keyword_search(question, records):

    stop_words = {
        "the", "a", "an", "is", "are", "of", "to",
        "and", "or", "in", "on", "for", "with",
        "show", "find", "get", "all", "me", "from"
    }

    query_tokens = tokenize(question) - stop_words

    ranked = []

    for record in records:

        table_name = record["table"]
        document = record["document"]

        document_tokens = tokenize(
            table_name.replace("_", " ") + " " + document
        )

        matched_tokens = query_tokens.intersection(
            document_tokens
        )

        score = len(matched_tokens) / max(
            len(query_tokens), 1
        )

        # Give a small bonus for an exact table-name match
        normalized_question = question.lower()

        if table_name.lower() in normalized_question:
            score += 1

        if score > 0:
            ranked.append({
                "table": table_name,
                "keyword_score": score
            })

    ranked.sort(
        key=lambda item: item["keyword_score"],
        reverse=True
    )

    return ranked


def find_shortest_path(graph, start, end):

    queue = deque([[start]])
    visited = {start}

    while queue:

        path = queue.popleft()
        current = path[-1]

        if current == end:
            return path

        for neighbour in sorted(graph[current]):

            if neighbour not in visited:
                visited.add(neighbour)
                queue.append(path + [neighbour])

    return []


def select_tables(question, ranked, graph, top_k):
    """Prioritize named tables and connect candidates within a hard table budget."""
    words = tokenize(question)
    named = []
    for table in ranked:
        # Match regular plurals in schema names, including "order item".
        tokens = tokenize(table)
        if all(word in words or (word.endswith("s") and word[:-1] in words)
               for word in tokens):
            named.append(table)

    # Explicit mentions complement the ranking instead of replacing it.
    candidates = list(dict.fromkeys(named + ranked[:2]))
    selected = []
    available = set(ranked)
    for candidate in candidates:
        if len(selected) == top_k:
            break
        if candidate in selected:
            continue
        if not selected:
            selected.append(candidate)
            continue

        paths = [find_shortest_path(graph, start, candidate) for start in selected]
        path = min((p for p in paths if p), key=len, default=[])
        if not path:
            continue
        additions = [table for table in path if table not in selected]
        if len(selected) + len(additions) <= top_k and available.issuperset(additions):
            selected.extend(additions)

    return [table for table in ranked if table in selected]


def retrieval_stages(question, top_k=7):
    """Expose rankings and selected documents from one embedding pass."""

    if type(top_k) is not int or top_k < 1:
        raise ValueError("top_k must be a positive integer")

    project_root = Path(__file__).resolve().parent.parent
    database_path = project_root / "schema_vectors.db"

    if not database_path.exists():
        raise FileNotFoundError(
            "Run app.vector_store before retrieval."
        )

    # 1. Generate question embedding
    query_embedding = model.encode(
        question,
        normalize_embeddings=True
    )

    # 2. Retrieve stored documents and vectors
    connection = sqlite3.connect(database_path)

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT id, document, embedding
            FROM schema_documents
        """)

        rows = cursor.fetchall()

    finally:
        connection.close()

    records = []

    for record_id, document, stored_embedding in rows:

        table_name = document.splitlines()[0].replace(
            "Table: ", ""
        )

        records.append({
            "id": record_id,
            "table": table_name,
            "document": document,
            "embedding": json.loads(stored_embedding)
        })

    # 3. Semantic ranking
    semantic_ranked = []

    for record in records:

        similarity = sum(
            float(a) * float(b)
            for a, b in zip(
                query_embedding,
                record["embedding"]
            )
        )

        semantic_ranked.append({
            "table": record["table"],
            "similarity": similarity
        })

    semantic_ranked.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    # 4. Keyword ranking
    keyword_ranked = keyword_search(
        question,
        records
    )

    # 5. Combine rankings using Reciprocal Rank Fusion
    rrf_scores = {}
    rank_constant = 60

    for ranking in [semantic_ranked, keyword_ranked]:

        for rank, item in enumerate(ranking, start=1):

            table = item["table"]

            rrf_scores[table] = (
                rrf_scores.get(table, 0)
                + 1 / (rank_constant + rank)
            )

    # 6. Rank tables using combined scores
    hybrid_ranked = sorted(
        rrf_scores.items(),
        key=lambda item: item[1],
        reverse=True
    )

    # 7. Select candidates and their connecting tables together.
    ranked = [table for table, score in hybrid_ranked]
    ranked_required_tables = select_tables(question, ranked, build_schema_graph(), top_k)

    # 8. Prepare final ranked results.
    record_lookup = {record["table"]: record for record in records}
    results = []

    for table in ranked_required_tables:

        if table not in record_lookup:
            continue

        results.append({
            "table": table,
            "document": record_lookup[table]["document"],
            "hybrid_score": rrf_scores.get(table, 0)
        })

    return {
        "semantic": [item["table"] for item in semantic_ranked],
        "hybrid": ranked,
        "context": results,
    }


def retrieve_relevant_schema(question, top_k=7):
    return retrieval_stages(question, top_k)["context"]



if __name__ == "__main__":

    question = input("\nAsk a database question: ")

    results = retrieve_relevant_schema(
        question,
        top_k=7
    )

    print("\nHybrid retrieval results:\n")

    for index, result in enumerate(results, start=1):

        print(f"Result {index}")
        print("Table:", result["table"])
        print("Hybrid score:", round(
            result["hybrid_score"], 5
        ))
        print(result["document"])
        print("-" * 50)
