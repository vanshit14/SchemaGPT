
import json
from pathlib import Path
from collections import deque


def load_schema():

    project_root = Path(__file__).resolve().parent.parent
    schema_path = project_root / "schema_metadata.json"

    with open(schema_path, "r", encoding="utf-8") as file:
        return json.load(file)


def build_schema_graph():

    schema = load_schema()

    # Every table is a graph node
    graph = {
        table_name: set()
        for table_name in schema
    }

    # Foreign keys create edges between tables
    for table_name, metadata in schema.items():

        for fk in metadata["foreign_keys"]:

            referenced_table = fk["referenced_table"]

            graph[table_name].add(referenced_table)
            graph[referenced_table].add(table_name)

    return graph


def get_related_tables(seed_tables, max_hops=1):

    graph = build_schema_graph()

    visited = set(seed_tables)
    queue = deque()

    for table in seed_tables:
        queue.append((table, 0))

    while queue:

        current_table, distance = queue.popleft()

        if distance == max_hops:
            continue

        for neighbour in graph[current_table]:

            if neighbour not in visited:

                visited.add(neighbour)

                queue.append(
                    (neighbour, distance + 1)
                )

    return visited


if __name__ == "__main__":

    graph = build_schema_graph()

    print("Database relationship graph:\n")

    for table, neighbours in sorted(graph.items()):

        print(f"{table} -> {sorted(neighbours)}")

    print("\nTesting relationship traversal:")

    related = get_related_tables(
        ["customers"],
        max_hops=2
    )

    print("Tables connected to customers:")
    print(sorted(related))
