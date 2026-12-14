
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from app.db import get_connection

load_dotenv()


def discover_schema():

    db_name = os.getenv("DB_NAME")
    connection = get_connection()

    try:
        with connection.cursor() as cursor:

            # 1. Discover tables
            cursor.execute("""
                SELECT TABLE_NAME
                FROM information_schema.TABLES
                WHERE TABLE_SCHEMA = %s
                AND TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
            """, (db_name,))

            tables = cursor.fetchall()

            # 2. Discover columns
            cursor.execute("""
                SELECT
                    TABLE_NAME,
                    COLUMN_NAME,
                    COLUMN_TYPE,
                    IS_NULLABLE,
                    COLUMN_DEFAULT,
                    COLUMN_KEY
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = %s
                ORDER BY TABLE_NAME, ORDINAL_POSITION
            """, (db_name,))

            columns = cursor.fetchall()

            # 3. Discover foreign keys
            cursor.execute("""
                SELECT
                    TABLE_NAME,
                    COLUMN_NAME,
                    CONSTRAINT_NAME,
                    REFERENCED_TABLE_NAME,
                    REFERENCED_COLUMN_NAME,
                    ORDINAL_POSITION
                FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = %s
                AND REFERENCED_TABLE_NAME IS NOT NULL
                ORDER BY TABLE_NAME, CONSTRAINT_NAME,
                         ORDINAL_POSITION
            """, (db_name,))

            foreign_keys = cursor.fetchall()

        # 4. Create metadata structure
        schema = {}

        for table in tables:

            name = table["TABLE_NAME"]

            schema[name] = {
                "table_name": name,
                "columns": [],
                "primary_keys": [],
                "foreign_keys": []
            }

        # 5. Process columns and primary keys
        for column in columns:

            table_name = column["TABLE_NAME"]

            column_info = {
                "name": column["COLUMN_NAME"],
                "type": column["COLUMN_TYPE"],
                "nullable": column["IS_NULLABLE"] == "YES",
                "default": column["COLUMN_DEFAULT"]
            }

            schema[table_name]["columns"].append(column_info)

            if column["COLUMN_KEY"] == "PRI":
                schema[table_name]["primary_keys"].append(
                    column["COLUMN_NAME"]
                )

        # 6. Process foreign keys
        for fk in foreign_keys:

            table_name = fk["TABLE_NAME"]

            fk_info = {
                "constraint": fk["CONSTRAINT_NAME"],
                "column": fk["COLUMN_NAME"],
                "referenced_table": fk["REFERENCED_TABLE_NAME"],
                "referenced_column": fk["REFERENCED_COLUMN_NAME"]
            }

            schema[table_name]["foreign_keys"].append(fk_info)

        return schema

    finally:
        connection.close()


if __name__ == "__main__":

    schema = discover_schema()

    output_path = (
        Path(__file__).resolve().parent.parent
        / "schema_metadata.json"
    )

    with open(output_path, "w", encoding="utf-8") as file:
        json.dump(schema, file, indent=4, default=str)

    print("Schema discovery completed!")
    print("Total tables:", len(schema))

    for name, metadata in schema.items():

        print(
            name,
            "| Columns:", len(metadata["columns"]),
            "| Primary keys:", metadata["primary_keys"],
            "| Foreign keys:", len(metadata["foreign_keys"])
        )

    print("Saved to:", output_path)
